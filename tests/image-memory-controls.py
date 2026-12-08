"""Stage each role using the image installer; each single-setting mutation must fail."""
import runpy
import subprocess
import tempfile
from pathlib import Path

repo = Path(__file__).resolve().parents[1]
check = runpy.run_path(str(repo/'scripts/check-image-memory.py'))['check']
cmdline = (repo/'image/boot/cmdline').read_text()
for role, cfg in [('sitting-stick','image/kernel/sitting.config'), ('node','image/kernel/node.config'),
                  ('signet-preview','preview/signet/kernel.config')]:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        config = root/'resolved.config'
        config.write_bytes((repo/cfg).read_bytes())
        if role != 'node':
            subprocess.run([repo/'scripts/install-session-memory', role, root], check=True)
        check(role, root, config.read_text(), cmdline)
        def rejects(label, args=cmdline):
            try:
                check(role, root, config.read_text(), args)
            except (ValueError, FileNotFoundError):
                print(f'{role} rejected {label}')
                return
            raise AssertionError(f'{role} accepted {label}')
        rejects('clearing disabled', cmdline.replace('init_on_free=1', 'init_on_free=0'))
        rejects('resume enabled', cmdline.replace('noresume', ''))
        for key in ('SWAP', 'HIBERNATION'):
            config.write_text((repo/cfg).read_text()+f'\nCONFIG_{key}=y\n')
            rejects(key)
        config.write_bytes((repo/cfg).read_bytes())
        if role != 'node':
            for name, text, bad in [('etc/refugium/alacritty.toml','history = 0','history = 10'),
                                    ('etc/systemd/system/refugium-session.service','536870912','67108864')]:
                file = root/name
                good = file.read_text()
                file.write_text(good.replace(text, bad))
                rejects(name)
                file.write_text(good)
            (root/'etc/mr-sitting/strict-memory').unlink()
            rejects('missing strict-memory')
