"""Test the panel and the fixed shutdown request without contacting the system."""
import configparser
import contextlib
import io
from pathlib import Path
import runpy
import subprocess
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SOCKET = '/run/refugium-poweroff.sock'
PROGRAM = '/usr/lib/refugium/power-ui'


class PowerControl(unittest.TestCase):
    def test_confirmation(self):
        power = runpy.run_path(str(ROOT / 'image/stick/power-ui'))['power']
        for answer in ('', 'Y', 'yes', ' y', 'y ', EOFError, KeyboardInterrupt, 'y'):
            with self.subTest(answer=answer), patch('socket.socket') as socket:
                client = socket.return_value.__enter__.return_value
                client.recv.side_effect = [b'que', b'ued\n', b'']
                out = io.StringIO()
                with contextlib.redirect_stdout(out), patch('builtins.input', side_effect=[answer, '']):
                    power()
                self.assertTrue(out.getvalue().startswith(
                    'Power off the computer?\nEverything not transferred to another medium is lost.\n'
                    'Type y and press Enter to power off. Anything else cancels.\n'))
                if answer == 'y':
                    client.connect.assert_called_once_with(SOCKET)
                    client.send.assert_not_called()
                    client.sendall.assert_not_called()
                    self.assertNotIn('could not', out.getvalue())
                else:
                    socket.assert_not_called()
                    self.assertIn('Cancelled. Nothing was changed.', out.getvalue())

    def test_no_answer(self):
        power = runpy.run_path(str(ROOT / 'image/stick/power-ui'))['power']
        for reply in (b'', b'other\n', TimeoutError, ConnectionResetError):
            with self.subTest(reply=reply), patch('socket.socket') as socket:
                client = socket.return_value.__enter__.return_value
                client.recv.side_effect = [reply, b'']
                out = io.StringIO()
                with contextlib.redirect_stdout(out), patch('builtins.input', side_effect=['y', '']):
                    power()
                self.assertIn('The computer could not be powered off. Hold its power button until it turns off.', out.getvalue())

    def test_install(self):
        for role, conf, terminal in (
            ('sitting-stick', 'image/session/weston.ini', '/usr/bin/alacritty --config-file /etc/refugium/alacritty.toml -e '),
            ('signet-preview', 'preview/signet/root/etc/refugium/weston.ini', '/usr/bin/weston-terminal --shell='),
        ):
            with self.subTest(role=role), tempfile.TemporaryDirectory(dir=ROOT) as tmp:
                root = Path(tmp)
                subprocess.run([ROOT/'scripts/install-session-memory', role, root], check=True)
                icon = '/usr/share/refugium/icons/power.png'
                self.assertIn(f'[launcher]\nicon={icon}\ndisplayname=Power off\npath={terminal}{PROGRAM}\n',
                              (ROOT/conf).read_text())
                self.assertTrue((root/icon[1:]).read_bytes().startswith(b'\x89PNG'))
                ui = root/PROGRAM[1:]
                self.assertEqual(ui.read_bytes(), (ROOT/'image/stick/power-ui').read_bytes())
                self.assertEqual(ui.stat().st_mode & 0o777, 0o755)
                units = root/'etc/systemd/system'
                name = 'refugium-poweroff.socket'
                self.assertEqual((units/'sockets.target.wants'/name).resolve(strict=True), units/name)
                config = configparser.ConfigParser()
                config.read(units/name)
                self.assertEqual(dict(config['Socket']), dict(listenstream=SOCKET, socketuser='1000',
                    socketgroup='1000', socketmode='0600', accept='yes', maxconnections='1', removeonstop='yes'))
                service = (units/'refugium-poweroff@.service').read_text().split('[Service]\n')[1]
                self.assertEqual(service.splitlines(), ['Type=oneshot', 'StandardInput=socket',
                    'StandardOutput=socket', 'StandardError=journal',
                    """ExecStart=/bin/sh -c 'trap "" TERM; /usr/bin/systemctl --quiet --no-block poweroff && echo queued'"""])

                # The short press is ignored only while the session and the socket run.
                name = 'refugium-power-key.service'
                self.assertEqual((units/'refugium-session.service.wants'/name).resolve(strict=True), units/name)
                config = configparser.ConfigParser()
                config.read(units/name)
                bound = 'refugium-session.service refugium-poweroff.socket'
                self.assertEqual((config['Unit']['BindsTo'], config['Unit']['After']), (bound, bound))
                self.assertIn('/run/user/1000/wayland-0', config['Service']['ExecStartPre'])
                self.assertTrue(config['Service']['ExecStart'].startswith(
                    '/usr/bin/systemd-inhibit --what=handle-power-key --mode=block '))


if __name__ == '__main__':
    unittest.main()
