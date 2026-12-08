"""Run inside the public CI session on Xvfb, with the production lock limit and terminal."""
import json
from pathlib import Path
import subprocess
import tempfile

repo = Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory() as tmp:
    work = Path(tmp)
    child = '''{ ulimit -Sl; ulimit -Hl; } > limits
cat /proc/self/status > status
'''
    terminal = [repo/'image/stick/x-terminal-emulator', '-e', '/bin/sh', '-c', child, 'w3']

    def measure(argv):
        (work/'limits').unlink(missing_ok=True)
        (work/'status').unlink(missing_ok=True)
        subprocess.run(argv, cwd=work, check=True, timeout=30)
        status = dict(line.split(':', 1) for line in (work/'status').read_text().splitlines())
        assert all(not int(status[key], 16) & (1 << 14) for key in ('CapEff','CapPrm','CapAmb'))
        return (work/'limits').read_text().split()

    required = ['524288', '524288']
    assert measure(terminal) == required
    print('W3-BOOT public terminal ulimit_kib soft=524288 hard=524288 CAP_IPC_LOCK=absent', flush=True)
    control = measure(['prlimit', '--memlock=67108864:67108864', '--', *terminal])
    assert control == ['65536', '65536'] and control != required
    print('W3-BOOT rejected old terminal limit soft=65536 hard=65536', flush=True)
    source = Path('/etc/refugium/alacritty.toml')
    for history in (0, 10):
        run = work/str(history)
        run.mkdir()
        config = run/'config.toml'
        config.write_text(source.read_text().replace('history = 0', f'history = {history}'))
        subprocess.run(['alacritty', '--ref-test', '--config-file', str(config),
                        '-o', 'window.dimensions.lines=8', '-o', 'window.dimensions.columns=40', '-e', '/bin/sh', '-c',
                        'seq 80; sleep 1'], cwd=run, timeout=20, check=True)
        grid = json.loads((run/'grid.json').read_text())['raw']
        assert grid['len'] - grid['visible_lines'] == history
        print(f'W3-BOOT terminal retained lines={history}', flush=True)
