#!/usr/bin/env python3
"""Build a W1T review bundle from a local commit and its vendored dependencies."""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
import tomllib


ROOT = Path(__file__).resolve().parents[1]


# Change together with the public result fixtures after checking the new writers.
MR_REVISION = '29c7aa38e52764d3ae92e8cf272f3fd7ec1af1ff'
WALLET_REVISION = 'e9bd38f82ef1a9b4842cfef443bfc9a565eb1138'


def check_writers(mr, wallet):
    if mr != MR_REVISION or wallet != WALLET_REVISION:
        raise ValueError(f'unreviewed result writers: mr {mr}, wallet {wallet}; '
                         f'expected mr {MR_REVISION}, wallet {WALLET_REVISION}')


def build_wallet(repo, work, bundle):
    """Build the wallet's actual companion and a fixture writer from the pinned tree."""
    src = work / 'wallet'
    src.mkdir()
    archive = work / 'wallet.tar'
    subprocess.run(['git', '-C', repo.resolve(), 'archive', '--output', archive, WALLET_REVISION],
                   check=True)
    with tarfile.open(archive) as source:
        source.extractall(src, filter='data')
    archive.unlink()
    shutil.copyfile(ROOT / 'tests/signet-approval.rs',
                    src / 'crates/refugium-view/src/bin/signet-approval.rs')
    target = work / 'wallet-target'
    channel = tomllib.loads((src / 'rust-toolchain.toml').read_text())['toolchain']['channel']
    env = dict(os.environ, CARGO_TARGET_DIR=str(target), RUSTUP_TOOLCHAIN=channel,
               TMPDIR=str(work / 'tmp'), CARGO_NET_OFFLINE='true')
    subprocess.run(['cargo', 'build', '--offline', '--locked', '-p', 'refugium-view',
                    '--bin', 'mr-finalize-sitting', '--bin', 'signet-approval'],
                   cwd=src, env=env, check=True)
    subprocess.run(['objcopy', '--strip-debug', target / 'debug/mr-finalize-sitting',
                    bundle / 'mr-finalize-sitting'], check=True)
    plans = set()
    for name, clock in [('first', '1790986000'), ('second', '1790986001')]:
        folder = work / name
        folder.mkdir(mode=0o700)
        subprocess.run([target / 'debug/signet-approval', folder, clock], env=env, check=True)
        approval, = folder.glob('refugium-approval-*.json')
        value = json.loads(approval.read_bytes())
        if value['network'] != 'signet' or not value['plan'].startswith('refugium-plan 1\nnetwork signet\n'):
            raise ValueError('expected a public signet approval')
        plans.add(value['plan'])
        shutil.copyfile(approval, bundle / f'{name}.json')
    if len(plans) != 2:
        raise ValueError('expected different wallet plans')


def public_answers(source):
    # Use the upstream line test's public values and response order. Refuse a changed grammar.
    def vector(name):
        value = re.search(r'pub fn ' + name + r'\(\) -> String \{\s*unbroken\(\s*"([^"]+)"', source)
        return value[1].replace('|', '').replace(' zzz', '')

    def constant(name):
        return re.search(r'pub const ' + name + r': &str = "([^"]*)";', source)[1]

    known = {'&coins': vector('c_coins'), '&words': vector('c_words'),
             'PW_FLIPS': constant('PW_FLIPS'), 'PW_CHECK': constant('PW_CHECK')}
    # The pinned helper builds c_answers from three arrays. Keep the
    # ordering explicit and stop if a later writer changes their composition.
    def capture(pattern):
        match = re.search(pattern, source, re.S)
        if not match:
            raise ValueError('unexpected public sitting answer sequence')
        return match[1]

    capture(r'pub fn c_answers\(\) -> String \{\s*let v: Vec<String> = (c_to_wallet\(\))'
            r'\s*\.into_iter\(\)\s*\.chain\(after_wallet_no_steel\(\)\)')
    wallet = capture(r'pub fn c_to_wallet\(\) -> Vec<String> \{[^}]*?\[([^\]]+)\]')
    plates = capture(r'pub const PLATES: \[&str; 6\] = \[([^\]]+)\];')
    rest = capture(r'pub fn after_wallet_no_steel\(\) -> Vec<String> \{\s*plates_answers\(\)'
                   r'\s*\.into_iter\(\)\s*\.chain\(\[([^\]]+)\]')
    sequence = ','.join((wallet, plates, rest))
    answers = []
    for value in sequence.split(','):
        token = value.strip()
        if token:
            answers.append(token[1:-1] if re.fullmatch(r'"[^"]*"', token) else known[token])
    return '\n'.join(answers) + '\n'


