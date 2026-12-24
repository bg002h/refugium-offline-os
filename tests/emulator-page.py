"""The stick ships the SeedHammer emulator page that a practice serves (K18 item 13 (e))."""
import contextlib
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import tempfile
import unittest
from unittest import mock

REPO = Path(__file__).resolve().parents[1]
# The names and the folder that mr-sitting reads (crates/mr-sitting/src/emulator.rs).
NAMES = ('index.html', 'wasm_exec.js', 'emu.wasm')
FOLDER = 'usr/share/mr-sitting/emulator'
SEEDHAMMER = '3f11d13e08ee89471153b96387fd8fe338f25549'
DIFFERS = 'differs from image/emulator.lock.json; nothing was installed'


def mode(path):
    return stat.S_IMODE(path.stat().st_mode)


class Installed(unittest.TestCase):
    """install-emulator, run from a copy whose lock names small test files."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        work = Path(tmp.name)
        self.built, self.root = work / 'built', work / 'root'
        self.built.mkdir()
        self.root.mkdir()
        (work / 'scripts').mkdir()
        (work / 'image').mkdir()
        self.script = work / 'scripts/install-emulator'
        shutil.copy(REPO / 'scripts/install-emulator', self.script)
        files = {}
        for name in NAMES:
            (self.built / name).write_bytes(name.encode())
            files[name] = hashlib.sha256(name.encode()).hexdigest()
        (work / 'image/emulator.lock.json').write_text(json.dumps({'files': files}))

    def install(self):
        return subprocess.run([self.script, self.root, self.built], capture_output=True, text=True,
                              umask=0o077)

    def test_emu_page_on_stick_installs_the_files_readable_by_the_holder(self):
        result = self.install()
        self.assertEqual(result.returncode, 0, result.stderr)
        folder = self.root / FOLDER
        self.assertEqual(sorted(p.name for p in folder.iterdir()), sorted(NAMES))
        for name in NAMES:
            self.assertEqual((folder / name).read_bytes(), name.encode())
            self.assertEqual(mode(folder / name), 0o644)
        for part in (folder, folder.parent, folder.parent.parent):
            self.assertEqual(mode(part), 0o755, part)

    def test_emu_page_on_stick_installs_nothing_when_a_file_differs(self):
        (self.built / 'emu.wasm').write_bytes(b'another build')
        result = self.install()
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual(result.stderr, f'emu.wasm {DIFFERS}\n')
        self.assertFalse((self.root / 'usr').exists())

    def test_emu_page_on_stick_installs_nothing_when_a_file_is_missing(self):
        (self.built / 'wasm_exec.js').unlink()
        result = self.install()
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual(result.stderr, f'wasm_exec.js {DIFFERS}\n')
        self.assertFalse((self.root / 'usr').exists())


class Pinned(unittest.TestCase):
    def test_emu_page_on_stick_pins_the_commit_the_go_and_the_three_hashes(self):
        lock = json.loads((REPO / 'image/emulator.lock.json').read_text())
        self.assertEqual(lock['repository'], 'https://github.com/bg002h/seedhammer')
        self.assertEqual(lock['commit'], SEEDHAMMER)
        self.assertEqual(lock['go'], 'go1.25.10')
        self.assertEqual(sorted(lock['files']), sorted(NAMES))
        for digest in lock['files'].values():
            self.assertRegex(digest, r'\A[0-9a-f]{64}\Z')


class Rootfs(unittest.TestCase):
    """build-rootfs.py up to its last step, with every command recorded instead of run."""

    def build(self, *argv):
        spec = importlib.util.spec_from_file_location('build_rootfs', REPO / 'scripts/build-rootfs.py')
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        calls = []

        def run(args, **_):
            parts = [str(a) for a in args]
            calls.append(parts)
            if parts[0] == 'mmdebstrap':
                chroot = Path(next(p for p in parts if p.endswith('/chroot')))
                (chroot / 'etc').mkdir(parents=True)
                (chroot / 'usr/lib').mkdir(parents=True)
                (chroot / 'usr/lib/os-release').write_text('ID=ubuntu\nVERSION_CODENAME=noble\n')
            return subprocess.CompletedProcess(parts, 0)

        with tempfile.TemporaryDirectory() as tmp:
            keyring = Path(tmp) / 'keyring'
            keyring.write_bytes(b'keyring')
            base = json.loads((REPO / 'image/base.lock.json').read_text())
            base['archive_keyring_sha256'] = hashlib.sha256(b'keyring').hexdigest()
            tree = Path(tmp) / 'tree'
            shutil.copytree(REPO / 'image', tree / 'image')
            (tree / 'image/base.lock.json').write_text(json.dumps(base))
            module.ROOT = tree
            (Path(tmp) / 'built').mkdir()
            argv = [a.replace('BUILT', str(Path(tmp) / 'built')) for a in argv]
            argv = ['build-rootfs.py', *argv, '--archive-keyring', str(keyring)]
            argv.insert(2, str(Path(tmp) / 'work'))
            error = io.StringIO()
            code = 0
            with mock.patch('sys.argv', argv), mock.patch.object(os, 'geteuid', return_value=0), \
                    mock.patch.object(subprocess, 'run', run), \
                    mock.patch.object(subprocess, 'check_output', return_value=base['mmdebstrap_version']), \
                    contextlib.redirect_stderr(error):
                try:
                    module.main()
                except SystemExit as stop:
                    code = stop.code
        return code, error.getvalue(), calls

    def installs(self, calls):
        return [c for c in calls if c[0].endswith('scripts/install-emulator')]

    def test_emu_page_on_stick_is_installed_by_the_stick_root_filesystem(self):
        code, error, calls = self.build('sitting-stick', '--emulator', 'BUILT')
        self.assertEqual(code, 0, error)
        [call] = self.installs(calls)
        self.assertTrue(call[1].endswith('/work/chroot'), call)
        self.assertTrue(call[2].endswith('/built'), call)

    def test_emu_page_on_stick_no_stick_root_filesystem_without_the_page(self):
        code, error, calls = self.build('sitting-stick')
        self.assertEqual(code, 2, error)
        self.assertIn('the sitting-stick role requires --emulator', error)
        self.assertEqual(calls, [])

    def test_emu_page_on_stick_the_node_takes_no_page(self):
        code, error, calls = self.build('node', '--emulator', 'BUILT')
        self.assertEqual(code, 2, error)
        self.assertIn('--emulator requires the sitting-stick role', error)
        self.assertEqual(calls, [])
        code, error, calls = self.build('node')
        self.assertEqual(code, 0, error)
        self.assertEqual(self.installs(calls), [])


if __name__ == '__main__':
    unittest.main()
