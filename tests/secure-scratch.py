"""Component rows for the encrypted RAM scratch folder. No privileged command runs here:
every system command is a fake on PATH and the helper is pointed at a staged root."""
import configparser
from unittest import mock
import contextlib
import io
import json
import os
from pathlib import Path
import runpy
import subprocess
import tempfile
import unittest

REPO = Path(__file__).resolve().parents[1]
HELPER = REPO / 'image/stick/secure-scratch'
UNIT = 'refugium-secure-scratch.service'

OPEN = [
    'cryptsetup open --type plain --cipher aes-xts-plain64 --key-size 512 --key-file /dev/urandom /dev/ram0 securemem',
    'mkfs.ext4 -O ^has_journal /dev/mapper/securemem',
    'mount -o nosuid,nodev /dev/mapper/securemem /mnt/secure',
    'chmod 700 /mnt/secure',
    'install -d -m 700 -o 1000 -g 1000 /mnt/secure/tmp',
    # The hand-over to the session user. Root does nothing inside the folder after it.
    'chown 1000:1000 /mnt/secure',
]
UNMOUNT = 'umount /mnt/secure'
CLOSE_MAPPING = 'cryptsetup close securemem'
FLUSH = 'blockdev --flushbufs /dev/ram0'

# Each fake records its argument list and keeps the staged mapping and mount table
# in step, so that the helper sees the effect of what it ran.
FAKE = r'''#!/bin/sh
name=${0##*/}
printf '%s %s\n' "$name" "$*" >> "$FAKE_ROOT/calls"
env >> "$FAKE_ROOT/environment"
case "$name $*" in
    $FAKE_FAIL) echo "fake $name failure" >&2; exit 1 ;;
esac
case "$name $*" in
    $FAKE_FAIL_ALSO) echo "fake $name failure" >&2; exit 1 ;;
esac
case "$name $1" in
    "cryptsetup open") : > "$FAKE_ROOT/sys/class/block/ram0/holders/dm-0"
        # A cryptsetup waiting on udev has already made the mapping, but udev has not named it.
        test "$FAKE_HANG" != open || exec /bin/sleep 30
        : > "$FAKE_ROOT/dev/mapper/securemem" ;;
    "cryptsetup close") /bin/rm -f "$FAKE_ROOT/dev/mapper/securemem" "$FAKE_ROOT/sys/class/block/ram0/holders/dm-0" ;;
    "mount -o") printf '9 1 253:0 / /mnt/secure rw,nosuid,nodev - ext4 /dev/mapper/securemem rw\n' >> "$FAKE_ROOT/proc/self/mountinfo"
        test "$FAKE_HANG" != mount || exec /bin/sleep 30 ;;
    "umount /mnt/secure") printf '' > "$FAKE_ROOT/proc/self/mountinfo"
        # Somebody else (systemd at shutdown) unmounted it first.
        test "$FAKE_HANG" != umount || exit 32 ;;
esac
'''