def vendor_config(lock):
    lines = ['[source.crates-io]', 'replace-with="vendored-sources"',
             '[source.vendored-sources]', 'directory="src/vendor"']
    sources = {p['source'] for p in lock['package'] if p.get('source', '').startswith('git+')}
    for source in sorted(sources):
        url, revision = source[4:].split('?rev=')
        rev, resolved = revision.split('#')
        if rev != resolved or not re.fullmatch(r'[0-9a-f]{40}', resolved):
            raise ValueError('expected a git dependency pinned to a full commit')
        lines.extend([f'[source."{url}?rev={rev}"]', f'git="{url}"', f'rev="{rev}"',
                      'replace-with="vendored-sources"'])
    return '\n'.join(lines) + '\n'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('repo', type=Path)
    parser.add_argument('revision', help='full mr commit to test')
    parser.add_argument('work', type=Path, help='new directory for the checkout and its review bundle')
    parser.add_argument('--wallet', type=Path, required=True, help='wallet finalizer checkout')
    parser.add_argument('--check-only', action='store_true', help='check revisions without building')
    args = parser.parse_args()
    if not re.fullmatch(r'[0-9a-f]{40}', args.revision):
        parser.error('supply a full commit ID')
    try:
        wallet = subprocess.check_output(['git', '-C', args.wallet.resolve(), 'rev-parse', 'HEAD'],
                                         text=True).strip()
        check_writers(args.revision, wallet)
    except (ValueError, subprocess.CalledProcessError) as error:
        parser.error(str(error))
    if args.check_only:
        return
    work = args.work.resolve()
    work.mkdir(mode=0o700, exist_ok=False)
    src, bundle, cargo, tmp = (work / n for n in ('src', 'bundle', 'cargo-home', 'tmp'))
    for directory in (src, bundle, cargo, tmp):
        directory.mkdir()
    archive = work / 'source.tar'
    subprocess.run(['git', '-C', args.repo.resolve(), 'archive', '--output', archive, args.revision],
                   check=True)
    with tarfile.open(archive) as source:
        source.extractall(src, filter='data')
    archive.unlink()
    lock = tomllib.loads((src / 'Cargo.lock').read_text())
    (cargo / 'config.toml').write_text(vendor_config(lock))
    codec_source = src / 'crates/mr-codec/src/bin'
    codec_source.mkdir(exist_ok=True)
    shutil.copyfile(ROOT / 'image/tools/w3-public-file.rs', codec_source / 'w3-public-file.rs')
    toolchain = tomllib.loads((src / 'rust-toolchain.toml').read_text())['toolchain']['channel']
    env = dict(os.environ, CARGO_HOME=str(cargo), CARGO_TARGET_DIR=str(work / 'target'),
               TMPDIR=str(tmp), RUSTUP_TOOLCHAIN=toolchain, CARGO_NET_OFFLINE='true')
    subprocess.run(['cargo', 'build', '--offline', '--locked', '-p', 'mr-sitting', '-p', 'mr-codec',
                    '--bin', 'mr-sitting', '--bin', 'w3-public-file'], cwd=src, env=env, check=True)
    for case in ('import', 'export'):
        subprocess.run([sys.executable, '-B', ROOT / 'tests/accept.py', case, '--component'],
                       env=dict(env, W3_PUBLIC_CODEC=str(work / 'target/debug/w3-public-file'),
                                W3_TEST_WORK=str(tmp)), check=True)
    for binary, name in [('mr-sitting', 'review-mr-sitting'), ('w3-public-file', 'review-codec')]:
        subprocess.run(['objcopy', '--strip-debug', work / 'target/debug' / binary, bundle / name],
                       check=True)
    build_wallet(args.wallet, work, bundle)
    # Preserve the separate end-of-session test inputs.
    fixture = (src / 'crates/mr-sitting/tests/common/mod.rs').read_text()
    (bundle / 'public-test-answers').write_text(public_answers(fixture))
    (bundle / 'revision').write_text(args.revision + '\n')
    shutil.copyfile(ROOT / 'tests/fixtures/public-plan.txt', bundle / 'public-plan.txt')
    shutil.copyfile(ROOT / 'tests/guest/observe-reviewed-helper.py', bundle / 'observe-reviewed-helper.py')


if __name__ == '__main__':
    main()
