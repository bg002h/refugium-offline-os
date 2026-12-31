mod draws;

use bip39::{Language, Mnemonic};
use std::slice;
use std::str;

/// Decode physical entropy into BIP39 word indices for the Wayland view.
///
/// # Safety
/// `input` must be non-null and readable for `len` bytes. `output` must
/// point to 24 aligned, writable slots disjoint from the input.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn seed_generate(
    method: u8,
    word_count: usize,
    input: *const u8,
    len: usize,
    output: *mut u16,
) -> u8 {
    if !matches!(word_count, 12 | 24) || len > 1024 {
        return 1;
    }
    // The display supplies a live input buffer and 24 writable index slots.
    let Ok(input) = str::from_utf8(unsafe { slice::from_raw_parts(input, len) }) else {
        return 1;
    };
    let bits = word_count * 32 / 3;
    let entropy = match method {
        1 => draws::dice_hand(input, bits),
        2 => draws::dice_hashed(input, bits),
        3 => draws::coins(input, bits),
        4 => draws::pills(input, bits),
        _ => return 1,
    };
    let entropy = match entropy {
        Ok(entropy) => entropy,
        Err(draws::Refusal::DiceFew | draws::Refusal::Empty) => return 2,
        Err(draws::Refusal::DiceMany) => return 3,
        Err(draws::Refusal::NotMixed) => return 4,
        Err(draws::Refusal::Invalid) => return 1,
    };
    let Ok(phrase) = Mnemonic::from_entropy_in(Language::English, &entropy) else {
        return 1;
    };
    for (i, word) in phrase.word_indices().enumerate() {
        unsafe { output.add(i).write(word as u16) };
    }
    0
}

#[unsafe(no_mangle)]
pub extern "C" fn seed_word(index: u16) -> *const u8 {
    Language::English.word_list()[usize::from(index)].as_ptr()
}

#[unsafe(no_mangle)]
pub extern "C" fn seed_word_len(index: u16) -> usize {
    Language::English.word_list()[usize::from(index)].len()
}

#[cfg(test)]
mod tests {
    use super::*;
    use sha2::{Digest, Sha256};

    fn check(method: u8, length: usize, text: &str, expected: &[u8]) {
        let mut indices = [u16::MAX; 24];
        // This fixture contains synthetic entropy. No phrase is printed.
        let result = unsafe {
            seed_generate(
                method,
                length,
                text.as_ptr(),
                text.len(),
                indices.as_mut_ptr(),
            )
        };
        assert_eq!(result, 0);
        let mnemonic = Mnemonic::from_entropy(expected).expect("valid test entropy");
        assert!(
            indices[..length]
                .iter()
                .map(|i| usize::from(*i))
                .eq(mnemonic.word_indices())
        );
        assert!(indices[length..].iter().all(|i| *i == u16::MAX));
    }

    /// Fair-looking dice that are the same on every run: SHA-256 of a counter, base 6.
    fn dice(count: usize) -> String {
        (0u32..)
            .flat_map(|i| Sha256::digest(i.to_be_bytes()))
            .filter(|byte| *byte < 252)
            .map(|byte| char::from(b'1' + byte % 6))
            .take(count)
            .collect()
    }

