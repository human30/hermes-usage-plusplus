import importlib.util
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from datetime import datetime, timezone
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

class AccountsTests(unittest.TestCase):
    def test_snapshot_allowlist_unknown_percent_and_no_raw_credentials(self):
        self.assertIsNotNone(importlib.util.find_spec('accounts'), 'account adapter missing')
        from accounts import snapshot_view
        snap = SimpleNamespace(source='test-api', fetched_at=datetime.now(timezone.utc), plan='test',
            unavailable_reason=None, raw={'token':'SECRET'}, identity='private@example.test',
            details=('Credits balance: $1.23',), windows=(
                SimpleNamespace(label='weekly', used_percent=25, reset_at=None, scope='account', detail=None),
                SimpleNamespace(label='model', used_percent=None, reset_at=None, scope='model', detail=None)))
        out = snapshot_view('test', snap)
        self.assertEqual(out['windows'][0]['remaining_percent'], 75)
        self.assertIsNone(out['windows'][1]['remaining_percent'])
        self.assertNotIn('SECRET', str(out))
        self.assertNotIn('private@', str(out))
        self.assertEqual(out['details'], ['Credits balance: $1.23'])
        self.assertEqual(snapshot_view('test', None)['status'], 'unavailable')

    def test_one_provider_failure_does_not_hide_other_accounts(self):
        import accounts
        self.assertTrue(hasattr(accounts, 'collect_accounts'), 'account collector missing')
        def fetch(provider):
            if provider == 'bad': raise RuntimeError('SECRET')
            return accounts.unavailable(provider, 'unsupported', 'not supported')
        out = accounts.collect_accounts(['bad', 'other'], fetch=fetch, budget=1)
        self.assertEqual([a['provider'] for a in out['accounts']], ['bad', 'other'])
        self.assertEqual(out['accounts'][0]['status'], 'error')
        self.assertNotIn('SECRET', str(out))
        self.assertEqual(out['accounts'][1]['status'], 'unsupported')

    def pool_view(self, account) -> dict:
        import accounts
        import json
        import tempfile
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            state = home / '.local/state/agy-pool/state.json'
            state.parent.mkdir(parents=True)
            state.write_text(json.dumps({'current': 'fixture', 'queue': ['fixture'],
                                         'accounts': {'fixture': account}}))
            with patch('pathlib.Path.home', return_value=home):
                return accounts.fetch_one('antigravity-oauth')

    def test_model_quota_is_not_a_five_hour_or_weekly_bucket(self):
        quota = {'remainingFraction': 0.23, 'resetTime': '2026-11-01T00:00:00Z'}
        result = self.pool_view({
            'apiQuota': {'models': {'gemini-2.5-pro': quota}},
            'groups': [{'name': 'gemini-2.5-pro', 'buckets': [
                {'remaining_fraction': 0.23, 'reset_time': quota['resetTime']}]}],
        })
        self.assertEqual(result['status'], 'ok')
        self.assertEqual(len(result['windows']), 1)
        window = result['windows'][0]
        self.assertIn('unknown window', window['label'])
        self.assertEqual(window['scope'], 'model')
        self.assertEqual(window['remaining_percent'], 23)
        self.assertEqual(window['reset_at'], quota['resetTime'])
        self.assertTrue(any('5h' in d and 'weekly' in d for d in result['details']))

    def test_named_windows_keep_independent_values_and_resets(self):
        result = self.pool_view({
            'apiQuota': {'models': {'gemini-2.5-pro': {'remainingFraction': 0.99}}},
            'groups': [
                {'name': 'gemini-5h', 'buckets': [{'remaining_fraction': 0.8, 'reset_time': 'short'}]},
                {'name': 'gemini-weekly', 'buckets': [{'remaining_fraction': 0.2, 'reset_time': 'long'}]},
                {'name': '3p-5h', 'buckets': [{'remainingFraction': 0.7, 'resetTime': 'claude-short'}]},
            ],
            'nativeQuota': {'groups': {
                '3p-weekly': {'quotaInfo': {'remainingFraction': 0.1, 'resetTime': 'claude-long'}},
                'gemini-argon-wtu-weekly': {'remainingFraction': 0.0, 'resetTime': 'argon-long'},
            }},
        })
        windows = {w['label']: w for w in result['windows']}
        for label, remaining, reset in [
            ('Gemini 5h', 80, 'short'),
            ('Gemini weekly', 20, 'long'),
            ('Claude 5h', 70, 'claude-short'),
            ('Claude weekly', 10, 'claude-long'),
            ('Argon weekly', 0, 'argon-long'),
        ]:
            self.assertEqual(windows[label]['remaining_percent'], remaining)
            self.assertEqual(windows[label]['reset_at'], reset)
        self.assertFalse(any('unknown window' in label for label in windows))

    def test_invalid_or_ambiguous_buckets_are_not_presented_as_quota(self):
        for bucket in [None, [], {'remaining_fraction': True},
                       {'remaining_fraction': 'NaN'}, {'remaining_fraction': 'Infinity'},
                       {'remaining_fraction': -0.1}, {'remaining_fraction': 1.1},
                       {'remaining_fraction': '1' * 400}]:
            with self.subTest(bucket=bucket):
                result = self.pool_view({'groups': [None, {'name': [], 'buckets': [bucket]},
                    {'name': 'gemini-weekly', 'buckets': [bucket]}]})
                self.assertEqual(result['windows'], [])
        result = self.pool_view({'groups': [{'name': 'gemini-weekly', 'buckets': [
            {'remaining_fraction': 0.8}, {'remaining_fraction': 0.2}]}]})
        self.assertEqual(result['windows'], [])

    def test_model_only_groups_remain_unclassified_when_api_quota_missing(self):
        result = self.pool_view({'groups': [{'name': 'claude-sonnet-4-6', 'buckets': [
            {'remaining_fraction': 0.4, 'reset_time': 'model-reset'}]}]})
        self.assertEqual(len(result['windows']), 1)
        self.assertEqual(result['windows'][0]['label'], 'Claude model quota (unknown window)')
        self.assertEqual(result['windows'][0]['remaining_percent'], 40)

    def test_null_alias_does_not_hide_a_valid_named_bucket(self):
        result = self.pool_view({'nativeQuota': {'groups': {
            'gemini-weekly': {'remainingFraction': None, 'remaining_fraction': 0.35,
                              'resetTime': None, 'reset_time': 'weekly-reset'},
        }}})
        self.assertEqual(len(result['windows']), 1)
        self.assertEqual(result['windows'][0]['remaining_percent'], 35)
        self.assertEqual(result['windows'][0]['used_percent'], 65)
        self.assertEqual(result['windows'][0]['reset_at'], 'weekly-reset')

    def test_bucket_ids_separate_windows_independently_of_group_name_and_order(self):
        result = self.pool_view({'groups': [
            {'name': 'Gemini Models', 'buckets': [
                {'id': 'gemini-weekly', 'window': 'weekly', 'remaining_fraction': 0.25, 'reset_time': 'g-long'},
                {'id': 'gemini-5h', 'window': '5h', 'remaining_fraction': 0.95, 'reset_time': 'g-short'},
            ]},
            {'name': 'Claude and GPT models', 'buckets': [
                {'id': '3p-5h', 'window': '5h', 'remaining_fraction': 0.8, 'reset_time': 'c-short'},
                None,
                {'id': '3p-weekly', 'window': 'weekly', 'remaining_fraction': 0.35, 'reset_time': 'c-long'},
            ]},
            {'name': 'Gemini 4 Argon', 'buckets': [
                {'id': 'gemini-argon-wtu-weekly', 'window': 'weekly', 'remaining_fraction': 0.0},
            ]},
        ]})
        windows = {w['label']: w for w in result['windows']}
        self.assertEqual(len(windows), 5)
        for label, remaining, reset in [
            ('Gemini 5h', 95, 'g-short'),
            ('Gemini weekly', 25, 'g-long'),
            ('Claude 5h', 80, 'c-short'),
            ('Claude weekly', 35, 'c-long'),
            ('Argon weekly', 0, None),
        ]:
            self.assertEqual(windows[label]['remaining_percent'], remaining)
            self.assertEqual(windows[label]['used_percent'], 100 - remaining)
            self.assertEqual(windows[label]['reset_at'], reset)

    def test_active_identity_reads_cli_token_file_fallback(self):
        import accounts
        import json
        import tempfile
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            state = home / '.local/state/agy-pool/state.json'
            state.parent.mkdir(parents=True)
            state.write_text(json.dumps({
                'queue': ['q1@example.com', 'q2@example.com'],
                'accounts': {
                    'q1@example.com': {'apiQuota': {'models': {'gemini-2.5-pro': {'remainingFraction': 1.0}}}},
                    'q2@example.com': {'apiQuota': {'models': {'gemini-2.5-pro': {'remainingFraction': 0.42}}}},
                }
            }))
            token = home / '.gemini/antigravity-cli/antigravity-oauth-token'
            token.parent.mkdir(parents=True)
            token.write_text(json.dumps({'id_token_email': 'q2@example.com'}))
            with patch('pathlib.Path.home', return_value=home):
                res = accounts.fetch_one('antigravity-oauth')
                self.assertEqual(res['status'], 'ok')
                details = res.get('details') or []
                self.assertTrue(any('q2@ex*** [Active]' in str(d) for d in details))
                windows = res.get('windows') or []
                self.assertTrue(len(windows) > 0)
                first_window = windows[0]
                assert isinstance(first_window, dict)
                self.assertEqual(first_window.get('remaining_percent'), 42.0)

    def test_local_usage_queries_specified_profile_state_db(self):
        import accounts
        import json
        import sqlite3
        import tempfile
        import time
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            profile_dir = home / '.hermes/profiles/testprof'
            profile_dir.mkdir(parents=True)
            db_path = profile_dir / 'state.db'
            con = sqlite3.connect(db_path)
            con.execute('CREATE TABLE sessions(id TEXT, started_at REAL, billing_provider TEXT, input_tokens INTEGER, output_tokens INTEGER)')
            con.execute('INSERT INTO sessions VALUES (?, ?, ?, ?, ?)', ('s1', time.time() - 3600, 'agy-gw', 500, 50))
            con.commit()
            con.close()

            state = home / '.local/state/agy-pool/state.json'
            state.parent.mkdir(parents=True)
            state.write_text(json.dumps({'queue': ['q@example.com'], 'accounts': {'q@example.com': {}}}))

            with patch('pathlib.Path.home', return_value=home):
                res = accounts.fetch_one('antigravity-oauth', home=profile_dir)
                self.assertEqual(res['status'], 'ok')
                details = res.get('details') or []
                self.assertTrue(any('Sessions 1 · Input 500 tokens · Output 50 tokens' in str(d) for d in details))


    def test_current_hermes_keeps_other_adapters_independent_of_nous(self):
        from unittest.mock import Mock, patch
        import accounts
        facade = SimpleNamespace(fetch_account_usage=Mock(return_value=None))
        nous = SimpleNamespace(_fetch_portal_account=Mock(return_value={}),
                               build_nous_credits_snapshot=Mock(return_value=None))
        with patch.dict(sys.modules, {'agent.account_usage': facade, 'agent.account_usage_nous': nous}):
            self.assertEqual(accounts.fetch_one('anthropic')['status'], 'unavailable')
            facade.fetch_account_usage.assert_called_once_with('anthropic', read_only=True)
            self.assertEqual(accounts.fetch_one('nous')['status'], 'unavailable')
            nous._fetch_portal_account.assert_called_once_with(8, stored_token_only=True)

    def test_plugin_providers_use_their_own_reading_and_hide_without_the_plugin(self):
        from unittest.mock import Mock, patch
        import accounts
        now = datetime.now(timezone.utc)
        shared = dict(fetched_at=now, plan=None, unavailable_reason=None, source='x')
        window = lambda label, used: SimpleNamespace(label=label, used_percent=used, reset_at=None, scope='account', detail=None)
        readings = {
            'muse-code': SimpleNamespace(**shared, windows=(window('5-hour', 12.0), window('Weekly', 40.0)), details=()),
            'opengateway': SimpleNamespace(**shared, windows=(), details=('Balance: $12.50 available',))}
        facade = SimpleNamespace(fetch_account_usage=Mock(side_effect=lambda name, read_only: readings.get(name)))
        with patch.dict(sys.modules, {'agent.account_usage': facade}):
            muse, balance = (accounts.fetch_one(name) for name in ('muse-code', 'opengateway'))
            self.assertEqual([(w['label'], w['remaining_percent']) for w in muse['windows']], [('5-hour', 88.0), ('Weekly', 60.0)])
            self.assertEqual((balance['status'], balance['details']), ('ok', ['Balance: $12.50 available']))
            readings.clear()
            for name in ('muse-code', 'opengateway'):
                self.assertIn(name, accounts.BACKGROUND_PROVIDERS)
                self.assertEqual(accounts.fetch_one(name)['status'], 'unavailable')

    def codex(self, rows, *, readings=None, strategy='fill_first', fetch=None):
        """collect_accounts against a fake Hermes that offers only read-only helpers.

        Any other name the adapter might reach for, such as load_pool, fails the import.
        """
        from contextlib import ExitStack
        from types import ModuleType
        from unittest.mock import patch
        import copy
        import accounts
        calls = []

        class Entry(SimpleNamespace):
            @classmethod
            def from_dict(cls, provider, row):
                blank = dict(label='', priority=0, access_token='', last_status=None, base_url='https://codex.test', request_count=0)
                return cls(**{**blank, **row})
            runtime_api_key = property(lambda self: self.access_token or '')
            runtime_base_url = property(lambda self: self.base_url)

        def usage(provider, *, base_url=None, api_key=None, read_only=False):
            calls.append((provider, base_url, api_key, read_only))
            if fetch:
                return fetch(api_key)
            used = (readings or {}).get(api_key)
            if isinstance(used, Exception):
                raise used
            return used if used is None else SimpleNamespace(
                source='usage_api', fetched_at=datetime.now(timezone.utc), plan='Plus', unavailable_reason=None,
                raw={'email': 'raw@example.test'}, identity='codex:acct-raw:user-raw', details=(),
                windows=(SimpleNamespace(label='Weekly', used_percent=used, reset_at=None, scope='account', detail=None),))

        def module(name, **values):
            result = ModuleType(name)
            vars(result).update(values)
            return result

        stored = copy.deepcopy(rows)
        fakes = [
            module('agent', __path__=[]), module('hermes_cli', __path__=[]),
            module('agent.account_usage', fetch_account_usage=usage),
            # Fixture tokens read "account/user/serial", as the real ones carry both claims.
            module('agent.account_usage_cache', _identity_id_for=lambda provider, entry:
                   'codex:' + ':'.join(entry.access_token.split('/')[:2]) if entry.access_token else 'entry:' + entry.id),
            module('agent.credential_pool', STATUS_DEAD='dead', PooledCredential=Entry,
                   get_pool_strategy=lambda provider: strategy),
            module('agent.credential_pool_selection',
                   eligible_pool_entries=lambda entries: [e for e in entries if e.access_token and not e.last_status],
                   pick_pool_entry=lambda entries, name: min(entries, key=lambda e: e.request_count) if name == 'least_used' else entries[0]),
            module('hermes_cli.auth', read_credential_pool=lambda provider: rows),
            module('hermes_cli.auth_codex', _codex_pool_route_base_url=lambda url: url),
        ]
        with ExitStack() as stack:
            stack.enter_context(patch.dict(sys.modules, {fake.__name__: fake for fake in fakes}))
            out = accounts.collect_accounts(['openai-codex'], budget=2)
        self.assertEqual(rows, stored, 'stored logins are never changed')
        self.assertTrue(all(call[3] for call in calls), 'every read is read-only')
        return out['accounts'], calls

    def test_each_codex_account_reports_its_own_quota_once(self):
        rows = [
            {'id': 'c', 'label': 'second-again', 'priority': 2, 'access_token': 'acct-b/user-1/2'},
            {'id': 'a', 'label': 'first', 'priority': 0, 'access_token': 'acct-a/user-1/1'},
            {'id': 'b', 'label': 'second', 'priority': 1, 'access_token': 'acct-b/user-1/1', 'base_url': 'https://gateway.test'},
            # Same workspace, other member: a separate allowance.
            {'id': 'd', 'label': 'first', 'priority': 3, 'access_token': 'acct-a/user-2/1'},
        ]
        found, calls = self.codex(rows, readings={
            'acct-a/user-1/1': 10.0, 'acct-b/user-1/1': 20.0, 'acct-b/user-1/2': 99.0, 'acct-a/user-2/1': 40.0})
        self.assertEqual([(a['label'], a['active'], a['status'], a['windows'][0]['remaining_percent']) for a in found],
                         [('first', True, 'ok', 90.0), ('second', False, 'ok', 80.0), ('first (3)', False, 'ok', 60.0)])
        self.assertEqual({a['provider'] for a in found}, {'openai-codex'})
        self.assertEqual(sorted(call[1:3] for call in calls), [
            ('https://codex.test', 'acct-a/user-1/1'), ('https://codex.test', 'acct-a/user-2/1'),
            ('https://gateway.test', 'acct-b/user-1/1')])
        self.assertNotRegex(str(found), r'acct-|user-|raw@')

    def test_a_failing_codex_account_is_listed_without_hiding_or_borrowing_others(self):
        rows = [{'id': 'a', 'label': 'expired', 'priority': 0, 'access_token': 'acct-a/user-1/1'},
                {'id': 'b', 'label': 'working', 'priority': 1, 'access_token': 'acct-b/user-1/1'},
                {'id': 'c', 'label': 'signed out', 'priority': 2, 'access_token': 'acct-c/user-1/1', 'last_status': 'dead'},
                {'id': 'd', 'label': 'empty', 'priority': 3},
                {'id': 'e', 'label': 'broken', 'priority': 4, 'access_token': 'acct-e/user-1/1'}]
        found, calls = self.codex(rows, readings={
            'acct-b/user-1/1': 30.0, 'acct-e/user-1/1': RuntimeError('SECRET acct-e')})
        self.assertEqual([(a['label'], a['status'], len(a['windows'])) for a in found], [
            ('expired', 'unavailable', 0), ('working', 'ok', 1), ('signed out', 'unavailable', 0),
            ('empty', 'unavailable', 0), ('broken', 'error', 0)])
        self.assertEqual(found[1]['windows'][0]['remaining_percent'], 70.0)
        self.assertNotIn('acct-c/user-1/1', [call[2] for call in calls], 'a dead login is not tried')
        self.assertNotRegex(str(found), 'SECRET|acct-')

    def test_a_second_login_of_the_same_account_stands_in_for_an_expired_one(self):
        rows = [{'id': 'a', 'label': 'one', 'priority': 0, 'access_token': 'acct-a/user-1/old'},
                {'id': 'b', 'label': 'one', 'priority': 1, 'access_token': 'acct-a/user-1/new'},
                {'id': 'c', 'label': 'two', 'priority': 2, 'access_token': 'acct-b/user-1/1'}]
        found, _ = self.codex(rows, readings={'acct-a/user-1/new': 5.0, 'acct-b/user-1/1': 50.0})
        self.assertEqual([(a['label'], a['windows'][0]['remaining_percent']) for a in found], [('one', 95.0), ('two', 50.0)])

    def test_a_slow_codex_account_times_out_alone(self):
        import threading
        release = threading.Event()
        self.addCleanup(release.set)
        now = datetime.now(timezone.utc)

        def fetch(token):
            if token.startswith('acct-a'):
                release.wait(10)
            return SimpleNamespace(source='usage_api', fetched_at=now, plan=None, unavailable_reason=None,
                                   windows=(), details=('Credits balance: $1.00',))
        found, _ = self.codex([{'id': 'a', 'label': 'slow', 'access_token': 'acct-a/user-1/1'},
                               {'id': 'b', 'label': 'fast', 'access_token': 'acct-b/user-1/1'}], fetch=fetch)
        self.assertEqual([(a['label'], a['status']) for a in found], [('slow', 'error'), ('fast', 'ok')])
        self.assertIn('timed out', found[0]['reason'])

    def test_one_codex_account_keeps_the_unlabelled_reading(self):
        one = {'id': 'a', 'label': 'one', 'access_token': 'acct-a/user-1/1'}
        for rows in ([], [one], [one, {**one, 'id': 'b', 'label': 'other', 'access_token': 'acct-a/user-1/2'}]):
            with self.subTest(logins=len(rows)):
                found, calls = self.codex(rows, readings={None: 25.0})
                self.assertEqual(calls, [('openai-codex', None, None, True)])
                self.assertEqual(len(found), 1)
                self.assertEqual(found[0]['windows'][0]['remaining_percent'], 75.0)
                self.assertNotIn('label', found[0])
                self.assertNotIn('active', found[0])

    def test_codex_labels_never_reveal_an_email_token_or_account_id(self):
        labels = ['me@example.test', 'eyJhbGciOi.abc', 'acct-2', 'for user-3 only', '', '  my   team  ']
        rows = [{'id': str(i), 'label': label, 'priority': i, 'access_token': f'acct-{i}/user-{i}/1'}
                for i, label in enumerate(labels)]
        found, _ = self.codex(rows)
        self.assertEqual([a['label'] for a in found],
                         ['Account 1', 'Account 2', 'Account 3', 'Account 4', 'Account 5', 'my team'])

    def test_the_active_codex_account_follows_the_pool_strategy(self):
        rows = [{'id': 'a', 'label': 'cooling', 'priority': 0, 'access_token': 'acct-a/u/1', 'last_status': 'exhausted'},
                {'id': 'b', 'label': 'next', 'priority': 1, 'access_token': 'acct-b/u/1', 'request_count': 9},
                {'id': 'c', 'label': 'idle', 'priority': 2, 'access_token': 'acct-c/u/1'}]
        for strategy, expected in (('fill_first', ['next']), ('round_robin', ['next']), ('least_used', ['idle']), ('random', [])):
            with self.subTest(strategy=strategy):
                found, _ = self.codex(rows, strategy=strategy)
                self.assertEqual([a['label'] for a in found if a['active']], expected)

    def test_model_resets_never_imply_period_or_full_unused_allowance(self):
        for hour in (1, 18):
            result = self.pool_view({'apiQuota': {
                'lastAttemptAt': '2026-01-01T00:00:00Z',
                'models': {name: {'remainingFraction': 0.28, 'resetTime': f'2026-01-01T{hour:02d}:00:00Z'}
                           for name in ('gemini-3.8-flash-tiered', 'gemini-4-argon-high')}}})
            self.assertEqual(len(result['windows']), 2)
            for window in result['windows']:
                self.assertEqual(window['scope'], 'model')
                self.assertIn('unknown window', window['label'])
            line = next(line for line in result['details'] if '[Active]' in line)
            self.assertIn('28.0%', line)
            self.assertNotIn('100.0%', line)
            self.assertNotIn('5h', line)
            self.assertNotIn('weekly', line)
            self.assertIn('Claude [Unknown]', line)

    def test_pool_without_measured_quota_or_usage_is_unavailable(self):
        self.assertEqual(self.pool_view({})['status'], 'unavailable')

    def test_many_unsupported_names_cannot_displace_known_adapters(self):
        import accounts
        out = accounts.collect_accounts(['unsupported'] + [f'a{i}' for i in range(100)] + ['openrouter'],
                                        fetch=lambda name: accounts.unavailable(name))
        self.assertIn('openrouter', {item['provider'] for item in out['accounts']})
        self.assertLessEqual(len(out['accounts']), 64)

    def test_pool_accounts_details_show_both_5h_and_weekly_quotas(self):
        result = self.pool_view({
            'apiQuota': {'models': {'gemini-2.5-pro': {'remainingFraction': 0.99}}},
            'groups': [
                {'name': 'Gemini Models', 'buckets': [
                    {'id': 'gemini-5h', 'remaining_fraction': 0.8},
                    {'id': 'gemini-weekly', 'remaining_fraction': 0.2},
                ]},
                {'name': 'Claude and GPT models', 'buckets': [
                    {'id': '3p-5h', 'remaining_fraction': 0.7},
                    {'id': '3p-weekly', 'remaining_fraction': 0.1},
                ]},
            ],
        })
        self.assertEqual(result['status'], 'ok')
        details = result.get('details') or []
        acc_line = [d for d in details if 'fixture [Active]' in d]
        self.assertTrue(len(acc_line) == 1)
        line = acc_line[0]
        self.assertIn('Gemini [5h 80.0% · weekly 20.0%]', line)
        self.assertIn('Claude [5h 70.0% · weekly 10.0%]', line)


if __name__ == '__main__': unittest.main()
