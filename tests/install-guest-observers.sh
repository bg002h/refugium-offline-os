#!/bin/sh
# Install test-only observers into a prepared root directory before packing a diagnostic image.
set -eu
case "$#" in 2|3) ;; *) echo 'Usage: install-guest-observers.sh ROOT storage | ROOT memory | ROOT review BUNDLE' >&2; exit 2;; esac
root=$(realpath "$1")
test "$root" != / && test -f "$root/etc/os-release" && test -f "$root/usr/lib/refugium/preflight.py" || exit 2
guest=$(CDPATH='' cd -- "$(dirname -- "$0")/guest" && pwd)
target="$root/usr/lib/refugium"
units="$root/etc/systemd/system"
enable_unit() {
    install -m644 "$guest/$1" "$units/$1"
    mkdir -p "$units/multi-user.target.wants"
    ln -sf "../$1" "$units/multi-user.target.wants/$1"
}

case "$2" in
    memory)
        test "$#" -eq 2 || exit 2
        install -m644 "$guest/observe-session-memory.py" "$target/"
        # Instrument only the diagnostic copy. The shell in the real terminal writes its limits.
        python3 - "$root/usr/local/bin/x-terminal-emulator" <<'PYTHON'
from pathlib import Path
import sys
p = Path(sys.argv[1])
src = p.read_text()
hook = "terminal = '/usr/bin/alacritty'"
prefix = """sys.argv[4] = '{ ulimit -Sl; ulimit -Hl; } > "$XDG_RUNTIME_DIR/w3-terminal-ulimits"; ' + sys.argv[4]"""
if src.count(hook) != 1 or prefix in src:
    sys.exit('unexpected terminal wrapper in diagnostic root')
p.write_text(src.replace(hook, prefix + '\n' + hook))
PYTHON
        enable_unit w3-session-memory.service
        exit 0
        ;;
    storage)
        test "$#" -eq 2 || exit 2
        install -m644 "$guest/observe-cold-boot.py" "$target/"
        extra=w3-storage-observe.service
        ;;
    review)
        test "$#" -eq 3 || exit 2
        bundle=$(realpath "$3")
        install -d "$target/review-control"
        for file in review-mr-sitting review-codec mr-finalize-sitting; do
            install -m755 "$bundle/$file" "$target/review-control/$file"
        done
        for file in public-plan.txt first.json second.json; do
            install -m644 "$bundle/$file" "$target/review-control/$file"
        done
        install -m644 "$guest/observe-reviewed-helper.py" "$target/review-control/"
        extra=w3-review-control.service
        ;;
    *) exit 2;;
esac
install -m644 "$guest/observe-image.py" "$target/vm-observe.py"
enable_unit w3-vm-observe.service
enable_unit "$extra"
