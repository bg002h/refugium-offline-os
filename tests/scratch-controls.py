"""Component rows for the holder's side of the scratch folder: wipe now, the warning on screen
and the terminal's temporary files. No privileged command runs here."""
import configparser
import contextlib
import fcntl
import io
import os
from pathlib import Path
import pty
import runpy
import select
import socket
import struct
import subprocess
import sys
import tempfile
import termios
import threading
import time
import unittest
from unittest import mock

REPO = Path(__file__).resolve().parents[1]
BASE = runpy.run_path(str(REPO / 'tests/secure-scratch.py'))
Staged, OPEN = BASE['Staged'], BASE['OPEN']
UNMOUNT, CLOSE_MAPPING, FLUSH = BASE['UNMOUNT'], BASE['CLOSE_MAPPING'], BASE['FLUSH']
UI = REPO / 'image/stick/scratch-ui'
EMULATOR = REPO / 'image/stick/x-terminal-emulator'
SOCKET_UNIT = 'refugium-scratch-wipe.socket'
SERVICE_UNIT = 'refugium-scratch-wipe@.service'
SOCKET = '/run/refugium-scratch-wipe.sock'
ROW = '9 1 253:0 / /mnt/secure rw,nosuid,nodev - ext4 /dev/mapper/securemem rw\n'

QUESTION = ('Wipe the scratch folder (/mnt/secure)?\n'
            'Everything in it is lost for good. A new, empty folder is opened.\n'
            'Only this folder is wiped, not other memory.\n'
            'Type y and press Enter to wipe. Anything else cancels.\n')
ANSWERS = {
    'wiped': 'Wiped. The scratch folder is new and empty.',
    'busy': 'Nothing was wiped. The folder could not be unmounted: a program may still have a file open in it '
            'or be working inside it. Close that program and try again.',
    'sitting': 'Nothing was wiped. A sitting is running. Finish it or close its window, then try again.',
    'none': 'There is no scratch folder to wipe. Nothing was changed.',
    'check-failed': 'Nothing was wiped. The state of the folder could not be checked. Power off to clear memory.',
    'close-failed': 'Not wiped. The folder is closed to you, but its key may still be in memory. '
                    'New terminals use ordinary memory for temporary files. Close open terminals. Try again, or power off.',
    'flush-failed': 'Wiped: the key is destroyed. But a memory buffer could not be flushed and no new folder '
                    'was opened. New terminals use ordinary memory for temporary files. Close open terminal windows. Power off to clear memory.',
    'reopen-failed': 'Wiped. A new folder could not be opened. Temporary files stay in ordinary memory until '
                     'power-off. Close open terminal windows; new ones use ordinary memory.',
    'unavailable': 'The wipe control is not available. Nothing was wiped. Power off to clear memory.',
    'unknown': 'No clear answer. Another wipe may be running. Wait for its result. If there is none, the wipe is unconfirmed. Power off to clear memory.',
}
BANNER = 'No encrypted scratch folder: temporary files stay in ordinary memory until power-off. You can go on.'
EXPLAIN = ('The encrypted scratch folder is not available.\n'
           'Temporary files stay in ordinary memory until power-off.\n'
           'You can go on with the sitting.\n')


