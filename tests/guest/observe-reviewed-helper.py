"""Exercise the public signet approval on a private terminal. Never log the screen."""
import argparse
import errno
import hashlib
import json
import os
from pathlib import Path
import re
import resource
import select
import subprocess
import tempfile
import termios
import time


def sha(data):
    return hashlib.sha256(data).hexdigest()


def answers():
    # Only on signet. Skip making physical backups, never the wallet check.
    yield 'Type skip to skip them', 'skip'
    yield 'stop to end the sitting here', ''
    for index in range(1, 4):
        yield 'or type 2, 3 or 4', '3'
        bits = format(int(sha(f'coin{index}'.encode()), 16), '0256b')
        yield '252 coin flips', ''.join('HT'[int(bit)] for bit in bits[:252]) + '\r'
        yield 'Use a BIP39 passphrase', ''
        yield 'no passphrase: seed', ''
    yield 'Press Enter to check the wallet', ''
    yield 'Wallet check passed', ''
    for letter in 'BCD':
        yield f"seed {letter}'s words, shown once", ''
    yield 'Press Enter to deliver the wallet', ''
    yield 'Public wallet result and verification receipts delivered', ''
    yield 'Send this wallet test coins only', ''


def drive(command, env):
    master, slave = os.openpty()
    try:
        termios.tcsetwinsize(slave, (60, 180))
        child = subprocess.Popen(command, stdin=slave, stdout=slave, stderr=slave,
                                 start_new_session=True, env=env)
    except BaseException:
        os.close(master)
        raise
    finally:
        os.close(slave)
    pending = iter(answers())
    step = next(pending)
    deadline = time.monotonic() + 60
    screen = b''
    try:
        while time.monotonic() < deadline:
            if select.select([master], [], [], 0.08)[0]:
                try:
                    data = os.read(master, 65536)
                except OSError as error:
                    if error.errno != errno.EIO:
                        raise
                    break
                if not data:
                    break
                screen = (screen + data)[-131072:]
                continue
            if not screen or step is None:
                continue
            plain = re.sub(rb'\x1b\[[0-9;?]*[A-Za-z~]', b' ', screen).decode(errors='replace')
            text = ' '.join(plain.split())
            if step[0] in text:
                os.write(master, (step[1] + '\r').encode())
                step = next(pending, None)
            elif 'On signet this is a test run' in text and 'press Enter to go on' in text:
                os.write(master, b'\r')
            else:
                continue
            screen = b''
        else:
            raise RuntimeError(f'approval terminal timed out waiting for {step[0] if step else "exit"}')
        status = child.wait(timeout=5)
        if status or step:
            raise RuntimeError(f'sitting exit {status}, expected {step[0] if step else "success"}')
        return status
    finally:
        os.close(master)
        if child.poll() is None:
            child.kill()
            child.wait()


