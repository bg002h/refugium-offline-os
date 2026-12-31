# Refugium Offline OS

> [!CAUTION]
> **Do not use this system image. You can lose all your bitcoin.**
>
> This is an unfinished engineering preview of a system that makes seeds. It has not been audited, it has known, unfixed defects and more that nobody has found
> yet, and its images are not signed. There is no support and no promise that anything works.
>
> - Never enter a real seed phrase, private key or passphrase.
> - Never keep real bitcoin on a seed it made.
> - Test seeds on signet or testnet only.
>
> The source is public so that it can be read, not so that it can be used.

> **Not version 1 yet.** This software has not reached v1 and has not been
> formally released. Every version published so far is an early build, including
> those that GitHub or this page calls a release. Backward compatibility is not
> guaranteed: a later build may change commands, file formats and card formats,
> and may not read what an earlier one made. Nor is it guaranteed that the
> software and its downloads stay available.

This repository is named `refugium-offline-os`. It holds the W3 design and engineering work for the offline sitting stick, together with its historical test previews. The Tor-enabled signet node is developed separately in `refugium-online-os`. The signet desktop preview below is a connected test fixture.

- [Signet desktop preview](preview/signet/README.md) contains the running VM configuration, startup services, clipboard viewer and instructions to launch or rebuild the test image.
- [Base decision memo](B6-base-memo.md) records why both roles target Ubuntu 24.04 LTS and how the node obtains Blockstream Satellite.
- [Stick design draft](W3-stick-design-draft.md) covers the holder's journey, kernel, hardware, terminal, memory policy, media and updates.
- [W3 specification](design/SPEC_w3_stick.md) defines the proposed holder screens, refusals and acceptance tests.
- [Build plan](design/PLAN_w3_stick.md) and [coverage map](design/PLAN_w3_stick-coverage.tsv) give the proposed test-first build sequence.
- [Noble receiver evidence](evidence/noble-receiver.md) records installation on a clean Ubuntu filesystem and the two image base builds.
- [Noble VM boot evidence](evidence/noble-vm-boot.md) records two independent builds of each USB image, four UEFI boots, the stick's startup refusal and the separate wallet and memory tests.
- [Reviewed W1T helper and cold boots](evidence/w1t-and-cold-boot.md) records a public signet sitting with the W1T review binary, its low-limit and signal behavior, and the two-boot storage test.
- [Distribution research](design/agent-reports/base-options.md) records the package-index comparison.
- [Platform research](design/agent-reports/platform-evidence.md) records the kernel and terminal experiments.
- [Kernel boot observations](evidence/kernel-boot.txt) record the guest with two network adapters presented and a real unprivileged memory-lock check.
- [Component observations](evidence/component-observations.txt) give the resolved kernel properties and the measured terminal history with its positive control.

The dated secure-memory rulings in the coordinator repository govern the stick. A released image requires complete image builds, boots and application integration evidence. Component measurements alone do not qualify an image.

The original spec checkpoint `w3-spec-v1` used Debian 13. The current spec review checkpoint is `w3-spec-v3`, targeting Ubuntu 24.04 LTS and assigning live satellite reception to the user. The earlier unsigned diagnostic disk and terminal measurements used Debian. The diagnostic deliberately omits a qualified strict helper. The released stick, full wallet journey and physical support matrix still require their own results.

## Practise before you use the stick

Practise first on an ordinary computer with test words, never with real ones: the stick cannot open the SeedHammer practice emulator. You can try the SeedHammer's screens in a web browser at <https://quantoshi.xyz/SH2/>. To practise a sitting on a Linux computer with Rust, run `cargo install --git https://github.com/bg002h/mnemonic-refugium --locked --config net.git-fetch-with-cli=true mr-sitting`, then `mr-sitting practice one-seed` (`mr-sitting practice` alone lists the cases). When it says it cannot serve the emulator, type the word it asks for, and it goes on without steel plates.

The stick reads every keyboard as a US keyboard. On another keyboard some keys give other letters or signs than their labels show, and a passphrase you type hidden would then not be the one you wrote down. Do not use the right Alt key (AltGr): the programs do not read it as the screen before the session does. Before the session starts, the stick says so and shows what the keys give: type some keys and press Enter. Do not type a passphrase or seed there. Press Enter on an empty line to start.

## Installing the stick's programs