class Wipe(Staged):
    """secure-scratch wipe: one status word on stdout, never "wiped" with the mapping open."""

    def wipe(self):
        helper = runpy.run_path(str(BASE['HELPER']))
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            status = helper['main'](['wipe'], self.root)
        return status, out.getvalue()

    def opened(self):
        self.assertEqual(self.run_helper('open')[0], 0)
        self.forget_calls()

    def process(self, pid, name):
        (self.root / 'proc' / pid).mkdir()
        (self.root / 'proc' / pid / 'comm').write_text(name + '\n')

    def test_wipe_closes_then_opens_a_new_folder(self):
        self.opened()
        self.process('41', 'bash')
        self.assertEqual(self.wipe(), (0, 'wiped\n'))
        self.assertEqual(self.calls(), [UNMOUNT, CLOSE_MAPPING, FLUSH, *OPEN])

    def test_wipe_refuses_while_a_sitting_runs(self):
        for name in ('mr-sitting', 'mr-finalize-sit'):
            with self.subTest(name):
                self.process('42', name)
                (self.root / 'dev/mapper/securemem').touch()
                (self.root / 'proc/self/mountinfo').write_text(ROW)
                self.assertEqual(self.wipe(), (1, 'sitting\n'))
                self.assertEqual(self.calls(), [])
                (self.root / 'proc/42/comm').unlink()
                (self.root / 'proc/42').rmdir()

    def test_wipe_with_no_folder_changes_nothing(self):
        self.assertEqual(self.wipe(), (1, 'none\n'))
        self.assertEqual(self.calls(), [])

    def test_wipe_refuses_while_a_program_holds_the_folder(self):
        self.opened()
        os.environ['FAKE_FAIL'] = 'umount*'
        self.assertEqual(self.wipe(), (1, 'busy\n'))
        self.assertEqual(self.calls(), [UNMOUNT])
        self.assertIn('/mnt/secure', (self.root / 'proc/self/mountinfo').read_text())

    def test_wipe_never_says_wiped_when_the_mapping_stays(self):
        self.opened()
        os.environ['FAKE_FAIL'] = 'cryptsetup close*'
        self.assertEqual(self.wipe(), (1, 'close-failed\n'))
        self.assertEqual(self.calls(), [UNMOUNT, CLOSE_MAPPING])

    def test_wipe_checks_the_kernel_after_a_close_that_claims_success(self):
        self.opened()
        fake = self.root / 'bin/cryptsetup'
        fake.write_text('#!/bin/sh\nprintf "cryptsetup %s\\n" "$*" >> "$FAKE_ROOT/calls"\n')
        self.assertEqual(self.wipe(), (1, 'close-failed\n'))
        self.assertEqual(self.calls(), [UNMOUNT, CLOSE_MAPPING, FLUSH])

    def test_wipe_after_a_failed_close_can_be_tried_again(self):
        self.opened()
        os.environ['FAKE_FAIL'] = 'cryptsetup close*'
        self.wipe()
        self.forget_calls()
        os.environ['FAKE_FAIL'] = 'nothing'
        self.assertEqual(self.wipe(), (0, 'wiped\n'))
        self.assertEqual(self.calls(), [CLOSE_MAPPING, FLUSH, *OPEN])

    def test_wipe_opens_nothing_after_a_failed_flush(self):
        self.opened()
        os.environ['FAKE_FAIL'] = 'blockdev*'
        self.assertEqual(self.wipe(), (1, 'flush-failed\n'))
        self.assertEqual(self.calls(), [UNMOUNT, CLOSE_MAPPING, FLUSH])

    def test_wipe_fails_closed_when_the_new_folder_cannot_be_opened(self):
        for pattern, undone in (('cryptsetup open*', OPEN[:1]),
                                ('mkfs.ext4*', [*OPEN[:2], CLOSE_MAPPING, FLUSH]),
                                ('install*', [*OPEN[:5], UNMOUNT, CLOSE_MAPPING, FLUSH])):
            with self.subTest(pattern):
                os.environ['FAKE_FAIL'] = 'nothing'
                self.opened()
                os.environ['FAKE_FAIL'] = pattern
                self.assertEqual(self.wipe(), (1, 'reopen-failed\n'))
                self.assertEqual(self.calls(), [UNMOUNT, CLOSE_MAPPING, FLUSH, *undone])
                self.assertNotIn('/mnt/secure', (self.root / 'proc/self/mountinfo').read_text())
                self.forget_calls()

    def test_wipe_says_nothing_was_wiped_when_the_state_cannot_be_read(self):
        (self.root / 'proc/self/mountinfo').unlink()
        self.assertEqual(self.wipe(), (1, 'check-failed\n'))
        self.assertEqual(self.calls(), [])

    def test_wipe_does_not_claim_anything_when_the_state_is_lost_midway(self):
        self.opened()
        fake = self.root / 'bin/umount'
        fake.write_text('#!/bin/sh\n/bin/rm "$FAKE_ROOT/proc/self/mountinfo"\nexit 1\n')
        self.assertEqual(self.wipe(), (1, 'unknown\n'))


