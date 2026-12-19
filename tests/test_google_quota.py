"""Synthetic Hermes Google AI Ultra snapshots and Antigravity CLI output only."""
import json
import os
from datetime import datetime, timezone, timedelta
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import accounts
import worker


def response(buckets):
    return json.dumps({'status': 'SUCCESS', 'response': 'private@example.test',
                       'command': {'name': 'usage', 'data': {'groups': [
                           {'name': 'private-group', 'buckets': buckets}]}}}).encode()


class GoogleQuotaTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.session = self.root / '.gemini/antigravity-cli/antigravity-oauth-token'
        self.session.parent.mkdir(parents=True)
        self.session.write_text('test-only')
        self.binary = self.root / '.local/bin' / ('agy.exe' if os.name == 'nt' else 'agy')
        self.binary.parent.mkdir(parents=True)
        self.binary.touch(mode=0o700)
        home = patch('pathlib.Path.home', return_value=self.root)
        home.start()
        self.addCleanup(home.stop)
        runner = patch('subprocess.run')
        self.run_cli = runner.start()
        self.addCleanup(runner.stop)

    def test_cli_discovered_without_hermes_google_provider_or_usage_history(self):
        config = SimpleNamespace(load_config_readonly=lambda: {})
        original = accounts.collect_accounts
        def only_google(providers, **kwargs):
            self.assertIn('antigravity-oauth', providers)
            return original(['antigravity-oauth'], **kwargs)
        self.run_cli.return_value = SimpleNamespace(returncode=0, stdout=response([
            {'id': 'gemini-weekly', 'window': 'weekly', 'remaining_fraction': 0.27,
             'reset_time': '2030-01-01T12:00:00Z'},
            {'id': '3p-5h', 'window': '5h', 'remaining_fraction': 0},
            {'id': '3p-weekly', 'window': 'weekly', 'remaining_fraction': 1},
            {'id': 'gemini-5h', 'window': '5h', 'remaining_fraction': 0.905}]))
        with patch.dict(sys.modules, {'hermes_cli.config': config}), \
                patch.object(accounts, 'collect_accounts', side_effect=only_google), \
                patch.dict(os.environ, {'OPENAI_API_KEY': 'test-secret'}):
            snapshot = worker.accounts(self.root / '.hermes')
        account, = snapshot['accounts']
        self.assertEqual(account['status'], 'ok')
        self.assertEqual(account['source'], 'Google Antigravity CLI')
        self.assertNotIn('private', str(account))
        windows = {item['label']: item for item in account['windows']}
        self.assertEqual(len(windows), 4)
        self.assertEqual(windows['Gemini 5h']['remaining_percent'], 90.5)
        self.assertEqual(windows['Gemini weekly']['used_percent'], 73)
        self.assertEqual(windows['Gemini weekly']['reset_at'], '2030-01-01T12:00:00Z')
        self.assertEqual(windows['Claude·GPT 5h']['remaining_percent'], 0)
        self.assertIsNone(windows['Claude·GPT weekly']['reset_at'])
        self.assertEqual(windows['Claude·GPT weekly']['used_percent'], 0)
        self.run_cli.assert_called_once()
        args, opts = self.run_cli.call_args
        self.assertEqual(args[0], [str(self.binary), 'usage', '--json'])
        self.assertNotIn('OPENAI_API_KEY', opts['env'])
        self.assertIs(opts['stdin'], subprocess.DEVNULL)
        self.assertLess(opts['timeout'], 22)
        self.assertFalse(opts.get('shell'))

    def test_missing_session_or_existing_pool_never_invokes_cli(self):
        self.session.unlink()
        self.assertFalse(accounts.antigravity_available())
        self.assertEqual(accounts.fetch_one('antigravity-oauth')['status'], 'unavailable')
        self.session.touch()
        state = self.root / '.local/state/agy-pool/state.json'
        state.parent.mkdir(parents=True)
        state.write_text(json.dumps({'current': 'fixture', 'accounts': {'fixture': {
            'nativeQuota': {'groups': {'gemini-weekly': {'remainingFraction': .3}}}}}}))
        self.assertTrue(accounts.antigravity_available())
        result = accounts.fetch_one('agy-gw')
        self.assertEqual(result['windows'][0]['remaining_percent'], 30)
        self.run_cli.assert_not_called()

    def test_malformed_data_and_timeouts_do_not_leak_output_or_guess_remaining_quota(self):
        for bad in [b'invalid-private', b'[]', response([None]),
                    response([{'id':'gemini-5h', 'window':'weekly', 'remaining_fraction':.9}]),
                    response([{'id':'unknown', 'window':'5h', 'remaining_fraction':1}]),
                    response([{'id':'gemini-weekly', 'remaining_fraction':True}]),
                    response([{'id':'gemini-weekly', 'remaining_fraction':1.1}]),
                    response([{'id':'gemini-5h', 'remaining_fraction':.2}]).replace(b'SUCCESS', b'ERROR')]:
            self.run_cli.return_value = SimpleNamespace(returncode=0, stdout=bad)
            out = accounts.fetch_one('antigravity-oauth')
            self.assertNotEqual(out['status'], 'ok')
            self.assertNotIn('private', str(out))
        for error in [subprocess.TimeoutExpired('private', 5), OSError('private')]:
            self.run_cli.side_effect = error
            out = accounts.fetch_one('antigravity-oauth')
            self.assertEqual(out['status'], 'error')
            self.assertNotIn('private', str(out))

    def test_partial_windows_and_missing_reset(self):
        self.run_cli.return_value = SimpleNamespace(returncode=0, stdout=response([
            {'id': 'gemini-weekly', 'remaining_fraction': .4, 'reset_time': 'private'},
            {'id': 'gemini-5h', 'remaining_fraction': None}]))
        item, = accounts.fetch_one('google-antigravity')['windows']
        self.assertEqual(item['remaining_percent'], 40)
        self.assertIsNone(item['reset_at'])


class GoogleUltraTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime.now(timezone.utc)
        self.reset = self.now + timedelta(days=8)
        self.window = SimpleNamespace(label='Monthly allowance', used_percent=10.7, reset_at=self.reset)
        self.snapshot = SimpleNamespace(provider='google-ai-ultra', fetched_at=self.now,
            windows=(self.window,), unavailable_reason=None, identity='private@example.test',
            raw={'token': 'SECRET'}, model_shares=(('gemini-example', 60), ('other-model', 40),
                ('private@example.test', 100), ('invalid', float('nan')), ('bad', 120), None))
        self.fetch = Mock(return_value=self.snapshot)
        self.signed_in = {'google-ai-ultra': 'Google AI Ultra'}
        stubs = patch.dict(sys.modules, {
            'agent.account_usage': SimpleNamespace(fetch_account_usage=self.fetch),
            'hermes_cli.model_picker_usage': SimpleNamespace(on_demand_usage_providers=lambda: self.signed_in),
            'hermes_cli.config': SimpleNamespace(load_config_readonly=lambda: {}),
        })
        stubs.start()
        self.addCleanup(stubs.stop)

    def test_monthly_allowance_with_no_cli_history_or_selected_google_model(self):
        collect = accounts.collect_accounts
        def only_ultra(names, **kwargs):
            self.assertIn('google-ai-ultra', names)
            self.assertNotIn('antigravity-oauth', names)
            return collect(['google-ai-ultra'], **kwargs)
        with tempfile.TemporaryDirectory() as tmp, patch.object(accounts, 'antigravity_available', return_value=False), \
                patch.object(accounts, 'collect_accounts', side_effect=only_ultra):
            row, = worker.accounts(Path(tmp))['accounts']
        self.fetch.assert_called_once_with('google-ai-ultra', read_only=True)
        self.assertEqual(row['status'], 'ok')
        window, = row['windows']
        self.assertEqual(window['label'], 'Monthly allowance')
        self.assertEqual(window['remaining_percent'], 89.3)
        self.assertEqual(window['reset_at'], self.reset.isoformat())
        self.assertEqual(row['details'], ['Share of usage · gemini-example 60% · other-model 40%'])
        self.assertNotIn('private', str(row))
        self.assertNotIn('SECRET', str(row))

    def test_daily_or_weekly_limits_are_never_inferred_from_the_monthly_balance(self):
        self.window.used_percent = 100
        self.window.reset_at = None
        window, = accounts.fetch_one('google-ai-ultra')['windows']
        self.assertEqual(window['remaining_percent'], 0)
        self.assertIsNone(window['reset_at'])
        self.window.used_percent = 0
        row = accounts.fetch_one('google-ai-ultra')
        self.assertEqual(row['windows'][0]['remaining_percent'], 100)
        self.assertEqual(row['details'], [])

    def test_signed_out_or_missing_account_never_falls_back_to_cli(self):
        self.signed_in.clear()
        with patch.object(accounts, '_fetch_antigravity_cli') as cli:
            self.assertEqual(accounts.fetch_one('google-ai-ultra')['status'], 'unavailable')
            self.fetch.assert_not_called()
            cli.assert_not_called()

    def test_background_poll_ignores_ultra_even_if_configured(self):
        sys.modules['hermes_cli.config'].load_config_readonly = lambda: {
            'providers': {'google-ai-ultra': {}, 'google-account': {}, 'solstice': {}, 'gemini': {}}}
        with tempfile.TemporaryDirectory() as tmp, patch.object(accounts, 'antigravity_available', return_value=True), \
                patch.object(accounts, 'collect_accounts') as collect:
            worker.accounts(Path(tmp), background=True)
        names = collect.call_args.args[0]
        self.assertIn('antigravity-oauth', names)
        self.assertFalse({'google-ai-ultra', 'google-account', 'solstice', 'gemini'} & names)

    def test_google_rows_are_adjacent_in_the_same_order_as_after_a_poll(self):
        providers = ['openai-codex', 'google-ai-ultra', 'anthropic', 'google-antigravity', 'nous']
        data = accounts.collect_accounts(providers, fetch=lambda slug: {'provider': slug})
        self.assertEqual([row['provider'] for row in data['accounts']], [
            'anthropic', 'antigravity-oauth', 'google-ai-ultra', 'nous', 'openai-codex'])

    def test_unavailable_or_expired_and_invalid_quota_are_not_displayed(self):
        for bad in [None, True, 101, -1, '12', float('nan'), float('inf')]:
            self.window.used_percent = bad
            self.assertEqual(accounts.fetch_one('google-ai-ultra')['windows'], [])
        self.window.used_percent = 50
        self.window.reset_at = self.now - timedelta(seconds=1)
        self.assertEqual(accounts.fetch_one('google-ai-ultra')['windows'], [])
        self.snapshot.unavailable_reason = 'private error'
        self.assertNotIn('private', str(accounts.fetch_one('google-ai-ultra')))
        self.fetch.return_value = None
        self.assertEqual(accounts.fetch_one('google-ai-ultra')['windows'], [])
