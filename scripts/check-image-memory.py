#!/usr/bin/env python3
"""Check the installed image tree, its resolved kernel config and the UKI command line."""
import argparse
import configparser
from pathlib import Path
import stat
import struct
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


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('role', choices=['node', 'sitting-stick', 'signet-preview'])
    parser.add_argument('root', type=Path)
    parser.add_argument('kernel', type=Path)
    parser.add_argument('cmdline', type=Path)
    args = parser.parse_args()
    check(args.role, args.root, embedded_config(args.kernel), args.cmdline.read_text())
