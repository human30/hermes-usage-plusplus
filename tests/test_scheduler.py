"""Execute installer with scheduler cmdlets mocked; never access real tasks."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# Python imports this at startup, so the real worker runs without any network access.
OFFLINE = """
import sys
sys.path.insert(0, {root!r})
import pricing_catalog
good = b'{{"data": [{{"id": "vendor/fresh", "pricing": {{"prompt": "0.000002", "completion": "0.000009"}}}}]}}'
def fetch(deadline):
    result = {{name: pricing_catalog._SourceError('timeout') for name in pricing_catalog.SOURCES}}
    if {healthy}:
        result['nous'] = good
    return result
pricing_catalog._fetch_sources = fetch
"""


class RefreshTests(unittest.TestCase):
    """A scheduled refresh that refreshed nothing must not look like a success."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name) / 'home'
        self.source = Path(folder.name) / 'source'
        self.home.mkdir()
        self.source.mkdir()

    def offline(self, healthy):
        (self.source / 'sitecustomize.py').write_text(
            OFFLINE.format(root=str(ROOT), healthy=healthy), encoding='utf-8')
        return {**os.environ, 'PYTHONPATH': str(self.source), 'PYTHONDONTWRITEBYTECODE': '1'}

    def worker(self, kind, env):
        run = subprocess.run([sys.executable, str(ROOT / 'worker.py'), kind, '--home', str(self.home)],
                             capture_output=True, text=True, encoding='utf-8', timeout=20, env=env)
        return run.returncode, json.loads(run.stdout)

    def check(self, report, healthy):
        self.assertEqual(report['status'], 'ok' if healthy else 'error')
        sources = report['pricing']['sources']
        self.assertEqual(sources['nous']['status'], 'ok' if healthy else 'error')
        self.assertEqual(sources['openai']['error'], 'timeout')
        self.assertEqual(report['pricing']['price_count'], 1)

    def test_worker_fails_only_when_no_source_was_refreshed(self):
        code, report = self.worker('prices', self.offline(True))
        self.assertEqual(code, 0)
        self.check(report, True)
        env = self.offline(False)
        code, report = self.worker('prices', env)
        self.assertEqual(code, 1)
        self.check(report, False)
        self.assertIn('Last good rates retained', report['error'])
        # The page only reads the catalog, where the last good rates still count.
        code, report = self.worker('pricing-status', env)
        self.assertEqual((code, report['status'], report['pricing']['price_count']), (0, 'ok', 1))

    def test_worker_reports_an_unwritable_cache_as_a_failure(self):
        (self.home / 'cache').write_text('not a folder')
        code, report = self.worker('prices', self.offline(True))
        self.assertEqual((code, report['status']), (1, 'error'))

    @unittest.skipUnless(shutil.which('powershell.exe'), 'Windows PowerShell required')
    def test_scheduled_script_keeps_the_report_and_fails_with_the_worker(self):
        saved = self.home / 'cache' / 'usage-plus' / 'last-scheduled-refresh.json'
        def run(env):
            result = subprocess.run(
                ['powershell.exe', '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass', '-File',
                 str(ROOT / 'scripts' / 'refresh-prices.ps1'), '-Python', sys.executable,
                 '-HermesHome', str(self.home), '-HermesSource', str(self.source)],
                capture_output=True, text=True, timeout=60, env=env)
            return result, json.loads(saved.read_text(encoding='utf-8-sig'))
        for healthy in (True, False):
            result, report = run(self.offline(healthy))
            self.assertEqual(result.returncode, int(not healthy), result.stderr)
            self.check(report, healthy)
        # A worker that dies without an answer replaces the old report as well.
        env = self.offline(False)
        (self.source / 'sitecustomize.py').write_text('import os; os._exit(7)', encoding='utf-8')
        before = time.time()
        result, report = run(env)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual(report['status'], 'error')
        self.assertIn('exit code 7', report['error'])
        self.assertGreater(report['fetched_at'], before - 5)
        self.assertEqual(list((self.home / 'cache' / 'scratch').iterdir()), [])


