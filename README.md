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

## Writing a SeedHammer

The stick's session user may open an RP2350 in BOOTSEL mode, so that `picotool` can write a SeedHammer. A udev rule gives that one USB device (`2e8a:000f`) to the group `plugdev`, which the session carries. The sitting program needs picotool 2.0 or later and says so if it finds an older one. No stick image has been booted with the rule, and no SeedHammer has been written from the stick.

## SeedHammer emulator page

The stick carries the SeedHammer emulator page that a practice serves, in `/usr/share/mr-sitting/emulator/`. It is built before the image, with network access, from the SeedHammer commit and Go version in `image/emulator.lock.json`, by that repository's `cmd/emu/build.sh`:

```sh
scripts/build-emulator EMULATOR
scripts/build-rootfs.py sitting-stick WORK --emulator EMULATOR
```

`EMULATOR` is a folder that does not exist yet. The three files are installed only if each has its recorded SHA-256. Nothing is fetched at boot.

**The page cannot be opened on the stick yet.** The sitting kernel has no TCP/IP (`CONFIG_INET` is off), so a practice cannot serve it, and the image has no web browser. A practice on the stick says that it cannot serve the emulator. No stick image has been built or booted with the page.

## Encrypted scratch folder

The sitting stick has a folder, `/mnt/secure`, for files that are useful for a short while. It takes up to 512 MiB of RAM and holds about 467 MiB of files. It is a filesystem in RAM, encrypted with a random key that is never written to a file. The session user owns it.

A system service opens the folder at boot, before the holder session, and closes it at shutdown. Closing destroys the key. Everything in the folder is gone when it is closed, wiped or powered off. The encrypted bytes may stay in RAM until the computer is powered off.

The terminal, and what runs in it, gets `/mnt/secure/tmp` as its temporary folder (`TMPDIR`). The sitting program keeps its own working files where it did before, in the session's runtime folder in ordinary memory.

**Wipe now.** The panel has a control, "Wipe scratch folder". It asks once, then closes the folder, which destroys its key, and opens a new empty one with a new key. It wipes this folder only, not other memory. It does nothing while a sitting runs, or while a program has a file open in the folder or is working inside it. If a step fails, it says so and does not call the folder wiped while its key may still be there.

If the folder cannot be set up, the stick still starts, `/mnt/secure` cannot be written to, the panel shows a warning, and temporary files stay in ordinary memory until power-off.

Any program of the session user can ask for a wipe; it can also delete the files without one. It can ask for nothing else: the request is a connection to one socket, and nothing sent on it is read.

The limits: while the folder is open, somebody who controls the running system or reads its memory can read the files, because the key and recently used file contents are in RAM. The encryption does not make this folder a safe place for seeds.

This has been tested with its components and in a disposable virtual machine. No stick image has been booted with it.
