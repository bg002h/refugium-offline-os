"""Diagnostic sitting images only. Discover the live launch chain without exposing its arguments."""
from pathlib import Path
import os
import stat
import subprocess
import time
import tomllib

LIMIT = 512 << 20


def parents(pid):
    while pid > 1:
        proc = Path('/proc') / str(pid)
        yield proc
        pid = int(next(row.split()[1] for row in (proc/'status').read_text().splitlines()
                       if row.startswith('PPid:')))


def check_process(proc):
    row = next(line for line in (proc/'limits').read_text().splitlines()
               if line.startswith('Max locked memory'))
    fields = dict(line.split(':', 1) for line in (proc/'status').read_text().splitlines())
    assert list(map(int, row.split()[-3:-1])) == [LIMIT, LIMIT], row
    assert list(map(int, fields['Uid'].split())) == [1000] * 4
    for field in ('CapEff', 'CapPrm', 'CapAmb'):
        assert not int(fields[field], 16) & (1 << 14), field


def launched():
    for proc in Path('/proc').glob('[0-9]*'):
        try:
            if (proc/'exe').resolve(strict=True) != Path('/usr/bin/mr-sitting'):
                continue
            chain = list(parents(int(proc.name)))
            names = [(parent/'comm').read_text().strip() for parent in chain]
            if 'alacritty' not in names:
                continue
            i = names.index('alacritty')
            if names[i+1:i+2] != ['mr-gui']:
                continue
            for parent in chain[:i+2]:
                check_process(parent)
            return True
        except (FileNotFoundError, ProcessLookupError, StopIteration):
            continue
    return False


def main():
    def report(*parts):
        print('W3-BOOT', *parts, flush=True)

    for field in ('LimitMEMLOCK', 'LimitMEMLOCKSoft'):
        result = subprocess.check_output(['systemctl', 'show', 'refugium-session.service',
                                          '-p', field], text=True).strip()
        assert result == f'{field}={LIMIT}', result
        report('session', result)
    report('cmdline', Path('/proc/cmdline').read_text().strip())
    kernel_line = Path('/run/refugium-mem-auto-init').read_text().strip()
    assert 'heap free:on' in kernel_line.split('mem auto-init:')[-1]
    report('kernel', kernel_line)
    assert 'noresume' in Path('/proc/cmdline').read_text().split()
    swaps = Path('/proc/swaps')
    if swaps.exists():
        lines = swaps.read_text().splitlines()
        assert len(lines) == 1 and lines[0].split() == ['Filename', 'Type', 'Size', 'Used', 'Priority']
    report('swaps', 'empty' if swaps.exists() else 'absent')
    states = Path('/sys/power/state').read_text().split()
    assert 'disk' not in states
    resume = Path('/sys/power/resume')
    assert not resume.exists(), 'resume interface present'
    report('power', 'states=' + ','.join(states), 'resume=absent')
    marker = os.lstat('/etc/mr-sitting/strict-memory')
    assert stat.S_ISREG(marker.st_mode) and marker.st_size == marker.st_uid == 0
    report('strict-memory', stat.filemode(marker.st_mode), 'uid=0', 'size=0')
    config = tomllib.loads(Path('/etc/refugium/alacritty.toml').read_text())
    assert config['scrolling']['history'] == 0
    report('alacritty configured history=0')
    # A test-only command prefix in the GUI-launched terminal shell records both ulimits.
    for _ in range(240):
        if launched():
            limits = Path('/run/user/1000/w3-terminal-ulimits').read_text().split()
            assert limits == ['524288', '524288'], limits
            report('terminal ulimit_kib soft=524288 hard=524288')
            report('mr-gui -> alacritty -> mr-sitting uid=1000 CAP_IPC_LOCK=absent')
            return
        time.sleep(.5)
    raise RuntimeError('GUI-launched sitting was never observed')


if __name__ == '__main__':
    main()
