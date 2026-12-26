#!/usr/bin/env python3
"""Check the authenticated staged picotool before packing the sitting image."""
import argparse
from pathlib import Path
import re
import subprocess
import sys


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('binary', type=Path)
    args = parser.parse_args()
    try:
        result = subprocess.run(
            [args.binary.absolute(), 'version'], capture_output=True, timeout=10, check=True
        )
        reply = result.stdout.decode('utf-8').strip()
        match = re.fullmatch(
            r'picotool (?:version )?v?([0-9]+)\.([0-9]+)\.([0-9]+)(?: \([^()\r\n]*\))?',
            reply,
        )
        if match and tuple(map(int, match.groups())) >= (2, 0, 0):
            return 0
    except (OSError, subprocess.SubprocessError, ValueError):
        pass
    print('Expected a working staged picotool reporting version 2.0.0 or later.', file=sys.stderr)
    return 1


if __name__ == '__main__':
    sys.exit(main())