class Holder(unittest.TestCase):
    """scratch-ui: the window of the wipe control, the warning and the session start."""

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        for directory in ('proc/self', 'mnt/secure', 'run', 'etc/refugium'):
            (self.root / directory).mkdir(parents=True)
        (self.root / 'proc/self/mountinfo').write_text(ROW)
        (self.root / 'mnt/secure/tmp').mkdir(mode=0o700)
        self.ui = runpy.run_path(str(UI))

    def serve(self, reply):
        server = socket.socket(socket.AF_UNIX)
        server.bind(str(self.root / SOCKET.lstrip('/')))
        server.listen(1)
        self.addCleanup(server.close)
        asked = []

        def answer():
            connection, _ = server.accept()
            with connection:
                asked.append(True)
                connection.sendall(reply.encode())
        thread = threading.Thread(target=answer, daemon=True)
        thread.start()
        return asked, thread

    def window(self, typed, reply=None):
        asked = None
        if reply is not None:
            asked, thread = self.serve(reply)
        lines = iter(typed)

        def read(*_):
            try:
                return next(lines)
            except StopIteration:
                raise EOFError
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.ui['wipe'](self.root, read)
        if reply is not None:
            thread.join(timeout=2)
            self.assertFalse(thread.is_alive())
        return out.getvalue(), asked

    def test_the_window_asks_once_and_wipes_on_y(self):
        for word, sentence in ANSWERS.items():
            if word == 'unavailable':
                continue
            with self.subTest(word):
                (self.root / SOCKET.lstrip('/')).unlink(missing_ok=True)
                output, asked = self.window(['y', ''], word + '\n')
                self.assertEqual(output, QUESTION + 'Wiping...\n' + sentence + '\nPress Enter to close this window.\n')
                self.assertEqual(asked, [True])

    def test_anything_but_y_cancels_without_asking_the_system(self):
        for typed in (['', ''], ['n', ''], ['yes', ''], ['Y', ''], []):
            with self.subTest(typed):
                (self.root / SOCKET.lstrip('/')).unlink(missing_ok=True)
                from unittest.mock import patch
                with patch.object(socket, 'socket') as request:
                    output, _ = self.window(typed)
                    request.assert_not_called()
                self.assertEqual(output, QUESTION + 'Cancelled. Nothing was changed.\nPress Enter to close this window.\n')

    def test_no_socket_means_nothing_was_wiped(self):
        output, _ = self.window(['y', ''])
        self.assertIn(ANSWERS['unavailable'] + '\n', output)

    def test_an_empty_or_strange_answer_is_never_wiped(self):
        for reply in ('', 'wiped wiped\n', 'ok\n'):
            with self.subTest(reply):
                (self.root / SOCKET.lstrip('/')).unlink(missing_ok=True)
                output, _ = self.window(['y', ''], reply)
                self.assertIn(ANSWERS['unknown'] + '\n', output)
                self.assertNotIn('Wiped', output)

    def test_cancel_does_not_create_a_missing_folder(self):
        tmp = self.root / 'mnt/secure/tmp'
        tmp.rmdir()
        output, _ = self.window(['n', ''])
        self.assertIn('Cancelled. Nothing was changed.', output)
        self.assertFalse(tmp.exists())

    def test_warning_rechecks_after_recovery(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.ui['explain'](lambda *_: '', self.root)
        self.assertIn('The scratch folder is available again.', out.getvalue())
        self.assertNotIn(EXPLAIN, out.getvalue())

    def test_wipe_panel_checks_before_asking_even_if_startup_succeeded(self):
        from unittest.mock import patch
        for field in ('f_bavail', 'f_favail'):
            with self.subTest(field=field), patch.object(os, 'statvfs') as space:
                space.return_value.f_files = 128
                space.return_value.f_bavail = space.return_value.f_favail = 1
                setattr(space.return_value, field, 0)
                output, _ = self.window(['n', ''])
                self.assertIn('The scratch folder is full.', output)
                self.assertIn('ordinary memory', output)
                self.assertIn('Cancelled. Nothing was changed.', output)
        with patch.object(os, 'statvfs', side_effect=OSError):
            output, _ = self.window(['n', ''])
            self.assertIn('Scratch space could not be checked.', output)
        (self.root / 'proc/self/mountinfo').write_text('')
        output, _ = self.window(['n', ''])
        self.assertIn('or its key, may still be in memory.', output)
        self.assertIn('Cancelled. Nothing was changed.', output)

    def test_the_warning_explains_and_waits(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            (self.root/'proc/self/mountinfo').write_text('')
            self.ui['explain'](lambda *_: '', self.root)
        self.assertEqual(out.getvalue(), EXPLAIN + 'Press Enter to close this window.\n')

    def test_the_folder_is_usable_only_when_the_mapping_is_mounted_and_writable(self):
        (self.root / 'mnt/secure/tmp').rmdir()
        folder = self.ui['temporary_folder']
        self.assertEqual(folder(self.root), '/mnt/secure/tmp')
        self.assertEqual((self.root / 'mnt/secure/tmp').stat().st_mode & 0o777, 0o700)
        for rows in ('', ROW.replace('ext4', 'tmpfs'), ROW.replace('/dev/mapper/securemem', '/dev/sdb1'),
                     ROW.replace('/mnt/secure', '/mnt/other'), 'broken\n'):
            with self.subTest(rows):
                (self.root / 'proc/self/mountinfo').write_text(rows)
                self.assertIsNone(folder(self.root))
        (self.root / 'proc/self/mountinfo').write_text(ROW)
        (self.root / 'mnt/secure/tmp').chmod(0o500)
        self.assertIsNone(folder(self.root))
        (self.root / 'mnt/secure/tmp').rmdir()
        (self.root / 'mnt/secure/tmp').symlink_to(self.root / 'run')
        self.assertIsNone(folder(self.root))
        (self.root / 'mnt/secure/tmp').unlink()
        (self.root / 'mnt/secure').chmod(0)
        self.addCleanup((self.root / 'mnt/secure').chmod, 0o700)
        self.assertIsNone(folder(self.root))

    def session(self):
        (self.root / 'etc/refugium/weston.ini').write_text('[core]\nshell=desktop-shell.so\n')
        run = []
        command = ['/usr/bin/weston', '--socket=wayland-0', '--config=/etc/refugium/weston.ini']
        with mock.patch.object(os, 'execv', lambda path, argv: run.append((path, argv))), \
                mock.patch.dict(os.environ, XDG_RUNTIME_DIR=str(self.root / 'run')), \
                contextlib.redirect_stderr(io.StringIO()):
            self.ui['session'](command, self.root)
        return command, run

    def test_a_usable_folder_leaves_the_session_as_it_is(self):
        command, run = self.session()
        self.assertEqual(run, [('/usr/bin/weston', command)])
        self.assertFalse((self.root / 'run/weston.ini').exists())

    def test_an_unusable_folder_adds_the_warning_to_the_panel_and_starts_nothing_else(self):
        (self.root / 'proc/self/mountinfo').write_text('')
        command, run = self.session()
        written = self.root / 'run/weston.ini'
        self.assertEqual(run, [('/usr/bin/weston', [*command[:2], f'--config={written}'])])
        self.assertEqual(written.read_text(), '[core]\nshell=desktop-shell.so\n' + WARNING_LAUNCHERS)

    def test_the_session_starts_even_when_the_warning_cannot_be_written(self):
        (self.root / 'proc/self/mountinfo').write_text('')
        (self.root / 'run').rmdir()
        command, run = self.session()
        self.assertEqual(run, [('/usr/bin/weston', command)])

    def test_the_session_says_which_keyboard_is_read_before_it_starts(self):
        shown = []
        out = io.StringIO()
        # The stand-in for stdin keeps the program's hands off the terminal the tests are run from.
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()), \
                mock.patch.object(sys, 'stdin', io.StringIO()), \
                mock.patch('builtins.input', side_effect=['yz', '']), \
                mock.patch.dict(os.environ, XDG_RUNTIME_DIR=str(self.root / 'run')), \
                mock.patch.object(os, 'execv', lambda *_: shown.append(out.getvalue())):
            self.ui['main'](['session', '/usr/bin/weston'])
        self.assertEqual(len(shown), 1)
        self.assertIn('This system reads every keyboard as a US keyboard.', shown[0])
        # The console the notice runs on reads right Alt as AltGr; the session's keymap reads it as Alt.
        self.assertIn('Do not use the right Alt key (AltGr)', shown[0])
        self.assertIn('Do not use the right Alt key (AltGr)', (REPO / 'README.md').read_text())

    def test_no_failure_of_the_notice_costs_the_session(self):
        class Gone(io.StringIO):
            def write(self, text):
                raise OSError(5, 'Input/output error')

        for name, out, answer in (('lost input', io.StringIO(), OSError(5, 'Input/output error')),
                                  ('closed input', io.StringIO(), ValueError('I/O operation on closed file.')),
                                  ('no input', io.StringIO(), RuntimeError('input(): lost sys.stdin')),
                                  ('no screen', Gone(), '')):
            with self.subTest(name):
                started = []
                read = mock.Mock(side_effect=[answer, AssertionError('asked again')])
                with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()), \
                        mock.patch.object(sys, 'stdin', io.StringIO()), \
                        mock.patch('builtins.input', read), \
                        mock.patch.dict(os.environ, XDG_RUNTIME_DIR=str(self.root / 'run')), \
                        mock.patch.object(os, 'execv', lambda *_: started.append(True)):
                    self.ui['main'](['session', '/usr/bin/weston'])
                self.assertEqual(started, [True])
                self.assertLessEqual(read.call_count, 1)

    def test_a_screen_held_still_is_let_go(self):
        master, terminal = pty.openpty()
        self.addCleanup(os.close, master)
        self.addCleanup(os.close, terminal)
        os.write(master, b'\x13')  # the terminal's own stop, which is the state Scroll Lock leaves
        os.set_blocking(terminal, False)
        end = time.monotonic() + 10
        while select.select([], [terminal], [], 0)[1] and time.monotonic() < end:  # the key is taken in the background
            time.sleep(0.01)
        with self.assertRaises(BlockingIOError):
            os.write(terminal, b'x')
        self.ui['restart_output'](terminal)
        self.assertEqual(os.write(terminal, b'x'), 1)

    def emulator(self, installed=True):
        (self.root / 'usr/lib/refugium').mkdir(parents=True, exist_ok=True)
        if installed:
            (self.root / 'usr/lib/refugium/scratch-ui').write_bytes(UI.read_bytes())
        self.assertEqual(EMULATOR.read_bytes().splitlines()[0], b'#!/usr/bin/python3 -I')
        module = runpy.run_path(str(EMULATOR), run_name='emulator')
        return module['temporary_files']('/run/user/1000', self.root)

    def test_folder_owner_and_wipe_timeout(self):
        from unittest.mock import patch
        self.assertEqual(self.ui['temporary_folder'](self.root), '/mnt/secure/tmp')
        with patch.object(os, 'getuid', return_value=os.getuid() + 1):
            self.assertIsNone(self.ui['temporary_folder'](self.root))
        with patch.object(socket, 'socket') as factory:
            conn = factory.return_value.__enter__.return_value
            conn.recv.side_effect = TimeoutError()
            self.assertEqual(self.ui['ask_to_wipe'](self.root), 'unknown')
            conn.settimeout.assert_called_once_with(300)

    def test_the_terminal_waits_for_a_wipe_to_reopen_the_folder(self):
        from unittest.mock import patch
        mounts = self.root / 'proc/self/mountinfo'
        mounts.write_text('')
        with patch('time.sleep', side_effect=lambda _: mounts.write_text(ROW)):
            self.assertEqual(self.emulator(), '/mnt/secure/tmp')

    def test_the_terminal_puts_temporary_files_in_the_scratch_folder(self):
        self.assertEqual(self.emulator(), '/mnt/secure/tmp')

    def test_the_terminal_keeps_the_runtime_folder_when_the_scratch_folder_is_unusable(self):
        (self.root / 'proc/self/mountinfo').write_text('')
        self.assertEqual(self.emulator(), '/run/user/1000')

    def test_the_terminal_keeps_the_runtime_folder_without_the_scratch_program(self):
        self.assertEqual(self.emulator(installed=False), '/run/user/1000')


