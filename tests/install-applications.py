"""Install a bundle of stand-in programs and check what lands in the root filesystem."""
import hashlib
import json
from pathlib import Path
import runpy
import stat
import subprocess
import sys
import tempfile
import unittest

REPO = Path(__file__).resolve().parents[1]
NAMES = json.loads((REPO/'image/profiles/sitting-stick.json').read_text())['applications']


def sha(data):
    return hashlib.sha256(data).hexdigest()


class Install(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root, self.bundle = Path(work.name)/'root', Path(work.name)/'bundle'
        self.root.mkdir()
        self.bundle.mkdir()
        self.programs = {name: f'#!/bin/sh\necho {name}\n'.encode() for name in NAMES}
        self.programs['picotool'] = b'#!/bin/sh\necho picotool v2.1.0\n'

    def manifest(self):
        rows = []
        for name, data in self.programs.items():
            (self.bundle/name).write_bytes(data)
            rows.append({'name': name, 'revision': 'a'*40, 'source': name, 'source_sha256': sha(data),
                         'artifact': name, 'artifact_sha256': sha(data), 'license': 'fixture',
                         'recipe_sha256': 'b'*64, 'lockfile_sha256': 'c'*64,
                         'policy': 'strict' if name == 'mr-sitting' else 'standard'})
        data = json.dumps({'role': 'sitting-stick', 'applications': rows}).encode()
        (self.bundle/'inputs.json').write_bytes(data)
        return sha(data)

    def run_install(self, digest):
        return subprocess.run([sys.executable, '-B', REPO/'scripts/install-applications', self.root,
                               self.bundle, '--trusted-digest', digest], capture_output=True, text=True)

    def test_every_program_and_the_digest_that_the_session_checks(self):
        done = self.run_install(self.manifest())
        self.assertEqual((done.returncode, done.stderr), (0, ''))
        self.assertEqual({p.name for p in (self.root/'usr/bin').iterdir()}, set(NAMES))
        for name, data in self.programs.items():
            path = self.root/'usr/bin'/name
            self.assertEqual(path.read_bytes(), data)
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o755)
        record = self.root/'usr/lib/refugium/strict-helper.sha256'
        self.assertEqual(record.read_text(), sha(self.programs['mr-sitting'])+'\n')
        self.assertEqual(stat.S_IMODE(record.stat().st_mode), 0o644)
        runpy.run_path(str(REPO/'scripts/check-image-memory.py'))['check_helper'](self.root)

    def test_a_bundle_that_does_not_verify_installs_nothing(self):
        digest = self.manifest()
        changed = self.bundle/'mr-sitting'
        changed.write_bytes(b'other')
        for args in (digest, '0'*64):
            refused = self.run_install(args)
            self.assertEqual((refused.returncode, refused.stderr),
                             (1, 'A required image input is missing or failed verification.\n'))
            self.assertEqual(list(self.root.iterdir()), [])
        del self.programs['ms']
        self.assertEqual(self.run_install(self.manifest()).returncode, 1)
        self.assertEqual(list(self.root.iterdir()), [])

    def test_a_program_already_there_is_not_replaced(self):
        (self.root/'usr/bin').mkdir(parents=True)
        (self.root/'usr/bin'/NAMES[0]).write_bytes(b'kept')
        self.assertEqual(self.run_install(self.manifest()).returncode, 1)
        self.assertEqual((self.root/'usr/bin'/NAMES[0]).read_bytes(), b'kept')

    def test_an_old_picotool_is_refused(self):
        self.programs['picotool'] = b'#!/bin/sh\necho picotool v1.1.2\n'
        refused = self.run_install(self.manifest())
        self.assertEqual(refused.returncode, 1)
        self.assertIn('2.0.0 or later', refused.stderr)

    def test_a_seed_creator_with_another_digest_is_not_installed(self):
        config = self.root/'etc/refugium/weston.ini'
        config.parent.mkdir(parents=True)
        config.write_bytes((REPO/'image/session/weston.ini').read_bytes())
        binary = self.bundle/'seed'
        binary.write_bytes(b'seed creator')
        def install(*digest):
            return subprocess.run([REPO/'scripts/install-seed-creator', self.root, binary, *digest],
                                  capture_output=True).returncode
        self.assertEqual(install(), 2)
        self.assertEqual(install(sha(b'other')), 1)
        self.assertFalse((self.root/'usr/bin/refugium-seed').exists())
        self.assertNotIn('refugium-seed', config.read_text())
        self.assertEqual(install(sha(b'seed creator')), 0)
        self.assertIn('path=/usr/bin/refugium-seed\n', config.read_text())


if __name__ == '__main__':
    unittest.main()
