"""Synthetic Antigravity CLI output only. Do not run a real CLI from unit tests."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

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
        self.assertEqual(windows['Gemini 5시간 한도 (현재 계정)']['remaining_percent'], 90.5)
        self.assertEqual(windows['Gemini 주간 한도 (현재 계정)']['used_percent'], 73)
        self.assertEqual(windows['Gemini 주간 한도 (현재 계정)']['reset_at'], '2030-01-01T12:00:00Z')
        self.assertEqual(windows['Claude·GPT 5시간 한도 (현재 계정)']['remaining_percent'], 0)
        self.assertIsNone(windows['Claude·GPT 주간 한도 (현재 계정)']['reset_at'])
        self.assertEqual(windows['Claude·GPT 주간 한도 (현재 계정)']['used_percent'], 0)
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