class Staged(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        for directory in ('bin', 'dev/mapper', 'proc/self', 'sys/class/block/ram0/holders'):
            (self.root / directory).mkdir(parents=True)
        (self.root / 'sys/class/block/ram0/size').write_text('1048576\n')
        (self.root / 'proc/self/mountinfo').write_text('')
        for name in ('cryptsetup', 'mkfs.ext4', 'mount', 'umount', 'chown', 'chmod', 'install', 'blockdev'):
            fake = self.root / 'bin' / name
            fake.write_text(FAKE)
            fake.chmod(0o755)
        saved = dict(os.environ)
        self.addCleanup(lambda: (os.environ.clear(), os.environ.update(saved)))
        os.environ['PATH'] = str(self.root / 'bin')
        os.environ['FAKE_ROOT'] = str(self.root)
        os.environ['FAKE_FAIL'] = 'nothing'
        os.environ['FAKE_FAIL_ALSO'] = 'nothing'
        os.environ['FAKE_HANG'] = 'nothing'

    def run_helper(self, *argv):
        helper = runpy.run_path(str(HELPER))
        output = io.StringIO()
        with contextlib.redirect_stderr(output), contextlib.redirect_stdout(output):
            status = helper['main'](list(argv), self.root)
        return status, output.getvalue()

    def calls(self):
        log = self.root / 'calls'
        return log.read_text().splitlines() if log.exists() else []

    def forget_calls(self):
        (self.root / 'calls').unlink()


class Open(Staged):
    def test_commands_do_not_read_the_session_input(self):
        with mock.patch.object(subprocess, 'run', wraps=subprocess.run) as commands:
            self.assertEqual(self.run_helper('open'), (0, ''))
        self.assertTrue(commands.call_args_list)
        for call in commands.call_args_list:
            self.assertEqual(call.kwargs.get('stdin'), subprocess.DEVNULL)

    def test_open_runs_the_exact_option_list(self):
        status, output = self.run_helper('open')
        self.assertEqual((status, output), (0, ''))
        self.assertEqual(self.calls(), OPEN)

    def test_key_is_only_a_path_in_arguments_and_never_logged(self):
        status, output = self.run_helper('open')
        self.assertEqual(status, 0)
        words = ' '.join(self.calls()).split()
        self.assertEqual(words.count('--key-file'), 1)
        self.assertEqual(words[words.index('--key-file') + 1], '/dev/urandom')
        self.assertNotIn('urandom', output)
        self.assertNotIn('urandom', (self.root / 'environment').read_text())
        source = HELPER.read_text()
        self.assertEqual(source.count('urandom'), 1)
        for reader in ('getrandom', 'secrets', 'random.'):
            self.assertNotIn(reader, source)

    def assert_fails_closed(self, pattern, expected, step):
        os.environ['FAKE_FAIL'] = pattern
        status, output = self.run_helper('open')
        self.assertEqual(status, 1)
        self.assertEqual(self.calls(), expected)
        self.assertEqual(output, f'secure-scratch: {step} failed; /mnt/secure is not usable.\n')
        self.assertFalse((self.root / 'dev/mapper/securemem').exists())
        self.assertNotIn('/mnt/secure', (self.root / 'proc/self/mountinfo').read_text())

    def test_fail_closed_when_cryptsetup_fails(self):
        self.assert_fails_closed('cryptsetup open*', OPEN[:1], 'cryptsetup open')

    def test_fail_closed_when_mkfs_fails(self):
        self.assert_fails_closed('mkfs.ext4*', [*OPEN[:2], CLOSE_MAPPING, FLUSH], 'mkfs.ext4')

    def test_fail_closed_when_mount_fails(self):
        self.assert_fails_closed('mount*', [*OPEN[:3], CLOSE_MAPPING, FLUSH], 'mount')

    def test_fail_closed_when_chown_fails(self):
        self.assert_fails_closed('chown 1000*', [*OPEN, UNMOUNT, CLOSE_MAPPING, FLUSH], 'chown')

    def test_fail_closed_when_chmod_fails(self):
        self.assert_fails_closed('chmod 700*', [*OPEN[:4], UNMOUNT, CLOSE_MAPPING, FLUSH], 'chmod')

    def test_fail_closed_when_the_temporary_folder_cannot_be_made(self):
        self.assert_fails_closed('install*', [*OPEN[:5], UNMOUNT, CLOSE_MAPPING, FLUSH], 'install')

    def test_no_root_step_inside_the_folder_after_the_hand_over(self):
        # A session user who owns the folder could plant a symlink where root is about to work.
        for operation in ('open', 'wipe'):
            with self.subTest(operation):
                self.assertEqual(self.run_helper(operation)[0], 0)
                calls = self.calls()
                hand_over = calls.index('chown 1000:1000 /mnt/secure')
                self.assertEqual(calls[hand_over + 1:], [])
                self.forget_calls()

    def test_fail_closed_when_a_command_is_missing(self):
        (self.root / 'bin/mkfs.ext4').unlink()
        status, output = self.run_helper('open')
        self.assertEqual(status, 1)
        self.assertEqual(self.calls(), [OPEN[0], CLOSE_MAPPING, FLUSH])
        self.assertEqual(output, 'secure-scratch: mkfs.ext4 failed; /mnt/secure is not usable.\n')

    def test_fail_closed_when_rollback_cannot_unmount(self):
        os.environ['FAKE_FAIL'] = 'chmod 700*'
        os.environ['FAKE_FAIL_ALSO'] = 'umount*'
        status, output = self.run_helper('open')
        self.assertEqual(status, 1)
        self.assertEqual(self.calls(), [*OPEN[:4], UNMOUNT, 'chown 0:0 /mnt/secure', 'chmod 000 /mnt/secure'])
        self.assertEqual(output, 'secure-scratch: chmod failed; /mnt/secure is not usable.\n')

    def test_fail_closed_when_a_command_never_returns(self):
        os.environ['FAKE_HANG'] = 'open'
        helper = runpy.run_path(str(HELPER))
        self.assertEqual(helper['TIMEOUT'], 30)
        output = io.StringIO()
        with contextlib.redirect_stderr(output):
            helper['main'].__globals__['TIMEOUT'] = 1
            status = helper['main'](['open'], self.root)
        self.assertEqual((status, output.getvalue()),
                         (1, 'secure-scratch: cryptsetup open failed; /mnt/secure is not usable.\n'))
        self.assertEqual(self.calls(), [OPEN[0], CLOSE_MAPPING, FLUSH])
        self.assertEqual(list((self.root / 'sys/class/block/ram0/holders').iterdir()), [])

    def test_a_mount_that_finished_but_never_returned_is_undone(self):
        os.environ['FAKE_HANG'] = 'mount'
        helper = runpy.run_path(str(HELPER))
        output = io.StringIO()
        with contextlib.redirect_stderr(output):
            helper['main'].__globals__['TIMEOUT'] = 1
            status = helper['main'](['open'], self.root)
        self.assertEqual((status, output.getvalue()),
                         (1, 'secure-scratch: mount failed; /mnt/secure is not usable.\n'))
        self.assertEqual(self.calls(), [*OPEN[:3], UNMOUNT, CLOSE_MAPPING, FLUSH])


class Refusals(Staged):
    def test_missing_mount_information_stops_before_open(self):
        (self.root / 'proc/self/mountinfo').unlink()
        self.refused('/dev/ram0 could not be checked; /mnt/secure is not usable.')


    def refused(self, line):
        status, output = self.run_helper('open')
        self.assertEqual(status, 1)
        self.assertEqual(self.calls(), [])
        self.assertEqual(output, f'secure-scratch: {line}\n')

    def test_refuses_when_securemem_is_already_open(self):
        (self.root / 'dev/mapper/securemem').touch()
        self.refused('securemem is already open; nothing was changed.')
        self.assertTrue((self.root / 'dev/mapper/securemem').exists())

    def test_refuses_a_ram_disk_of_the_wrong_size(self):
        for size in ('1048575\n', '1048577\n', '8192\n', 'x\n'):
            (self.root / 'sys/class/block/ram0/size').write_text(size)
            self.refused('/dev/ram0 is not 512 MiB; /mnt/secure is not usable.')

    def test_refuses_a_missing_ram_disk(self):
        (self.root / 'sys/class/block/ram0/size').unlink()
        self.refused('/dev/ram0 is not 512 MiB; /mnt/secure is not usable.')

    def test_refuses_a_ram_disk_that_is_in_use(self):
        (self.root / 'sys/class/block/ram0/holders/dm-0').touch()
        self.refused('/dev/ram0 is in use; nothing was changed.')

    def test_refuses_an_occupied_mount_point(self):
        (self.root / 'proc/self/mountinfo').write_text('9 1 0:9 / /mnt/secure rw - tmpfs tmpfs rw\n')
        self.refused('/mnt/secure is already mounted; nothing was changed.')

    def test_usage(self):
        for argv in ((), ('other',), ('open', 'extra')):
            status, output = self.run_helper(*argv)
            self.assertEqual((status, output), (2, 'usage: secure-scratch open|close|wipe\n'))
        self.assertEqual(self.calls(), [])


class Close(Staged):
    def open_then_forget(self):
        self.assertEqual(self.run_helper('open')[0], 0)
        self.forget_calls()

    def test_close_unmounts_closes_then_flushes(self):
        self.open_then_forget()
        self.assertEqual(self.run_helper('close'), (0, ''))
        self.assertEqual(self.calls(), [UNMOUNT, CLOSE_MAPPING, FLUSH])

    def test_close_keeps_order_when_unmount_fails(self):
        self.open_then_forget()
        os.environ['FAKE_FAIL'] = 'umount*'
        self.assertEqual(self.run_helper('close'),
                         (1, 'secure-scratch: umount failed; securemem is still open.\n'))
        self.assertEqual(self.calls(), [UNMOUNT])

    def test_close_reports_a_mapping_that_will_not_close(self):
        self.open_then_forget()
        os.environ['FAKE_FAIL'] = 'cryptsetup close*'
        self.assertEqual(self.run_helper('close'),
                         (1, 'secure-scratch: cryptsetup close failed; securemem is still open.\n'))
        self.assertEqual(self.calls(), [UNMOUNT, CLOSE_MAPPING])

    def test_close_reports_a_failed_flush(self):
        self.open_then_forget()
        os.environ['FAKE_FAIL'] = 'blockdev*'
        self.assertEqual(self.run_helper('close'),
                         (1, 'secure-scratch: blockdev failed; securemem is closed.\n'))

    def test_close_goes_on_when_somebody_else_unmounted_first(self):
        self.open_then_forget()
        os.environ['FAKE_HANG'] = 'umount'
        self.assertEqual(self.run_helper('close'), (0, ''))
        self.assertEqual(self.calls(), [UNMOUNT, CLOSE_MAPPING, FLUSH])

    def test_close_closes_a_mapping_that_udev_never_named(self):
        (self.root / 'sys/class/block/ram0/holders/dm-0').touch()
        self.assertEqual(self.run_helper('close'), (0, ''))
        self.assertEqual(self.calls(), [CLOSE_MAPPING, FLUSH])

    def test_close_with_nothing_open_only_flushes(self):
        self.assertEqual(self.run_helper('close'), (0, ''))
        self.assertEqual(self.calls(), [FLUSH])


class Image(unittest.TestCase):
    def test_kernel_builds_in_the_ram_disk_and_encryption(self):
        lines = (REPO / 'image/kernel/sitting.config').read_text().splitlines()
        for line in ('CONFIG_BLK_DEV_RAM=y', 'CONFIG_BLK_DEV_RAM_COUNT=1', 'CONFIG_BLK_DEV_RAM_SIZE=524288',
                     'CONFIG_BLK_DEV_DM=y', 'CONFIG_DM_CRYPT=y', 'CONFIG_CRYPTO_XTS=y', 'CONFIG_CRYPTO_AES=y',
                     'CONFIG_CRYPTO_AES_NI_INTEL=y', 'CONFIG_EXT4_FS=y', '# CONFIG_SWAP is not set',
                     '# CONFIG_MODULES is not set'):
            self.assertIn(line, lines)
        for key in ('SWAP', 'HIBERNATION', 'MODULES', 'NETDEVICES', 'INET'):
            self.assertFalse([l for l in lines if l.startswith((f'CONFIG_{key}=',))], key)

    def test_packages_are_in_the_stick_profile_only(self):
        sitting = json.loads((REPO / 'image/profiles/sitting-stick.json').read_text())
        node = json.loads((REPO / 'image/profiles/node.json').read_text())
        for package in ('cryptsetup', 'e2fsprogs'):
            self.assertIn(package, sitting['packages'])
            self.assertNotIn(package, node['packages'])

    def test_service_opens_before_the_session_and_closes_at_shutdown(self):
        unit = configparser.ConfigParser(interpolation=None, strict=False)
        unit.read(REPO / 'image/session' / UNIT)
        service = unit['Service']
        self.assertEqual(service['Type'], 'oneshot')
        self.assertEqual(service['RemainAfterExit'], 'yes')
        self.assertEqual(service['ExecStart'], '/usr/lib/refugium/secure-scratch open')
        self.assertEqual(service['ExecStop'], '/usr/lib/refugium/secure-scratch close')
        # A oneshot service has no start limit by default, and the session waits for this one.
        self.assertEqual(service.get('User', 'root'), 'root')
        self.assertEqual(service['Environment'], 'PATH=/usr/sbin:/usr/bin:/sbin:/bin')
        self.assertEqual(service['TimeoutStartSec'], '120')
        self.assertEqual(unit['Unit']['Before'], 'refugium-session.service')
        self.assertNotIn('defaultdependencies', unit['Unit'])
        session = (REPO / 'image/session/refugium-session.service').read_text().splitlines()
        self.assertIn(f'Wants={UNIT}', session)
        self.assertNotIn(f'Requires={UNIT}', session)
        self.assertTrue([l for l in session if l.startswith('After=') and UNIT in l.split()])

    def test_installer_closes_an_existing_mount_point(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            point = root / 'mnt/secure'
            point.mkdir(parents=True, mode=0o700)
            subprocess.run([REPO / 'scripts/install-session-memory', 'sitting-stick', root], check=True)
            self.assertEqual(point.lstat().st_mode, 0o040000)

    def test_installer_stages_helper_service_and_closed_mount_point(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            subprocess.run([REPO / 'scripts/install-session-memory', 'sitting-stick', root], check=True)
            point = (root / 'mnt/secure').lstat()
            self.assertEqual(point.st_mode, 0o040000)
            helper = root / 'usr/lib/refugium/secure-scratch'
            for program in (helper, helper.with_name('scratch-ui')):
                self.assertEqual(program.read_bytes().splitlines()[0], b'#!/usr/bin/python3 -I')
            self.assertEqual(helper.read_bytes(), HELPER.read_bytes())
            self.assertEqual(helper.stat().st_mode & 0o777, 0o755)
            self.assertEqual((root / 'etc/systemd/system' / UNIT).read_bytes(),
                             (REPO / 'image/session' / UNIT).read_bytes())
            wants = root / 'etc/systemd/system/multi-user.target.wants' / UNIT
            self.assertEqual(os.readlink(wants), '../' + UNIT)


class Expectations(unittest.TestCase):
    """What the image-boot cases accept. No image is booted here."""

    def test_cold_boot_record_expects_exactly_the_scratch_mapping(self):
        volatile = runpy.run_path(str(REPO / 'tests/cases/volatile.py'))
        parts = {'W3INTERNAL': {'type': 'vfat', 'dev': '252:1', 'disk': 'vda'},
                 'W3SWAP': {'type': 'swap', 'dev': '252:2', 'disk': 'vda'},
                 'W3TRANSFER': {'type': 'vfat', 'dev': '8:17', 'disk': 'sdb'}}
        root = ['/', '/dev/loop0', '7:0']
        scratch = ['/mnt/secure', '/dev/mapper/securemem', '253:0']
        record = {'partitions': parts, 'block_mounts': [root, scratch],
                  'mounts': dict(volatile['MOUNTS']), 'swap_excluded': True, 'active_swap': [],
                  'private_runtime': [1000, 0o700, True], 'previous': [], 'written': list(volatile['MARKERS'])}
        self.assertEqual(record['mounts']['/mnt/secure'], ['ext4', 'rw'])
        self.assertIn('/mnt/secure', record['written'])
        self.assertTrue(volatile['acceptable'](record))
        for mounted in ([root], [root, scratch, ['/mnt/x', '/dev/sdb1', '8:17']],
                        [root, ['/mnt/secure', '/dev/sdb1', '8:17']],
                        [root, ['/mnt/secure', '/dev/mapper/securemem', '8:17']]):
            self.assertFalse(volatile['acceptable'](dict(record, block_mounts=mounted)), mounted)
        self.assertFalse(volatile['acceptable'](dict(record, previous=['/mnt/secure'])))

    def test_boot_observation_requires_the_scratch_mount_on_the_stick(self):
        harness = runpy.run_path(str(REPO / 'tests/boot-development-image.py'))
        lines = ['W3-BOOT interfaces lo', 'W3-BOOT pid1 systemd', 'VERSION_CODENAME=noble',
                 'W3-BOOT helper_installed False', 'W3-BOOT complete 1', 'W3-BOOT mount / squashfs ro,',
                 'W3-BOOT mount /var overlay rw,', 'W3-BOOT mount /home tmpfs rw,', 'W3-BOOT mount /run tmpfs rw,',
                 'W3-BOOT mount /tmp tmpfs rw,', 'ID=mr-sitting-stick', '-mr-sitting', 'W3-BOOT proc_swaps False',
                 'preflight.py', 'status=2', 'ActiveState=failed', 'W3-BOOT session LimitMEMLOCK=536870912',
                 'W3-BOOT session LimitMEMLOCKSoft=536870912',
                 *(f'W3-BOOT application {name} 0 ' for name in ('mr-gui', 'mr', 'me', 'picotool'))]
        scratch = 'W3-BOOT mount /mnt/secure ext4 rw,nosuid,nodev,relatime'
        self.assertTrue(harness['check_boot']('sitting-stick', '\n'.join([*lines, scratch])))
        self.assertFalse(harness['check_boot']('sitting-stick', '\n'.join(lines)))
        observer = (REPO / 'tests/guest/observe-image.py').read_text()
        self.assertIn("'/mnt/secure'", observer)
        self.assertIn("'/mnt/secure'", (REPO / 'tests/guest/observe-cold-boot.py').read_text())
        for name in ('w3-storage-observe.service', 'w3-vm-observe.service'):
            unit = (REPO / 'tests/guest' / name).read_text().splitlines()
            self.assertTrue([l for l in unit if l.startswith('After=') and UNIT in l.split()], name)


if __name__ == '__main__':
    unittest.main()
