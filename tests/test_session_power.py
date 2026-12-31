"""Read the installed policies in fresh image trees without a running session."""
import configparser
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class SessionPower(unittest.TestCase):
    def policy(self, root, folder, section, expected):
        path = root / 'etc/systemd' / folder / '90-refugium.conf'
        config = configparser.ConfigParser()
        config.optionxform = str
        config.read_string(path.read_text())
        self.assertEqual(config.sections(), [section])
        self.assertEqual(dict(config[section]), expected)

    def test_staged_roles(self):
        keys = ['IdleAction', 'HandleLidSwitch', 'HandleLidSwitchExternalPower',
                'HandleLidSwitchDocked']
        for button in ('Power', 'Reboot', 'Suspend', 'Hibernate'):
            keys.extend([f'Handle{button}Key', f'Handle{button}KeyLongPress'])
        sleep = ['AllowSuspend', 'AllowHibernation', 'AllowHybridSleep',
                 'AllowSuspendThenHibernate']
        for role in ('sitting-stick', 'signet-preview'):
            with self.subTest(role=role), tempfile.TemporaryDirectory(dir=ROOT) as tmp:
                root = Path(tmp)
                subprocess.run([ROOT/'scripts/install-session-memory', role, root], check=True)
                self.policy(root, 'logind.conf.d', 'Login', {**dict.fromkeys(keys, 'ignore'), 'HandlePowerKey': 'poweroff'})
                self.policy(root, 'sleep.conf.d', 'Sleep', dict.fromkeys(sleep, 'no'))
                for unit in ('poweroff.target', 'systemd-poweroff.service'):
                    self.assertFalse((root/'etc/systemd/system'/unit).is_symlink())


if __name__ == '__main__':
    unittest.main()
