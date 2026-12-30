#!/usr/bin/env python3
"""Check the installed image tree, its resolved kernel config and the UKI command line."""
import argparse
import configparser
import hashlib
import os
from pathlib import Path
import stat
import struct
import sys
import zlib
import tomllib


def embedded_config(kernel):
    """Read IKCONFIG from the gzip-compressed x86 boot payload used by all three roles."""
    image = kernel.read_bytes()
    if image[0x202:0x206] != b'HdrS':
        raise ValueError('expected an x86 Linux boot image')
    offset, size = struct.unpack_from('<II', image, 0x248)
    start = ((image[0x1f1] or 4) + 1) * 512 + offset
    payload = zlib.decompress(image[start:start + size], wbits=31)
    marker = b'IKCFG_ST\x1f\x8b\x08'
    config = payload.index(marker) + 8
    return zlib.decompress(payload[config:], wbits=31).decode()


def check(role, root, config, cmdline):
    flags = cmdline.rstrip('\0\n').split()
    if '--' in flags:
        flags = flags[:flags.index('--')]
    init_free = [v for v in flags if v.split('=', 1)[0].replace('-', '_') == 'init_on_free']
    if init_free != ['init_on_free=1'] or 'noresume' not in flags:
        raise ValueError('missing or conflicting boot memory settings')
    settings = config.splitlines()
    if '# CONFIG_SWAP is not set' not in settings or any(
            line.startswith(('CONFIG_SWAP=', 'CONFIG_HIBERNATION=')) for line in settings):
        raise ValueError('swap or hibernation kernel configuration')
    if role == 'node':
        return
    marker = (root/'etc/mr-sitting/strict-memory').lstat()
    if not stat.S_ISREG(marker.st_mode) or marker.st_size != 0:
        raise ValueError('strict-memory marker')
    terminal = tomllib.loads((root/'etc/refugium/alacritty.toml').read_text())
    if terminal['scrolling']['history'] != 0:
        raise ValueError('terminal scrollback')
    unit = configparser.ConfigParser(interpolation=None, strict=False)
    unit.read(root/'etc/systemd/system/refugium-session.service')
    if unit['Service']['LimitMEMLOCK'] != '536870912:536870912':
        raise ValueError('session memlock limit')
    if role == 'sitting-stick':
        check_doors(settings)
        check_scratch(root, settings)
        check_helper(root)


def check_doors(settings):
    """Device memory access is translated from the start, and the debugging doors are not built."""
    if 'CONFIG_INTEL_IOMMU_DEFAULT_ON=y' not in settings:
        raise ValueError('device memory translation is not on by default')
    for key in ('MAGIC_SYSRQ', 'PROC_KCORE', 'DEBUG_FS'):
        if f'# CONFIG_{key} is not set' not in settings:
            raise ValueError(f'CONFIG_{key} is not switched off')


def check_helper(root):
    """The recorded digest is the installed mr-sitting's. A public test image may carry neither."""
    record = root/'usr/lib/refugium/strict-helper.sha256'
    program = root/'usr/bin/mr-sitting'
    if not os.path.lexists(record) and not os.path.lexists(program):
        print('This image has no mr-sitting. Its session refuses to start.', file=sys.stderr)
        return
    if (not stat.S_ISREG(record.lstat().st_mode) or not stat.S_ISREG(program.lstat().st_mode)
            or record.read_text() != hashlib.sha256(program.read_bytes()).hexdigest() + '\n'):
        raise ValueError('strict helper digest')


def check_scratch(root, settings):
    """The encrypted RAM scratch folder: kernel parts, closed mount point, helper and service."""
    needed = {'CONFIG_BLK_DEV_RAM=y', 'CONFIG_BLK_DEV_RAM_COUNT=1', 'CONFIG_BLK_DEV_RAM_SIZE=524288',
              'CONFIG_BLK_DEV_DM=y', 'CONFIG_DM_CRYPT=y', 'CONFIG_CRYPTO_AES=y', 'CONFIG_CRYPTO_XTS=y',
              'CONFIG_EXT4_FS=y'}
    if not needed <= set(settings):
        raise ValueError('scratch folder kernel configuration')
    point = (root/'mnt/secure').lstat()
    # The image build runs as root, so the builder's own identity is root there.
    if (not stat.S_ISDIR(point.st_mode) or stat.S_IMODE(point.st_mode) != 0
            or (point.st_uid, point.st_gid) != (os.geteuid(), os.getegid())):
        raise ValueError('scratch mount point is not closed')
    if not stat.S_ISREG((root/'usr/lib/refugium/secure-scratch').lstat().st_mode):
        raise ValueError('scratch helper')
    name = 'refugium-secure-scratch.service'
    wants = root/'etc/systemd/system/multi-user.target.wants'/name
    if not wants.is_symlink() or os.readlink(wants) != '../' + name:
        raise ValueError('scratch service is not enabled')
    unit = configparser.ConfigParser(interpolation=None, strict=False)
    unit.read_string((root/'etc/systemd/system'/name).read_text())
    program = '/usr/lib/refugium/secure-scratch '
    if (unit['Service']['ExecStart'], unit['Service']['ExecStop']) != (program + 'open', program + 'close'):
        raise ValueError('scratch service commands')
    check_scratch_controls(root)


def check_scratch_controls(root):
    """The wipe socket and its one command, the holder's program and the panel images."""
    images = [f'usr/share/refugium/scratch/{name}-{tile}.png'
              for name, tiles in (('wipe', 3), ('warning', 10)) for tile in range(tiles)]
    for name in ('usr/lib/refugium/scratch-ui', *images):
        if not stat.S_ISREG((root/name).lstat().st_mode):
            raise ValueError('scratch controls')
    system = root/'etc/systemd/system'
    name = 'refugium-scratch-wipe.socket'
    wants = system/'sockets.target.wants'/name
    if not wants.is_symlink() or os.readlink(wants) != '../' + name:
        raise ValueError('scratch wipe socket is not enabled')
    listen = configparser.ConfigParser(interpolation=None, strict=False)
    listen.read_string((system/name).read_text())
    access = tuple(listen['Socket'][key] for key in ('SocketUser', 'SocketGroup', 'SocketMode'))
    if access != ('1000', '1000', '0600'):
        raise ValueError('scratch wipe socket access')
    service = configparser.ConfigParser(interpolation=None, strict=False)
    service.read_string((system/'refugium-scratch-wipe@.service').read_text())
    if service['Service']['ExecStart'] != '/usr/lib/refugium/secure-scratch wipe':
        raise ValueError('scratch wipe command')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('role', choices=['node', 'sitting-stick', 'signet-preview'])
    parser.add_argument('root', type=Path)
    parser.add_argument('kernel', type=Path)
    parser.add_argument('cmdline', type=Path)
    args = parser.parse_args()
    check(args.role, args.root, embedded_config(args.kernel), args.cmdline.read_text())
