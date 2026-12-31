"""Stage each role using the image installer; each single-setting mutation must fail."""
import hashlib
import os
import runpy
from unittest import mock
import subprocess
import sys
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
            (root/'etc/mr-sitting/strict-memory').touch()
        if role == 'sitting-stick':
            for line in ('CONFIG_BLK_DEV_RAM=y', 'CONFIG_BLK_DEV_RAM_COUNT=1', 'CONFIG_BLK_DEV_RAM_SIZE=524288',
                         'CONFIG_DM_CRYPT=y', 'CONFIG_CRYPTO_XTS=y', 'CONFIG_CRYPTO_AES=y', 'CONFIG_EXT4_FS=y'):
                config.write_text((repo/cfg).read_text().replace(line+'\n', ''))
                rejects('missing '+line)
            config.write_bytes((repo/cfg).read_bytes())
            check(role, root, config.read_text(), cmdline)
            config.write_text((repo/cfg).read_text().replace(
                'CONFIG_INTEL_IOMMU_DEFAULT_ON=y', '# CONFIG_INTEL_IOMMU_DEFAULT_ON is not set'))
            rejects('device memory translation off by default')
            for key in ('MAGIC_SYSRQ', 'PROC_KCORE', 'DEBUG_FS'):
                config.write_text((repo/cfg).read_text().replace(f'# CONFIG_{key} is not set', f'CONFIG_{key}=y'))
                rejects(key)
            config.write_bytes((repo/cfg).read_bytes())
            program, record = root/'usr/bin/mr-sitting', root/'usr/lib/refugium/strict-helper.sha256'
            program.parent.mkdir(parents=True, exist_ok=True)
            program.write_bytes(b'test program')
            rejects('missing strict-helper.sha256')
            record.write_text('0'*64 + '\n')
            rejects('another strict-helper.sha256')
            record.write_text(hashlib.sha256(b'test program').hexdigest() + '\n')
            check(role, root, config.read_text(), cmdline)
            program.unlink()
            rejects('missing mr-sitting')
            record.unlink()
            point = root/'mnt/secure'
            for identity in ('geteuid', 'getegid'):
                with mock.patch.object(os, identity, return_value=getattr(os, identity)() + 1):
                    rejects('scratch folder identity mismatch ' + identity)
            point.chmod(0o700)
            rejects('writable scratch mount point')
            point.chmod(0)
            unit = root/'etc/systemd/system/refugium-secure-scratch.service'
            wants = root/'etc/systemd/system/multi-user.target.wants'/unit.name
            wants.unlink()
            rejects('scratch service not enabled')
            wants.symlink_to('../'+unit.name)
            for file in (unit, root/'usr/lib/refugium/secure-scratch'):
                good = file.read_bytes()
                file.unlink()
                rejects('missing '+file.name)
                file.write_bytes(good)
                file.chmod(0o755 if file != unit else 0o644)
            system = root/'etc/systemd/system'
            socket_unit = system/'refugium-scratch-wipe.socket'
            for file, old, new in ((unit, 'secure-scratch open', 'secure-scratch close'),
                                   (unit, 'secure-scratch close', 'secure-scratch open'),
                                   (socket_unit, 'SocketUser=1000', 'SocketUser=0'),
                                   (socket_unit, 'SocketMode=0600', 'SocketMode=0666'),
                                   (system/'refugium-scratch-wipe@.service', 'secure-scratch wipe',
                                    'secure-scratch close')):
                good = file.read_text()
                file.write_text(good.replace(old, new))
                rejects(f'{file.name} {new}')
                file.write_text(good)
            wants = system/'sockets.target.wants'/socket_unit.name
            wants.unlink()
            rejects('wipe socket not enabled')
            wants.symlink_to('../'+socket_unit.name)
            for name in ('usr/lib/refugium/scratch-ui', 'usr/share/refugium/scratch/wipe-0.png',
                         'usr/share/refugium/scratch/warning-9.png'):
                file = root/name
                good = file.read_bytes()
                file.unlink()
                rejects('missing '+file.name)
                file.write_bytes(good)
            check(role, root, config.read_text(), cmdline)
subprocess.run([sys.executable, '-B', repo/'tests/secure-scratch.py'], check=True)
subprocess.run([sys.executable, '-B', repo/'tests/scratch-controls.py'], check=True)
subprocess.run([sys.executable, '-B', repo/'tests/bootsel-access.py'], check=True)
subprocess.run([sys.executable, '-B', repo/'tests/install-applications.py'], check=True)
subprocess.run([sys.executable, '-B', repo/'tests/test_session_power.py'], check=True)
subprocess.run([sys.executable, '-B', repo/'tests/test_power_control.py'], check=True)
