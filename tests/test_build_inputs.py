"""Unprivileged checks on synthetic boot inputs and published instructions."""
import hashlib
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]


class Inputs(unittest.TestCase):
    def test_pins(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as work:
            files=[Path(work)/name for name in ('linux','efi','tool')]
            keys=['KERNEL_SHA256','UKI_STUB_SHA256','BUSYBOX_SHA256']
            for path in files:
                path.write_bytes(path.name.encode())
            pins={key:hashlib.sha256(path.read_bytes()).hexdigest() for key,path in zip(keys,files)}
            def stage(values):
                with tempfile.TemporaryDirectory(dir=work) as dest:
                    proc=subprocess.run(['sh',ROOT/'scripts/stage-boot-inputs',*files,dest],
                                        env={'PATH':os.environ['PATH'],**values},capture_output=True)
                    if proc.returncode==0:
                        for name,path in zip(('kernel','stub','busybox'),files):
                            self.assertEqual((Path(dest)/name).read_bytes(),path.read_bytes())
                    return proc.returncode
            self.assertEqual(stage(pins),0)
            for key in keys:
                self.assertNotEqual(stage({**pins,key:'0'*64}),0)
                self.assertNotEqual(stage({k:v for k,v in pins.items() if k!=key}),0)

    def test_usage(self):
        proc=subprocess.run(['bash',ROOT/'preview/signet/build'],capture_output=True)
        self.assertEqual(proc.returncode,2)
        self.assertIn(b'SEED_CREATOR_SHA256',proc.stderr)

    def test_digest_commands(self):
        """The preview README's own commands give the digests of the files inside the packages."""
        readme=(ROOT/'preview/signet/README.md').read_text()
        blocks=[part.split('```')[0] for part in readme.split('```sh\n')[1:]]
        block,=[text for text in blocks if 'UKI_STUB_SHA256=' in text]
        files={'systemd-boot-efi':'usr/lib/systemd/boot/efi/linuxx64.efi.stub','busybox-static':'usr/bin/busybox'}
        tools={
            'dpkg-query':'echo 1:2-3',
            'dpkg-deb':'[ "$1" = --fsys-tarfile ] && cat "$2"',
            'apt-get':'[ "$1" = download ] && shift\nfor want; do [ "${want#*=}" = 1:2-3 ] || exit 1\n'
                      'tar -cf "${want%%=*}_1%3a2-3_amd64.deb" -C "$PACKAGES/${want%%=*}" .; done'}
        with tempfile.TemporaryDirectory(dir=ROOT) as work:
            work=Path(work)
            (work/'bin').mkdir()
            for name,text in tools.items():
                (work/'bin'/name).write_text('#!/bin/sh\n'+text+'\n')
                (work/'bin'/name).chmod(0o755)
            for package,name in files.items():
                (work/package/name).parent.mkdir(parents=True)
                (work/package/name).write_text(package)
            env={'PATH':f"{work/'bin'}:{os.environ['PATH']}",'PACKAGES':str(work),'TMPDIR':str(work)}
            proc=subprocess.run(['bash','-euo','pipefail','-c',block+'\nenv'],env=env,capture_output=True,text=True)
        self.assertEqual(proc.returncode,0,proc.stderr)
        for key,package in (('UKI_STUB_SHA256','systemd-boot-efi'),('BUSYBOX_SHA256','busybox-static')):
            self.assertIn(f'{key}={hashlib.sha256(package.encode()).hexdigest()}',proc.stdout.splitlines())

    def test_recipe(self):
        text=' '.join((ROOT/'image/tools/refugium-seed/README.md').read_text().split())
        for phrase in ('discard only its second bit','ASCII digits','first 16 bytes','all 32 bytes'):
            self.assertIn(phrase,text)


if __name__=='__main__':
    unittest.main()
