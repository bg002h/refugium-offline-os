"""Exercise the staged picotool version check without a device."""
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

CHECK = Path(__file__).resolve().parents[1] / 'scripts/check-picotool-version.py'


class VersionCheck(unittest.TestCase):
    def test_staged_program(self):
        for reply, status, expected in (
            (None, 0, False),
            ('picotool v1.9.9', 0, False),
            ('picotool v2.0.0', 0, True),
            ('picotool v2.1.1 (Linux, GNU-12.2.0, Release)', 0, True),
            ('picotool version 3.0.0', 0, True),
            ('picotool v2.0.0', 1, False),
            ('library v2.0.0', 0, False),
            ('picotool v2.0.0-rc1', 0, False),
            ('', 0, False),
        ):
            with self.subTest(reply=reply, status=status), tempfile.TemporaryDirectory() as d:
                exe = Path(d) / 'staged picotool'
                if reply is not None:
                    exe.write_text(f"""#!/bin/sh
[ "$#" = 1 ] && [ "$1" = version ] || exit 2
echo '{reply}'
exit {status}
""")
                    exe.chmod(0o700)
                result = subprocess.run([sys.executable, CHECK, exe], capture_output=True)
                self.assertEqual(result.returncode, 0 if expected else 1, result.stderr)


if __name__ == '__main__':
    unittest.main()
