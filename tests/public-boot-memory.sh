#!/bin/bash
# Public Ubuntu VM runner only. Build a diagnostic USB image with the pinned sitting kernel.
set -euo pipefail
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
kernel=$(realpath "$1")
# Diagnostic build only. Snapshot the runner inputs for consistency during packing.
digest() { sha256sum < "$1" | cut -d ' ' -f1; }
KERNEL_SHA256=$(digest "$kernel")
UKI_STUB_SHA256=$(digest /usr/lib/systemd/boot/efi/linuxx64.efi.stub)
BUSYBOX_SHA256=$(digest /usr/bin/busybox)
export KERNEL_SHA256 UKI_STUB_SHA256 BUSYBOX_SHA256
root=$work/root
mkdir -p "$root"/{sbin,bin,etc,usr/lib,dev,proc,sys,run,home,tmp,var}
cp /usr/bin/busybox "$root/bin/busybox"
printf 'ID=mr-sitting-stick\n' > "$root/etc/os-release"
scripts/install-session-memory sitting-stick "$root"
cat > "$root/sbin/init" <<'GUEST'
#!/bin/busybox sh
exec >/dev/ttyS0 2>&1
set -eu
bb=/bin/busybox
cmd=$($bb cat /proc/cmdline)
report=$($bb cat /run/refugium-mem-auto-init)
echo "W3-BOOT cmdline $cmd"
echo "W3-BOOT kernel $report"
case " $cmd " in
    *" init_on_free=1 "*) ;;
    *) echo "W3-BOOT public diagnostic refused clearing setting"; $bb poweroff -f; exit 1;;
esac
case "$report" in *"heap free:on"*) ;; *) exit 1;; esac
test ! -e /proc/swaps
test ! -e /sys/power/resume
states=$($bb cat /sys/power/state)
case " $states " in *" disk "*) exit 1;; esac
test -f /etc/mr-sitting/strict-memory && test ! -L /etc/mr-sitting/strict-memory
$bb stat -c 'W3-BOOT strict-memory %F size=%s uid=%u mode=%a' /etc/mr-sitting/strict-memory
echo "W3-BOOT swaps absent states=$states resume=absent"
echo "W3-BOOT public diagnostic passed"
$bb poweroff -f
GUEST
chmod +x "$root/sbin/init"
export SOURCE_DATE_EPOCH=1795046400
scripts/pack-uki.sh sitting-stick "$root" "$kernel" /usr/lib/systemd/boot/efi/linuxx64.efi.stub "$work/stick.img"
mcopy -i "$work/stick.img@@1048576" ::/EFI/BOOT/BOOTX64.EFI "$work/boot.efi"
objcopy --dump-section ".cmdline=$work/args" --dump-section ".initrd=$work/initrd" "$work/boot.efi" "$work/copy.efi"
python3 scripts/check-image-memory.py sitting-stick "$root" "$kernel" "$work/args"
code=/usr/share/OVMF/OVMF_CODE_4M.fd
cp /usr/share/OVMF/OVMF_VARS_4M.fd "$work/vars.fd"
timeout 150 qemu-system-x86_64 -nodefaults -no-user-config -no-reboot -machine q35,accel=kvm:tcg \
  -m 1024 -smp 2 -display none -monitor none -serial "file:$work/console" \
  -drive "if=pflash,format=raw,readonly=on,file=$code" -drive "if=pflash,format=raw,file=$work/vars.fd" \
  -device qemu-xhci,id=usb -drive "if=none,id=boot,readonly=on,format=raw,file=$work/stick.img" \
  -device usb-storage,bus=usb.0,drive=boot,bootindex=1
grep 'W3-BOOT' "$work/console"
grep -Fq 'W3-BOOT public diagnostic passed' "$work/console"
# Boot the same public diagnostic payload with one changed argument. Keep firmware and
# packaged UKI acceptance above separate from this intentionally insecure kernel control.
cmdline=$(cat image/boot/cmdline)
timeout 90 qemu-system-x86_64 -nodefaults -no-user-config -no-reboot -machine q35,accel=kvm:tcg \
    -m 1024 -smp 2 -display none -monitor none -serial "file:$work/control" \
    -kernel "$kernel" -initrd "$work/initrd" -append "${cmdline/init_on_free=1/init_on_free=0}"
grep 'W3-BOOT' "$work/control"
grep -Fq 'heap free:off' "$work/control"
grep -Fq 'W3-BOOT public diagnostic refused clearing setting' "$work/control"
if grep -Fq 'W3-BOOT public diagnostic passed' "$work/control"; then exit 1; fi