`scripts/build-rootfs.py sitting-stick WORK --applications BUNDLE --trusted-digest SHA256` installs the programs that `image/profiles/sitting-stick.json` lists. `BUNDLE` holds the programs, their sources and `inputs.json`; the digest is that of `inputs.json`, from the authenticated build lock. The step also records the digest of `mr-sitting` in `/usr/lib/refugium/strict-helper.sha256`, which the stick compares before every session. Without these options the build says that a stick made from it refuses to start its session. No stick image has been built from a full bundle yet.

## Writing a SeedHammer

The stick's session user may open an RP2350 in BOOTSEL mode, so that `picotool` can write a SeedHammer. A udev rule gives that one USB device (`2e8a:000f`) to the group `plugdev`, which the session carries. The sitting program needs picotool 2.0 or later and says so if it finds an older one. No stick image has been booted with the rule, and no SeedHammer has been written from the stick.

## Encrypted scratch folder

The sitting stick has a folder, `/mnt/secure`, for files that are useful for a short while. It takes up to 512 MiB of RAM and holds about 467 MiB of files. It is a filesystem in RAM, encrypted with a random key that is never written to a file. The session user owns it.

A full folder can keep 512 MiB of RAM allocated until power-off, in addition to the image and the session’s locked memory. The minimum RAM requirement has not been measured. Test the full folder alongside a running sitting before setting that minimum.

A system service opens the folder at boot, before the holder session, and closes it at shutdown. Closing destroys the key. Everything in the folder is gone when it is closed, wiped or powered off. The encrypted bytes may stay in RAM until the computer is powered off.

Closing the lid or pressing the power button briefly does nothing. Before the panel is there, or after it is gone, a brief press turns the computer off. The computer stays on and the screen's contents are still there when the lid is opened. Use **Power off** in the panel before you leave the computer. Everything not transferred to another medium is lost at shutdown.

The terminal, and what runs in it, gets `/mnt/secure/tmp` as its temporary folder (`TMPDIR`). The sitting program keeps its own working files where it did before, in the session's runtime folder in ordinary memory.

A terminal waits about one second for a wipe to finish. If it takes longer, that terminal silently uses ordinary memory for temporary files until you close it. Open a new terminal after the wipe finishes.

The startup check verifies the mapping name, UUID and backing device. It cannot confirm the cipher or key. Those depend on the privileged program that opens the folder.

When the scratch folder is full, a program may silently use ordinary memory instead. For example, Python can choose `/tmp` when it cannot create a temporary file in `TMPDIR`.

The panel warning reflects startup. Open the warning or “Wipe scratch folder” to check current availability and space. You can cancel without wiping. Neither window can tell where an application has already put its files.

**Wipe now.** The panel has a control, "Wipe scratch folder". It asks once, then closes the folder, which destroys its key, and opens a new empty one with a new key. It wipes this folder only, not other memory. It does nothing while a sitting runs, or while a program has a file open in the folder or is working inside it. If a step fails, it says so and does not call the folder wiped while its key may still be there.

If the folder cannot be set up, the stick still starts, `/mnt/secure` cannot be written to, the panel shows a warning, and temporary files stay in ordinary memory until power-off.

Any program of the session user can ask for a wipe; it can also delete the files without one. It can ask for nothing else: the request is a connection to one socket, and nothing sent on it is read.

The limits: while the folder is open, somebody who controls the running system or reads its memory can read the files, because the key and recently used file contents are in RAM. The encryption does not make this folder a safe place for seeds.

This has been tested with its components and in a disposable virtual machine. No stick image has been booted with it.

## Packing an image

`scripts/pack-uki.sh` stops unless `KERNEL_SHA256`, `UKI_STUB_SHA256` and `BUSYBOX_SHA256` hold the SHA-256, in lowercase hex, of the compiled kernel, the EFI stub and the builder's `/usr/bin/busybox`. [Rebuild the preview](preview/signet/README.md#rebuild-the-preview) gives the commands for the last two.

No digest of a compiled stick or node kernel is published yet, and the source digest in `image/base.lock.json` cannot stand in for it. Until one is, note the kernel's SHA-256 where you compiled it from the checked source, and carry it to the packing VM apart from the kernel. That finds a kernel changed on the way, not one compiled wrongly.

## Licence

At your option, the [MIT License](LICENSE) or the [Unlicense](UNLICENSE): SPDX `MIT OR Unlicense`. This covers this repository's own code and text. It does not cover other people's work: a patch here is for a program that keeps its own licence, and so does every package that goes into an image.