def exercise(bundle, runtime):
    helper = bundle / 'review-mr-sitting'
    codec = bundle / 'review-codec'
    env = dict(PATH='/usr/bin:/bin', XDG_RUNTIME_DIR=str(runtime), LANG='C')
    session = dict(env, HOME=str(runtime), XDG_STATE_HOME=str(runtime),
                   TERM='xterm-256color', LANG='C.UTF-8')
    record = {'uid': os.getuid(), 'limit': resource.getrlimit(resource.RLIMIT_MEMLOCK)}

    def finalize(approval, handback=None):
        payload = dict(approval=approval, handback=handback, owner_heir=True)
        return subprocess.run([bundle / 'mr-finalize-sitting'], env={}, timeout=10,
                              capture_output=True, input=json.dumps(payload).encode())

    raw = (bundle / 'first.json').read_bytes()
    a = json.loads(raw)
    second = (bundle / 'second.json').read_bytes()
    # Bind the examples to the wallet's reviewed output before entering any draws.
    if (sha(raw) != 'd7e2c722e9d277ab4247db9f2c33021d828fab7de6d7058ffbda0847d6123ca2' or
            sha(second) != '5428cf7afd488c73614049b4f814ed6a334bd2cf36fdc02dede84a64f13ab44f'):
        raise ValueError('unexpected wallet approval bytes')
    other = json.loads(second)
    for approval in (a, other):
        if (approval['network'] != 'signet' or
                not approval['plan'].startswith('refugium-plan 1\nnetwork signet\n') or
                approval['policy'] != 'template wsh(or_i(multi(2,@0,@1),and_v(v:pkh(@2),older(26280))))\nslots none\nname Vault\n'):
            raise ValueError('wrong signet example')
        ready = finalize(approval)
        if ready.returncode or json.loads(ready.stdout) != 'ready':
            raise ValueError('wallet rejected the approval')
    digest = sha(raw)
    plan_id = re.search(r'^plan-id ([0-9a-f]{8})$', a['plan'], re.M)[1]
    path = runtime / f'refugium-approval-{digest}.json'
    handback = runtime / f'refugium-handback-{plan_id}.txt'

    def sit(plan):
        return [helper, 'sit', '--plan', plan, '--hand-back', handback]

    def refused(plan, reason):
        result = subprocess.run(sit(plan), env=session, input=b'', capture_output=True, timeout=10)
        return result.returncode == 8 and reason in result.stderr and not handback.exists()

    record['text_refused'] = refused(bundle / 'public-plan.txt', b'is a text plan')
    changed = raw.replace(f'"height":{a["height"]}'.encode(), f'"height":{a["height"] + 1}'.encode())
    if json.loads(changed) != dict(a, height=a['height'] + 1):
        raise ValueError('expected one changed height')
    path.write_bytes(changed)
    record['changed_approval_rejected'] = refused(path, b'does not match its approved filename')
    path.write_bytes(raw)
    record['sit_exit'] = drive(sit(path), session)
    record['handback'] = handback.is_file()
    public = handback.read_bytes()
    plan = runtime / 'plan'
    plan.write_text(a['plan'])
    changed_plan = runtime / 'different-plan'
    changed_plan.write_text(a['plan'].replace('person creator\n', 'person guest\n'))

    def inspect(kind, identity, source, data):
        return subprocess.run([codec, kind, identity, source], input=data,
                              capture_output=True, timeout=5)

    valid = inspect('handback', plan_id, plan, public)
    wrong = inspect('handback', plan_id, changed_plan, public)
    record['matched'] = valid.returncode == 0 and valid.stdout == f'handback {plan_id}\n'.encode()
    record['changed_plan_rejected'] = (changed_plan.read_bytes() != plan.read_bytes() and
                                       wrong.returncode == 2 and not wrong.stdout)
    record['public_handback_sha256'] = sha(public)
    other_result = finalize(other, public.decode())
    record['foreign_handback_rejected'] = (
        other['plan'] != a['plan'] and other_result.returncode == 2 and
        other_result.stderr.strip() == b'The public keys belong to a different sitting.')
    packet = (runtime / f'refugium-result-{digest}.json').read_bytes()
    check = inspect('result', digest, path, packet)
    result = json.loads(packet)
    finished = finalize(a, public.decode())
    finished.check_returncode()
    wallet = json.loads(finished.stdout)
    record['finalized'] = (
        check.returncode == 0 and check.stdout == f'result {digest}\n'.encode() and
        wallet['core'] == result['core'] and result['core']['approval'] == digest and
        result['core']['handback'].encode() == public and result['receipt']['wallet_check'] == 'passed' and
        result['receipt']['test_network_skip'] is True)
    # All three full public records, including ordered seats, paths and extended keys.
    keys = b''.join(line for line in public.splitlines(True) if line.startswith(b'record '))
    vault, = wallet['refuges']
    immediate, delayed = vault['paths']
    record['seats_match'] = (
        sha(keys) == 'e2a700469bfb6e9ca75659685b1efceae641f5b8b094c7f4cf583fdd9ae9501d'
        and vault['name'] == 'Vault' and immediate == {'seats': [0, 1], 'opens': []}
        and delayed['seats'] == [2] and len(delayed['opens']) == 1
        and delayed['opens'][0]['after_each_deposit'].startswith('26,280 blocks '))
    invalid = runtime / 'public-invalid'
    invalid.write_bytes(b'public-invalid-fixture\n')
    def insufficient():
        resource.setrlimit(resource.RLIMIT_MEMLOCK, (128 << 10, 128 << 10))
    with invalid.open('rb', buffering=0) as file:
        low = subprocess.run([helper, 'root', '--network', 'signet', '--letters', 'none', '--from', 'coins'],
                             stdin=file, env=env, capture_output=True, preexec_fn=insufficient, timeout=10)
        record.update(low_exit=low.returncode, low_bytes_read=file.tell(),
                      low_lock_warning=b'lock its memory' in low.stderr)
    return record


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('bundle', type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(dir=os.environ['XDG_RUNTIME_DIR']) as runtime:
        record = exercise(args.bundle, Path(runtime))
    print('W3-REVIEW', json.dumps(record, sort_keys=True), flush=True)
