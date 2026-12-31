# Signet desktop preview

> **Not version 1 yet.** This software has not reached v1 and has not been
> formally released. Every version published so far is an early build, including
> those that GitHub or this page calls a release. Backward compatibility is not
> guaranteed: a later build may change commands, file formats and card formats,
> and may not read what an earlier one made. Nor is it guaranteed that the
> software and its downloads stay available.

This x86-64 VM lets a tester run the wallet, the sitting TUI and Bitcoin Core together using public signet and test keys. It is an unsigned development image. The offline sitting stick and the separate node retain their own profiles.

## Test the sitting

The wallet connects to Core on guest loopback using the live user's RPC cookie. On a synced node the wallet opens at **Start**. Choose **Create a Refugium → Build my own**, add a creator and an **Everyday** refuge, then open **Seeds and keys**. Set at least one seed to be made or brought in the sitting. For example, select **Grown from root 1**. The wallet then shows **The sitting**. Choose the sitting folder and press **Export the plan and start the sitting**. Alacritty opens the W1T helper. A second completed sitting needs a fresh folder. The gold key in the top bar opens the full sample file from the live user's home. Choose **Copy line** or select text and press Ctrl+C, then use Ctrl+V in the wallet.

At the closing wait, this wallet build can read the hand-back. Its closing-file writer is still pending. To finish this test, press S in the TUI to skip the wallet check, press Enter to finish, then choose **Read the hand-back** in the wallet. The final wallet check remains unverified.

Guest clipboard transfers work within the desktop. The read-only boot disk supplies the fixture on every boot and the init script compares the whole copy. The live home, cookies and Core wallets live in RAM. Only the signet data disk persists. Each boot starts Core 31.1 with one configured P2P peer. QEMU forwards this peer to the host's loopback port 38333. RPC stays inside the guest. A host archival public-signet peer listening on that port must be available for a fresh guest to catch up. On a long initial sync the wallet may open its node status page.

## Launch a separate instance

Use Linux with KVM, session libvirt, QEMU with user networking, virt-manager and a matching pair of x86-64 OVMF firmware files. Obtain the boot disk from the coordinator. Compare its SHA-256 with the corresponding entry in [SHA256SUMS](SHA256SUMS). The following commands use a fresh state directory and create a sparse 56 GiB ext4 disk. It grows as Core downloads signet. Run the commands from this directory in a session without an existing domain named `refugium-signet`.

```sh
mkdir -m 700 signet-state
./make-chain.py signet-state/chain.ext4
./domain.py /path/to/refugium-signet.img signet-state/chain.ext4 signet-state \
    /path/to/OVMF_CODE.fd /path/to/OVMF_VARS.fd > signet-state/domain.xml
virsh -c qemu:///session define --validate signet-state/domain.xml
virsh -c qemu:///session start refugium-signet
virt-manager --connect qemu:///session --show-domain-console refugium-signet
```

The configured display is 1920 × 1200. The sitting terminal opens at about 95% of the display height, rounded to the closest row. The default width remains 88 columns when they fit. The connection status in the serial log contains public chain height, peer count and a wallet RPC availability flag.

## Rebuild the preview

The kit has three pinned binary inputs. The clipboard base supplies the Ubuntu Noble desktop, the complete example fixture, the GTK viewer and the two application binaries. The Core tar contains the runtime dependency closure for Bitcoin Core 31.1. The Linux 6.12.118 kernel uses [kernel.config](kernel.config). Obtain these three inputs from the coordinator. Their digests and the two installed application hashes are in [SHA256SUMS](SHA256SUMS).

Run the following inside a disposable root build VM with at least 10 GiB of workspace, systemd-ukify with its x86-64 EFI stub, static BusyBox, mtools, squashfs-tools, binutils, cpio, dosfstools, gzip, Python 3, a C compiler, pkg-config and GTK 3 development headers. The build verifies its inputs, extracts a fresh base, installs the signet profile and writes a new disk.

The build also compares the EFI stub and `/usr/bin/busybox` with `UKI_STUB_SHA256` and `BUSYBOX_SHA256`. No list in this repository gives these two digests. Take them from the distribution's packages, which apt checks against the signed archive, and not from the installed files. In the same VM, as root, with the package lists up to date:

```sh
packages=$(mktemp -d)
(cd "$packages" && apt-get download \
    "systemd-boot-efi=$(dpkg-query -W -f '${Version}' systemd-boot-efi)" \
    "busybox-static=$(dpkg-query -W -f '${Version}' busybox-static)")
export UKI_STUB_SHA256=$(dpkg-deb --fsys-tarfile "$packages"/systemd-boot-efi_*.deb |
    tar -xO ./usr/lib/systemd/boot/efi/linuxx64.efi.stub | sha256sum | cut -d ' ' -f 1)
export BUSYBOX_SHA256=$(dpkg-deb --fsys-tarfile "$packages"/busybox-static_*.deb |
    tar -xO ./usr/bin/busybox | sha256sum | cut -d ' ' -f 1)
```

This finds an installed file that differs from its package. It does not find a bad package or a changed VM. The kernel digest comes from `SHA256SUMS`. Then, in the same shell:

```sh
./build /path/to/clipboard-base.img /path/to/core.tar /path/to/signet-kernel \
    /usr/lib/systemd/boot/efi/linuxx64.efi.stub /path/to/new-preview.img
```

The repack assigns the signet preview its own GPT identifiers. Digest entries label the specific artifacts they cover.

The wallet source was `refugium-wallet@5da720457b7f6d2cc7e9cc375d5a20c4f00909b9`. The helper was `mnemonic-refugium@c532e250a7719d0359144b20f820417e1f74870c` with the [temporary strict-memory patch](strict-test.patch), built with Cargo feature `stick-strict-test`. The [key viewer source](public-keys.c) uses GTK 3. The session grants a 64 MiB soft and hard lock limit. The helper remains unqualified for real secrets. In particular, emergency allocation failure can bypass cleanup. The session's transfer controls and complete stick acceptance are still open. Use **Power off** in the panel before you leave the computer. Closing the lid or pressing the power button briefly does nothing. Before the panel is there, or after it is gone, a brief press turns the computer off.

Weston displays a 3840 × 2160 slate-and-copper wallpaper using the Refugium Wallet shield. Minimize the wallet to see the entire desktop. The preview prepares the Xwayland socket directory immediately before Weston starts.

## Seed Creator

When the preview is built with the optional Seed Creator binary, the
sprout in the Weston panel opens a standalone English BIP39 generator.
Use synthetic entropy in this signet preview. Type 12 or 24, choose a
physical draw, and back up the words shown on screen. Enter hides the
phrase. A second Enter checks every word; a number from 4 to 12 checks only
that many random words. Press F2 during verification to review the phrase and start a fresh check. [Build and use the Seed Creator](../../image/tools/refugium-seed/README.md)

The preview can use a 70-pixel Weston panel with 64 × 64 launchers and
left-aligned wallet placement. Apply [the desktop patch](weston-desktop.patch)
to Weston 13.0.0, build the `clients/weston-desktop-shell` and
`desktop-shell/desktop-shell.so` Meson targets against Ubuntu Noble, and
set `WESTON_BUILD_DIR` to the absolute Meson build directory when running
the image recipe. The stock Weston build uses the compact launcher images.
