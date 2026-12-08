# Sitting-stick memory acceptance

The owner set the camera-capable session limit to **512 MiB** (536870912 bytes soft and hard). The limit is per process. Camera capture and peak memory use on physical hardware remain unmeasured.

## W3 C1 — freed pages

All three image roles use the UKI command line in `image/boot/cmdline`. Sitting preflight requires the explicit setting and the kernel decision captured by PID 1 in root-owned tmpfs. The boot below used the sitting kernel from the pinned public-fixture desktop. The disabled control used the same public-only root, kernel and completed line-mode signet sitting.

| Guest memory check after the fixture process exited | Clearing enabled | Clearing disabled |
|---|---:|---:|
| Complete 24-word public fixture | 0 | 1 |
| Fixed nine-word interior of that fixture | 0 | 2 |

The observer counted only those two predetermined strings inside the disposable guest’s RAM. Both runs produced the expected public handback. To distinguish the input file from process residue, the diagnostic root stored the public answers in reverse byte order and the test process supplied the original bytes over stdin. An earlier control that left readable copies of the answers in the filesystem found two copies even with clearing enabled. These counts describe the measured normal exit. Signal and immediate-exit paths and individual words were not separately measured.

## W3 items 6 and 8 — session and image

The private diagnostic used the existing signet fixture binaries pinned in `preview/signet/SHA256SUMS`. The standard session unit launched Weston, the real GUI, Alacritty and the helper. A diagnostic-only shell prefix recorded both ulimits inside the launched terminal. The observer discovered its process chain through procfs and checked the effective, permitted and ambient capability sets. These lines came from the guest serial console.

```text
W3-BOOT session LimitMEMLOCK=536870912
W3-BOOT session LimitMEMLOCKSoft=536870912
W3-BOOT cmdline quiet ro console=ttyS0,115200 console=tty0 rdinit=/init systemd.gpt_auto=no noresume init_on_free=1
W3-BOOT kernel [    0.013310] mem auto-init: stack:all(zero), heap alloc:off, heap free:on
W3-BOOT swaps absent
W3-BOOT power states=freeze,mem resume=absent
W3-BOOT strict-memory -rw-r--r-- uid=0 size=0
W3-BOOT alacritty configured history=0
W3-BOOT public-signet line-mode exit=0 handback=matched
W3-BOOT terminal ulimit_kib soft=524288 hard=524288
W3-BOOT mr-gui -> alacritty -> mr-sitting uid=1000 CAP_IPC_LOCK=absent
```

A separate boot of the same diagnostic desktop exercised the shipped Alacritty under Weston. Its terminal grid retained zero lines beyond the visible screen with the image configuration. An otherwise identical run with ten lines of history retained ten.

Ordinary suspend remains enabled. The running kernel offered freeze and mem. The image disables hibernation and swap and retains noresume.

## Repeating the checks

- **w3-image-policy** stages the session files for the sitting and signet roles and checks all three role configurations. It exercises clearing, resume, swap, hibernation, limit, scrollback and missing-marker mutations. D04 has a separate test for an unavailable or contradictory boot setting and missing kernel evidence.
- **w3-boot-session** uses the hosted Ubuntu VM’s systemd and a real Alacritty window under Xvfb. It reads both shell limits, checks capabilities and compares the terminal grids with history set to zero and ten. A child restricted to the old limit reports 65536 KiB and fails the new limit criterion. The private application chain is exercised locally.
- **w3-boot-page-clearing** compiles the pinned sitting kernel, packs a diagnostic USB image using the repository packer and boots its UKI in QEMU under OVMF. The test reads the embedded UKI command line and the live guest’s report. It then boots the same diagnostic payload with clearing disabled, requires the kernel’s off report and checks that the diagnostic refuses.
- For the private application check, install the session files in the diagnostic image root, then run `sh tests/install-guest-observers.sh ROOT memory` before packing it. Launch a sitting from the wallet. The observer checks the shell and process chain automatically. The completed line-mode run and RAM counts above were measured separately on the local signet fixture. Private binaries and guest RAM stay off hosted CI.
