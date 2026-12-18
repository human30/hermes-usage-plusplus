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
        self.assertIn('기간 미확인', window['label'])
        self.assertEqual(window['scope'], 'model')
        self.assertEqual(window['remaining_percent'], 23)
        self.assertEqual(window['reset_at'], quota['resetTime'])
        self.assertTrue(any('5시간' in d and '주간' in d for d in result['details']))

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
            ('Gemini 5시간 한도 (현재 계정)', 80, 'short'),
            ('Gemini 주간 한도 (현재 계정)', 20, 'long'),
            ('Claude 5시간 한도 (현재 계정)', 70, 'claude-short'),
            ('Claude 주간 한도 (현재 계정)', 10, 'claude-long'),
            ('Argon 주간 한도 (현재 계정)', 0, 'argon-long'),
        ]:
            self.assertEqual(windows[label]['remaining_percent'], remaining)
            self.assertEqual(windows[label]['reset_at'], reset)
        self.assertFalse(any('기간 미확인' in label for label in windows))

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
        self.assertEqual(result['windows'][0]['label'], 'Claude 모델 쿼터 (기간 미확인)')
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
            ('Gemini 5시간 한도 (현재 계정)', 95, 'g-short'),
            ('Gemini 주간 한도 (현재 계정)', 25, 'g-long'),
            ('Claude 5시간 한도 (현재 계정)', 80, 'c-short'),
            ('Claude 주간 한도 (현재 계정)', 35, 'c-long'),
            ('Argon 주간 한도 (현재 계정)', 0, None),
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
                self.assertTrue(any('세션 1개 · 입력 500 tokens · 출력 50 tokens' in str(d) for d in details))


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

    def test_model_resets_never_imply_period_or_full_unused_allowance(self):
        for hour in (1, 18):
            result = self.pool_view({'apiQuota': {
                'lastAttemptAt': '2026-01-01T00:00:00Z',
                'models': {name: {'remainingFraction': 0.28, 'resetTime': f'2026-01-01T{hour:02d}:00:00Z'}
                           for name in ('gemini-3.8-flash-tiered', 'gemini-4-argon-high')}}})
            self.assertEqual(len(result['windows']), 2)
            for window in result['windows']:
                self.assertEqual(window['scope'], 'model')
                self.assertIn('기간 미확인', window['label'])
            line = next(line for line in result['details'] if '[Active]' in line)
            self.assertIn('28.0%', line)
            self.assertNotIn('100.0%', line)
            self.assertNotIn('5시간', line)
            self.assertNotIn('주간', line)
            self.assertIn('Claude [미확인]', line)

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
        self.assertIn('Gemini [5시간 80.0% · 주간 20.0%]', line)
        self.assertIn('Claude [5시간 70.0% · 주간 10.0%]', line)


if __name__ == '__main__': unittest.main()
