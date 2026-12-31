# Refugium Seed Creator

> **Not version 1 yet.** This software has not reached v1 and has not been
> formally released. Every version published so far is an early build, including
> those that GitHub or this page calls a release. Backward compatibility is not
> guaranteed: a later build may change commands, file formats and card formats,
> and may not read what an earlier one made. Nor is it guaranteed that the
> software and its downloads stay available.

A keyboard-driven Wayland utility extracted from the entropy routines in
`mr-sitting` at `5de47c92329b9c90d1f2af82fb7f46ef010248b2`. It creates
an English BIP39 phrase with 128 or 256 entropy bits. There are no
Refugium seed letters, derived keys, wallet connections or sitting files.
The app never sends seed material to a file, clipboard or terminal.

The four draws are hand-checkable dice, SHA-256 hashed dice, coin flips,
and Entropia pills with coin flips. Use fair independent draws. The
program refuses a draw that repeats itself, such as a short pattern typed
over and over, one face nearly every time or rolls of only three faces. It cannot tell whether a
draw was made up, so make every draw with real dice, coins or pills. A
fair draw is refused less than once in ten million times. An entry holds
at most 1,024 characters, and a line says so when it is full. The
hashed dice minimums are 50 and 100 rolls. For 12 words, the pill draw
uses seven flips and eleven independent pill words. For 24 words it uses
seven flips, twenty-two pill words and seven more flips. Use one space
between pill words and compact H/T or 1/0 groups for flips.

Record the displayed words on paper. Press Enter to hide them. Press
Enter again to check every word in order, or type a number from 4 to 12
to check only that many positions, sampled without replacement. A
mistake on paper in a word that is not checked is not found, and the last
page says how many words were not checked. The app uses Linux randomness
to select check positions only. Wrong words
keep the current position active. Press F2 during the check to see the
same phrase again. Press Enter to hide it and start the check over. Escape or clicking × in the title bar
discards the session.

The utility requires whole-process memory locking before it accepts
entropy, disables core dumps, zeroizes the entered entropy and word
indices, and scrubs its shared display buffers when released and on
handled exits. The offline Weston session provides a 512 MiB lock
allowance. Weston and the display stack also see rendered pixels, so use
a trusted offline environment. A forced kill or power loss cannot run
the exit handler. The signet VM is a development preview for synthetic
draws.

## Build and integrate

Build on x86-64 Linux against Ubuntu Noble compatible libraries. Install
Rust and Cargo 1.92 or later, a C compiler, pkg-config, Wayland client and protocol
development files, Cairo development files, and xkbcommon development
files. From the repository root, run:

```sh
image/tools/refugium-seed/build .work/seed/refugium-seed
```

`build --test OUTPUT` builds a test of every page instead and runs it.
`cargo test --locked` in this directory tests the draws.

Pass the resulting binary to `scripts/build-rootfs.py sitting-stick
WORK --seed-creator BINARY --seed-creator-digest SHA256`, or pass it as
the sixth argument to `preview/signet/build` with its SHA-256 in
`SEED_CREATOR_SHA256`. A binary with another SHA-256 is not installed. The installer puts a sprout launcher in Weston’s
desktop panel. The binary requires Wayland, Cairo and xkbcommon.

### Checking a dice draw by hand

For 12 words keep 128 bits. For 24 words keep 256 bits.

1. For hand-checkable dice, write 00, 01, 10, 11, 0 or 1 for faces
   1 through 6 respectively. Read left to right, most significant bit
   first. Stop on the roll that reaches the bit count. If that roll
   gives one extra bit, discard only its second bit.
2. For hashed dice, use every roll in order, including those beyond
   the minimum. Hash the ASCII digits with SHA-256 once, without spaces,
   separators or a final newline. Keep the first 16 bytes for 12 words
   or all 32 bytes for 24 words.

For either method, append the first 4 or 8 bits respectively of SHA-256
of the retained bytes. Split into 11-bit numbers and look each up in
the English BIP39 list, counting the first word as zero.