@unittest.skipUnless(shutil.which('powershell.exe'), 'Windows PowerShell required')
class SchedulerTests(unittest.TestCase):
    def run_installer(self, existing):
        script = str(ROOT / 'scripts' / 'install-schedule.ps1').replace("'", "''")
        existing = existing.replace("'", "''")
        command = r'''
$ErrorActionPreference = 'Stop'
$global:Registered = $false
function Get-ScheduledTask { param($TaskName, $ErrorAction) [pscustomobject]@{Actions=@([pscustomobject]@{Arguments='EXISTING'})} }
function New-ScheduledTaskAction { param($Execute,$Argument) [pscustomobject]@{Arguments=$Argument} }
function New-ScheduledTaskTrigger { param([switch]$Daily,$At,[switch]$AtLogOn,$User) 'trigger' }
function New-ScheduledTaskSettingsSet { param([switch]$StartWhenAvailable,$MultipleInstances,$ExecutionTimeLimit,[switch]$AllowStartIfOnBatteries,[switch]$DontStopIfGoingOnBatteries) 'settings' }
function New-ScheduledTaskPrincipal { param($UserId,$LogonType,$RunLevel) 'principal' }
function Register-ScheduledTask { param($TaskName,$Action,$Trigger,$Settings,$Principal,$Description,[switch]$Force) $global:Registered=$true; [pscustomobject]@{TaskName=$TaskName;State='mock'} }
try {
    & 'INSTALLER' -Python 'C:\fake\python.exe' -HermesHome 'C:\profiles\default' -HermesSource 'C:\fake\source' | Out-Null
    if (-not $global:Registered) { throw 'Mock registration not reached' }
    Write-Output 'REGISTERED'
} catch {
    if ($global:Registered) { throw 'Registered before rejecting conflict' }
    Write-Output ('REJECTED: ' + $_.Exception.Message)
}
'''.replace('EXISTING', existing).replace('INSTALLER', script)
        result = subprocess.run(['powershell.exe', '-NoProfile', '-NonInteractive', '-Command', command],
                                capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout.strip()

    def test_existing_task_requires_exact_script_and_quoted_home(self):
        refresh = str(ROOT / 'scripts' / 'refresh-prices.ps1')
        for name, arguments, accepted in (
            ('same', f'-File "{refresh}" -HermesHome "C:\\profiles\\default"', True),
            ('other_profile', f'-File "{refresh}" -HermesHome "C:\\profiles\\other"', False),
            ('home_prefix', f'-File "{refresh}" -HermesHome "C:\\profiles\\default-extra"', False),
            ('missing_home', f'-File "{refresh}"', False),
            ('other_script', '-File "C:\\other.ps1" -HermesHome "C:\\profiles\\default"', False),
        ):
            with self.subTest(name=name):
                output = self.run_installer(arguments)
                self.assertEqual(output == 'REGISTERED', accepted, output)
                if not accepted:
                    self.assertIn('refusing to overwrite', output)


@unittest.skipUnless(shutil.which('sh') and sys.platform != 'win32', 'POSIX shell required')
class SystemdTests(unittest.TestCase):
    def setUp(self):
        import tempfile
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.root = self.base / 'Usage & prices #10% $user'
        shutil.copytree(ROOT / 'scripts', self.root / 'scripts')
        (self.root / 'pricing_maintenance.py').touch()
        self.calls = self.base / 'systemctl-log'
        command = self.base / 'systemctl'
        command.write_text('#!/bin/sh\necho "$*" >> "$CALL_LOG"\n')
        command.chmod(0o700)

    def install(self, *args):
        import os
        return subprocess.run(['sh', str(self.root / 'scripts/install-schedule.sh'), '--python',
                               sys.executable, *args], capture_output=True, text=True, timeout=10,
                              env={**os.environ, 'PATH': f"{self.base}:{os.environ['PATH']}",
                                   'CALL_LOG': str(self.calls), 'XDG_CONFIG_HOME': str(self.base)})

    def test_render_only_never_enables_a_timer_and_quotes_real_paths(self):
        for _ in range(2):
            result = self.install('--at', '23:59', '--no-enable')
            self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(self.calls.exists())
        service = self.base / 'systemd/user/usage-plus-prices.service'
        self.assertIn('Usage & prices #10%% $$user/pricing_maintenance.py" --all-homes', service.read_text())
        timer = self.base / 'systemd/user/usage-plus-prices.timer'
        self.assertIn('23:59:00', timer.read_text())
        service.write_text(f'# {self.root}\nExecStart=/other\n')
        self.assertIn('refusing to overwrite', self.install().stderr)
        self.assertFalse(self.calls.exists())

    def test_rejects_impossible_hours_before_installing(self):
        for value in ('24:00', '29:30', '07:60'):
            self.assertEqual(self.install('--at', value).returncode, 2)
        self.assertFalse(self.calls.exists())
        self.assertEqual(self.install().returncode, 0)
        self.assertIn('enable --now usage-plus-prices.timer', self.calls.read_text())


if __name__ == '__main__':
    unittest.main()
