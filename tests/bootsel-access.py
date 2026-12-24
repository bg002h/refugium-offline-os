"""The session user can open a SeedHammer in BOOTSEL: staged udev rule and session groups."""
import configparser
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
# Groups that Ubuntu's base-passwd creates. A unit naming a missing group does not start.
BASE_GROUPS = {'plugdev', 'video'}


def granted(rules, attributes):
    """(MODE, GROUP) the rules give one USB device. Only the forms this repository uses."""
    mode = group = None
    for line in rules.splitlines():
        if not line.strip() or line.startswith('#'):
            continue
        parts = re.findall(r'([A-Z]+(?:\{\w+\})?)(==|=)"([^"]*)"', line)
        if ', '.join(f'{k}{op}"{v}"' for k, op, v in parts) != line:
            raise ValueError('unreadable rule: ' + line)
        if all(attributes.get(k) == v for k, op, v in parts if op == '=='):
            assigned = {k: v for k, op, v in parts if op == '='}
            mode = assigned.get('MODE', mode)
            group = assigned.get('GROUP', group)
    return mode, group


def usb(vendor, product):
    return {'SUBSYSTEM': 'usb', 'ENV{DEVTYPE}': 'usb_device',
            'ATTR{idVendor}': vendor, 'ATTR{idProduct}': product}


class BootselAccess(unittest.TestCase):
    def test_s3_k18_09_the_session_user_can_open_a_bootsel_device(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            subprocess.run([REPO / 'scripts/install-session-memory', 'sitting-stick', root], check=True)
            files = sorted((root / 'etc/udev/rules.d').glob('*.rules'))
            # A later distribution rule would overwrite MODE. Check the staged
            # filename, since udev sorts rules across directories by basename.
            bootsel = [f.name for f in files if f.name.endswith("-refugium-bootsel.rules")]
            self.assertEqual(len(bootsel), 1)
            self.assertGreater(bootsel[0], "50-udev-default.rules")
            rules = ''.join(path.read_text() for path in files)
            unit = configparser.ConfigParser(interpolation=None, strict=False)
            unit.read(root / 'etc/systemd/system/refugium-session.service')
        groups = set(unit['Service']['SupplementaryGroups'].split())
        mode, group = granted(rules, usb('2e8a', '000f'))
        self.assertEqual(mode, '0660')
        self.assertIn(group, groups & BASE_GROUPS)
        for other in (usb('2e8a', '000a'), usb('1d6b', '000f')):
            self.assertEqual(granted(rules, other), (None, None))


if __name__ == '__main__':
    unittest.main()