# Stands where dbus-run-session stands: it leads the terminal's session and waits for the program.
LEADER = ('import signal, subprocess, sys\n'
          'signal.signal(signal.SIGINT, signal.SIG_DFL)\n'
          'sys.exit(subprocess.call(sys.argv[1:]))\n')
ASKED = b'Press Enter on an empty line to start.'
CLEAR = b'\x1b[H\x1b[2J\x1b[3J'


class Console(unittest.TestCase):
    """The keyboard notice on a terminal of its own, as the unit's TTYPath gives the session one."""

    def start(self, ahead=b''):
        master, terminal = pty.openpty()
        self.addCleanup(os.close, master)
        if ahead:
            os.write(master, ahead)
        process = subprocess.Popen(
            [sys.executable, '-I', '-B', '-c', LEADER, sys.executable, '-I', '-B', str(UI), 'session',
             '/bin/sh', '-c', 'echo SESSION; stty -a; echo END'],
            stdin=terminal, stdout=terminal, stderr=terminal, start_new_session=True,
            preexec_fn=lambda: fcntl.ioctl(0, termios.TIOCSCTTY, 0))
        os.close(terminal)
        self.addCleanup(process.wait)
        self.addCleanup(process.kill)
        self.master, self.screen = master, b''
        return process

    def shown(self, text):
        """Read the screen until text stands on it."""
        end = time.monotonic() + 10
        while text not in self.screen:
            part = b''
            if select.select([self.master], [], [], max(0, end - time.monotonic()))[0]:
                try:
                    part = os.read(self.master, 4096)
                except OSError:
                    pass
            if not part:
                self.fail(f'{text!r} was never shown; the screen got {self.screen!r}')
            self.screen += part

    def test_no_key_at_the_notice_stops_the_session_or_the_screen(self):
        # Ctrl+C, Ctrl+\, Ctrl+Z, Ctrl+S, Ctrl+D, Ctrl+Space, escape sequences, bytes that are no text,
        # and the line editing keys.
        for keys in (b'\x03', b'\x1c', b'\x1a', b'\x13', b'\x04', b'\x00', b'\x1b[A\x1bc\x1b]P0ff0000',
                     b'\xff\xfe', b'ab\x15\x7f\x17'):
            with self.subTest(keys):
                process = self.start()
                self.shown(ASKED)
                os.write(self.master, keys + b'\r')
                os.write(self.master, b'\r')
                self.shown(b'END')
                self.assertEqual(process.wait(10), 0)

    def test_no_typed_key_stays_on_the_screen_or_goes_on_to_the_session(self):
        process = self.start(ahead=b'ahead\r\r')
        self.shown(ASKED)
        with self.assertRaises(subprocess.TimeoutExpired):  # keys pressed before the notice do not answer it
            process.wait(0.5)
        os.write(self.master, b'yebra\r')
        with self.assertRaises(subprocess.TimeoutExpired):  # a line with keys on it does not start the session
            process.wait(0.5)
        os.write(self.master, b'\r')
        self.shown(b'END')
        tried, after = self.screen.split(ASKED, 1)[1].split(CLEAR)
        self.assertIn(b'yebra', tried)
        self.assertNotIn(b'yebra', after)
        self.assertNotIn(b'ahead', self.screen.split(b'\x1b[H\x1b[2J', 1)[1])
        for setting in (b'-echo', b'-isig', b'-ixon'):
            self.assertIn(setting, after.split())


