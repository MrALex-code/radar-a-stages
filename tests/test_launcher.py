"""Local launcher tests; all installation and app process calls are mocked."""
import contextlib
import io
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import launch


class LaunchTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.manifest = self.root / launch.DEPENDENCY_FILE
        self.manifest.write_text('fixture', encoding='utf-8')
        self.env = self.root / '.venv'
        self.python = self.env / ('Scripts/python.exe' if launch.os.name == 'nt' else 'bin/python')
        self.stamp = self.env / launch.STAMP
        self.calls = []

    def fake_run(self, command, **kwargs):
        self.calls.append(command)
        self.assertEqual(kwargs.get('cwd'), self.root)
        self.assertFalse(kwargs.get('shell', False))
        if command[1:3] == ['-m', 'venv']:
            self.python.parent.mkdir(parents=True, exist_ok=True)
            self.python.touch()
        return subprocess.CompletedProcess(command, 0)

    def run_launcher(self, args, consent='oui', *, run=None):
        with patch.object(launch.subprocess, 'run', side_effect=run or self.fake_run), patch('builtins.input', return_value=consent), contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            return launch.main(args, root=self.root)

    def test_setup_only_after_consent_and_no_reinstall(self):
        self.assertEqual(self.run_launcher([], 'non'), 0)
        self.assertFalse(self.env.exists())
        self.assertEqual(self.calls, [])
        self.assertEqual(self.run_launcher(['--setup-only']), 0)
        self.assertEqual([x[1:3] for x in self.calls], [['-m','venv'],['-m','pip']])
        self.assertEqual(self.calls[-1][3:], ['install', *launch.INSTALL_ARGS])
        self.assertTrue(self.stamp.is_file())
        self.calls.clear()
        self.assertEqual(self.run_launcher(['--setup-only'], 'non'), 0)
        self.assertEqual(self.calls, [])
        self.assertEqual(self.run_launcher(['--no-browser'], 'non'), 0)
        self.assertEqual(self.calls, [[str(self.python),'-m',launch.APP_MODULE,'--no-browser']])

    def test_manifest_change_and_repair_are_explicit(self):
        self.assertEqual(self.run_launcher(['--setup-only']), 0)
        self.manifest.write_text('changed', encoding='utf-8')
        self.calls.clear()
        self.assertEqual(self.run_launcher(['--setup-only'], 'non'), 0)
        self.assertEqual(self.calls, [])
        self.assertEqual(self.run_launcher(['--setup-only']), 0)
        self.assertEqual(self.calls[0][1:3], ['-m','pip'])
        self.calls.clear()
        self.assertEqual(self.run_launcher(['--repair','--setup-only']), 0)
        self.assertIn('--force-reinstall', self.calls[0])
        self.assertEqual(len(self.calls), 1)

    def test_damaged_stamp_requires_consent_and_can_recover(self):
        self.assertEqual(self.run_launcher(['--setup-only']), 0)
        self.stamp.write_bytes(b'\xff')
        self.calls.clear()
        self.assertEqual(self.run_launcher(['--setup-only'], 'non'), 0)
        self.assertEqual(self.stamp.read_bytes(), b'\xff')
        self.assertEqual(self.calls, [])
        self.assertEqual(self.run_launcher(['--setup-only']), 0)
        self.assertEqual(self.calls[0][1:3], ['-m','pip'])
        self.assertEqual(len(self.stamp.read_text(encoding='ascii').strip()), 64)

    def test_failed_install_does_not_mark_ready(self):
        self.assertEqual(self.run_launcher(['--setup-only']), 0)
        self.calls.clear()
        def fail(command, **kwargs):
            raise subprocess.CalledProcessError(1, command)
        self.assertEqual(self.run_launcher(['--repair'], run=fail), 1)
        self.assertFalse(self.stamp.exists())
        self.assertEqual(self.calls, [])

    def test_help_does_not_touch_environment(self):
        with patch.object(launch.subprocess, 'run') as command, contextlib.redirect_stdout(io.StringIO()), self.assertRaises(SystemExit) as exc:
            launch.main(['--help'], root=self.root)
        self.assertEqual(exc.exception.code, 0)
        command.assert_not_called()
        self.assertFalse(self.env.exists())