    fn bits(bytes: &[u8]) -> impl Iterator<Item = bool> + '_ {
        bytes
            .iter()
            .flat_map(|byte| (0..8).rev().map(move |bit| byte & (1 << bit) != 0))
    }

    #[test]
    fn every_method_at_both_lengths() {
        let sample = Sha256::digest(b"refugium seed test");
        for length in [12, 24] {
            let bytes = length * 4 / 3;
            // Two bits to a roll: 1, 2, 3 and 4 stand for 00, 01, 10 and 11.
            let rolls = sample[..bytes]
                .iter()
                .flat_map(|byte| [6, 4, 2, 0].map(|shift| char::from(b'1' + (byte >> shift & 3))))
                .collect::<String>();
            check(1, length, &rolls, &sample[..bytes]);
            // Split the final pair into a one-bit roll and a two-bit roll.
            // The extra bit of the final roll cannot affect the phrase.
            let mut odd = rolls;
            odd.pop();
            let last = sample[bytes - 1];
            odd.push(if last & 2 == 0 { '5' } else { '6' });
            for extra in [0, 1] {
                let end = char::from(b'1' + 2 * (last & 1) + extra);
                check(1, length, &format!("{odd}{end}"), &sample[..bytes]);
            }
            let flips = bits(&sample[..bytes])
                .map(|bit| if bit { 'H' } else { 'T' })
                .collect::<String>();
            check(3, length, &flips, &sample[..bytes]);
            let dice = dice(if length == 12 { 50 } else { 100 });
            let hash = Sha256::digest(dice.as_bytes());
            check(2, length, &dice, &hash[..bytes]);
            // Every roll counts, also those after the least number.
            let more = self::dice(dice.len() + 13);
            check(2, length, &more, &Sha256::digest(more.as_bytes())[..bytes]);

            let words = Language::English.word_list();
            let count = if length == 12 { 11 } else { 22 };
            let mut input = format!("HTTTTTT {}", words[0..count].join(" "));
            if length == 24 {
                input.push_str(" TTTTTTH");
            }
            let bits = (0..7)
                .map(|i| i == 0)
                .chain((0..count).flat_map(|i| (0..11).rev().map(move |bit| i & (1 << bit) != 0)))
                .chain((0..if length == 24 { 7 } else { 0 }).map(|i| i == 6))
                .collect::<Vec<_>>();
            let expected = bits
                .chunks_exact(8)
                .map(|chunk| {
                    chunk
                        .iter()
                        .fold(0u8, |byte, bit| (byte << 1) | u8::from(*bit))
                })
                .collect::<Vec<_>>();
            check(4, length, &input, &expected);
        }
    }

    fn refusal(method: u8, length: usize, input: &str) -> u8 {
        let mut indices = [u16::MAX; 24];
        let result = unsafe {
            seed_generate(
                method,
                length,
                input.as_ptr(),
                input.len(),
                indices.as_mut_ptr(),
            )
        };
        assert_ne!(result, 0);
        assert!(indices.iter().all(|i| *i == u16::MAX));
        result
    }

    #[test]
    fn rejects_draws_that_repeat_themselves() {
        for (method, length, input) in [
            (1, 12, "12".repeat(32)),
            (1, 12, "3141".repeat(16)),
            (1, 24, "1234".repeat(32)),
            (2, 12, "1".repeat(50)),
            (2, 12, "12".repeat(25)),
            (2, 12, "123456".repeat(9)),
            (2, 12, format!("{}2", "1".repeat(63))),
            (2, 24, format!("{}2", "1".repeat(99))),
            (2, 24, "1234566543".repeat(10)),
            (2, 24, "16554326".repeat(13)),
            (3, 12, "HT".repeat(64)),
            (3, 12, "HTHTTHTT".repeat(16)),
            (3, 12, format!("{}{}", "H".repeat(64), "T".repeat(64))),
            (3, 24, format!("{}T", "H".repeat(255))),
            (4, 12, format!("HTTHTHH{}", " zoo".repeat(11))),
            (4, 12, format!("HTTHTHH{} zoo", " zoo able".repeat(5))),
            (4, 24, format!("HTTHTHH{} TTHTHHT", " zoo able".repeat(11))),
        ] {
            assert_eq!(refusal(method, length, &input), 4, "{method} {input}");
        }
    }

    #[test]
    fn refuses_from_the_stated_limits_on() {
        use crate::draws;
        // One face: 26 of 50 passes, 27 does not. The other rolls are the generator's.
        let share = |ones: usize| {
            let mut rolls = vec![b'1'; ones];
            rolls.extend(dice(400).bytes().filter(|r| *r != b'1').take(50 - ones));
            // Spread the ones, so that only the share can refuse the draw.
            let mut order: Vec<_> = (0..50)
                .map(|i| (Sha256::digest([i as u8]), rolls[i]))
                .collect();
            order.sort();
            String::from_utf8(order.into_iter().map(|(_, r)| r).collect()).unwrap()
        };
        assert!(draws::dice_hashed(&share(26), 128).is_ok());
        assert!(draws::dice_hashed(&share(27), 128).is_err());
        // A draw typed again from its start: 26 new rolls and 24 old ones.
        let rolls = dice(50);
        assert!(draws::dice_hashed(&rolls, 128).is_ok());
        assert!(draws::dice_hashed(&format!("{}{}", &rolls[..26], &rolls[..24]), 128).is_err());
        assert!(draws::dice_hashed(&dice(200).replace(['4', '5', '6'], ""), 128).is_err());
        // Pills: three words again pass, four do not.
        let words = [
            "able", "acid", "army", "baby", "cake", "deer", "echo", "fish", "gift",
        ];
        let pills = |again: usize| {
            let mut row: Vec<_> = words[..11 - again].to_vec();
            row.extend(&words[..again]);
            format!("HTTHTHH {}", row.join(" "))
        };
        assert!(draws::pills(&pills(3), 128).is_ok());
        assert!(draws::pills(&pills(4), 128).is_err());
    }

    #[test]
    fn rejects_short_and_misspelled_draws() {
        assert_eq!(refusal(1, 24, "123"), 2);
        assert_eq!(refusal(2, 24, &dice(99)), 2);
        assert_eq!(refusal(3, 24, &"H".repeat(255)), 1);
        assert_eq!(refusal(4, 24, "HTHTHTH invalid"), 1);
    }

    #[test]
    fn accepts_draws_from_a_generator() {
        let mut state = 0x9e37_79b9_7f4a_7c15_u64;
        let mut next = move |faces: u64| {
            state ^= state << 13;
            state ^= state >> 7;
            state ^= state << 17;
            (state >> 33) % faces
        };
        let mut indices = [0; 24];
        for _ in 0..2_000 {
            let coins: String = (0..128)
                .map(|_| if next(2) == 0 { 'H' } else { 'T' })
                .collect();
            let dice: String = (0..50).map(|_| char::from(b'1' + next(6) as u8)).collect();
            for (method, input) in [(3, &coins), (2, &dice)] {
                let result = unsafe {
                    seed_generate(
                        method,
                        12,
                        input.as_ptr(),
                        input.len(),
                        indices.as_mut_ptr(),
                    )
                };
                assert_eq!(result, 0, "{input}");
            }
        }
    }
}