def png(path):
    """Size and text chunks of a PNG."""
    data = path.read_bytes()
    assert data[:8] == b'\x89PNG\r\n\x1a\n'
    size, texts, at = None, {}, 8
    while at < len(data):
        length, kind = struct.unpack_from('>I4s', data, at)
        body = data[at + 8:at + 8 + length]
        if kind == b'IHDR':
            size = struct.unpack_from('>II', body)
        if kind == b'tEXt':
            key, value = body.split(b'\0', 1)
            texts[key.decode()] = value.decode('latin-1')
        at += 12 + length
    return size, texts


def launchers(name, tiles, tooltip, what):
    """Weston 13 gives each launcher a 32 pixel square, so one text image is several launchers."""
    return ''.join(f'\n[launcher]\nicon=/usr/share/refugium/scratch/{name}-{tile}.png\n'
                   f'displayname={tooltip}\n'
                   'path=/usr/bin/alacritty --config-file /etc/refugium/alacritty.toml '
                   f'-e /usr/lib/refugium/scratch-ui {what}\n' for tile in range(tiles))


WARNING_LAUNCHERS = launchers('warning', 10, 'No encrypted scratch folder', 'explain')


class Controls(unittest.TestCase):
    """What the image carries for the three controls."""

    def test_the_panel_text_images_say_the_proposed_words(self):
        for name, words, tiles in (('wipe', 'Wipe scratch folder', 3), ('warning', BANNER, 10)):
            found = sorted(p.name for p in (REPO / 'image/session').glob(f'scratch-{name}-*.png'))
            self.assertEqual(found, sorted(f'scratch-{name}-{tile}.png' for tile in range(tiles)))
            for tile in found:
                size, texts = png(REPO / 'image/session' / tile)
                self.assertEqual(size, (32, 32), tile)
                self.assertEqual(texts['Description'], words, tile)

    def test_the_panel_has_the_wipe_control_and_no_standing_warning(self):
        config = (REPO / 'image/session/weston.ini').read_text()
        self.assertIn(launchers('wipe', 3, 'Wipe scratch folder', 'wipe'), config)
        self.assertEqual(config.count('scratch-ui'), 3)
        # Each standing launcher must have both a staged program and icon.
        self.assertEqual(config.count('[launcher]'), 5)
        self.assertNotIn('warning', config)

    def test_a_closed_wallet_can_be_opened_again_and_no_key_ends_the_session(self):
        config = (REPO / 'image/session/weston.ini').read_text()
        icon = 'usr/share/refugium/icons/wallet-panel.png'
        self.assertIn(f'\n[launcher]\nicon=/{icon}\ndisplayname=Refugium Wallet\npath=/usr/bin/mr-gui\n', config)
        self.assertIn('\nallow-zap=false\n', config)
        with tempfile.TemporaryDirectory() as tmp:
            subprocess.run([REPO / 'scripts/install-session-memory', 'sitting-stick', tmp], check=True)
            self.assertEqual(png(Path(tmp) / icon)[0], (32, 32))

    def test_no_key_takes_a_picture_or_a_film_of_the_screen(self):
        config = configparser.ConfigParser(interpolation=None, strict=False)
        config.read_string((REPO / 'image/session/weston.ini').read_text())
        # Weston's picture and film shortcuts need a Super key; this keymap gives none.
        self.assertEqual(config.get('keyboard', 'keymap_options', fallback=None), 'lv3:win_switch')

    def test_the_session_starts_through_the_scratch_program_after_preflight(self):
        unit = (REPO / 'image/session/refugium-session.service').read_text().splitlines()
        self.assertIn('ExecStartPre=/usr/lib/refugium/preflight.py', unit)
        self.assertIn('ExecStart=/usr/bin/dbus-run-session -- /usr/lib/refugium/scratch-ui session '
                      '/usr/bin/weston --socket=wayland-0 --backend=drm --renderer=gl '
                      '--config=/etc/refugium/weston.ini', unit)

    def unit(self, name):
        unit = configparser.ConfigParser(interpolation=None, strict=False)
        unit.read_string((REPO / 'image/session' / name).read_text())
        return unit

    def test_only_the_session_user_can_start_a_wipe(self):
        listen = self.unit(SOCKET_UNIT)['Socket']
        self.assertEqual(dict(listen), {'listenstream': SOCKET, 'socketuser': '1000', 'socketgroup': '1000',
                                        'socketmode': '0600', 'accept': 'yes', 'maxconnections': '1',
                                        'removeonstop': 'yes'})

    def test_the_wipe_service_runs_one_fixed_command_in_the_host_mount_namespace(self):
        unit = self.unit(SERVICE_UNIT)
        self.assertEqual(dict(unit['Service']), {
            'type': 'oneshot', 'environment': 'PATH=/usr/sbin:/usr/bin:/sbin:/bin', 'timeoutstartsec': '240',
            'execstart': '/usr/lib/refugium/secure-scratch wipe', 'standardinput': 'socket',
            'standardoutput': 'socket', 'standarderror': 'journal'})
        self.assertEqual(unit['Unit']['After'], 'refugium-secure-scratch.service')
        self.assertEqual(unit['Unit']['CollectMode'], 'inactive-or-failed')

    def test_the_installer_stages_the_controls(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            subprocess.run([REPO / 'scripts/install-session-memory', 'sitting-stick', root], check=True)
            program = root / 'usr/lib/refugium/scratch-ui'
            self.assertEqual(program.read_bytes(), UI.read_bytes())
            self.assertEqual(program.stat().st_mode & 0o777, 0o755)
            for name in (SOCKET_UNIT, SERVICE_UNIT):
                self.assertEqual((root / 'etc/systemd/system' / name).read_bytes(),
                                 (REPO / 'image/session' / name).read_bytes())
            wants = root / 'etc/systemd/system/sockets.target.wants' / SOCKET_UNIT
            self.assertEqual(os.readlink(wants), '../' + SOCKET_UNIT)
            for name in ('wipe-0', 'wipe-2', 'warning-0', 'warning-9'):
                self.assertEqual((root / f'usr/share/refugium/scratch/{name}.png').read_bytes(),
                                 (REPO / f'image/session/scratch-{name}.png').read_bytes())


if __name__ == '__main__':
    unittest.main()
