//! Entropy extraction adapted from mr-sitting at 5de47c92 (draws.rs).
use bip39::Language;
use sha2::{Digest, Sha256};
use zeroize::Zeroizing;

#[derive(Debug)]
pub enum Refusal {
    Empty,
    Invalid,
    DiceFew,
    DiceMany,
    NotMixed,
}

fn chars(input: &str) -> Zeroizing<Vec<char>> {
    let mut out = Zeroizing::new(Vec::with_capacity(input.len()));
    out.extend(input.chars().filter(|c| !c.is_ascii_whitespace()));
    out
}

/// Whether some shift of the draw lands on itself far more often than fair draws do.
/// That finds short repeating patterns (with a slip or two), long runs and a favoured face.
/// In a fair draw the number of places that match under one shift is binomial.
fn echoes<T: PartialEq>(draw: &[T], limit: impl Fn(usize) -> usize) -> bool {
    (1..draw.len()).any(|shift| {
        let same = draw.iter().zip(&draw[shift..]).filter(|(a, b)| a == b);
        same.count() >= limit(draw.len() - shift)
    })
}

/// The odds of refusing a fair draw are below 1 in 10 million for every method and length.
fn mixed_dice(rolls: &[u8]) -> Result<(), Refusal> {
    let seen = [1, 2, 3, 4, 5, 6].map(|face| rolls.iter().filter(|r| **r == b'0' + face).count());
    let faces = seen.iter().filter(|count| **count > 0).count();
    if faces < 4
        || seen.iter().any(|count| *count >= rolls.len() / 2 + 2)
        || echoes(rolls, |n| n / 3 + 14)
    {
        return Err(Refusal::NotMixed);
    }
    Ok(())
}

fn mixed_coins(flips: &[bool]) -> Result<(), Refusal> {
    let heads = flips.iter().filter(|f| **f).count();
    if heads.max(flips.len() - heads) >= flips.len() * 3 / 4 + 2 || echoes(flips, |n| n * 3 / 4 + 8)
    {
        return Err(Refusal::NotMixed);
    }
    Ok(())
}

fn pack(bits: &[bool]) -> Zeroizing<Vec<u8>> {
    let mut out = Zeroizing::new(vec![0u8; bits.len().div_ceil(8)]);
    for (i, b) in bits.iter().enumerate() {
        if *b {
            out[i / 8] |= 0x80 >> (i % 8);
        }
    }
    out
}

pub fn dice_hand(rolls: &str, bits: usize) -> Result<Zeroizing<Vec<u8>>, Refusal> {
    let c = chars(rolls);
    if c.is_empty() {
        return Err(Refusal::Empty);
    }
    if c.iter().any(|c| !('1'..='6').contains(c)) {
        return Err(Refusal::Invalid);
    }
    let mut b: Zeroizing<Vec<bool>> = Zeroizing::new(Vec::with_capacity(bits + 1));
    let mut reached = None;
    for (i, c) in c.iter().enumerate() {
        match c {
            '1' => b.extend([false, false]),
            '2' => b.extend([false, true]),
            '3' => b.extend([true, false]),
            '4' => b.extend([true, true]),
            '5' => b.push(false),
            _ => b.push(true),
        }
        if b.len() >= bits {
            reached = Some(i + 1);
            break;
        }
    }
    let Some(k) = reached else {
        return Err(Refusal::DiceFew);
    };
    if c.len() > k {
        return Err(Refusal::DiceMany);
    }
    let rolled = Zeroizing::new(c.iter().map(|d| *d as u8).collect::<Vec<_>>());
    mixed_dice(&rolled)?;
    b.truncate(bits);
    Ok(pack(&b))
}

pub fn dice_hashed(input: &str, bits: usize) -> Result<Zeroizing<Vec<u8>>, Refusal> {
    let mut digits = Zeroizing::new(Vec::with_capacity(input.len()));
    digits.extend(input.bytes().filter(|c| !c.is_ascii_whitespace()));
    let minimum = if bits == 128 { 50 } else { 100 };
    if digits.iter().any(|c| !(b'1'..=b'6').contains(c)) {
        return Err(Refusal::Invalid);
    }
    if digits.len() < minimum {
        return Err(Refusal::DiceFew);
    }
    mixed_dice(&digits)?;
    let mut digest = Sha256::digest(&*digits);
    let out = Zeroizing::new(digest[..bits / 8].to_vec());
    zeroize::Zeroize::zeroize(digest.as_mut_slice());
    Ok(out)
}

pub fn coins(input: &str, bits: usize) -> Result<Zeroizing<Vec<u8>>, Refusal> {
    let mut out = Zeroizing::new(Vec::with_capacity(bits));
    append_flips(&mut out, input, bits)?;
    mixed_coins(&out)?;
    Ok(pack(&out))
}

fn append_flips(out: &mut Vec<bool>, input: &str, count: usize) -> Result<(), Refusal> {
    let flips = chars(input);
    if flips.len() != count {
        return Err(Refusal::Invalid);
    }
    for c in flips.iter() {
        match c {
            'h' | 'H' | '1' => out.push(true),
            't' | 'T' | '0' => out.push(false),
            _ => return Err(Refusal::Invalid),
        }
    }
    Ok(())
}

pub fn pills(input: &str, bits: usize) -> Result<Zeroizing<Vec<u8>>, Refusal> {
    let pills = if bits == 128 { 11 } else { 22 };
    let mut parts = input.split_ascii_whitespace();
    let mut out = Zeroizing::new(Vec::with_capacity(bits));
    append_flips(&mut out, parts.next().ok_or(Refusal::Invalid)?, 7)?;
    let mut indices = Zeroizing::new(Vec::with_capacity(pills));
    for _ in 0..pills {
        let word = parts.next().ok_or(Refusal::Invalid)?;
        let index = Language::English.find_word(word).ok_or(Refusal::Invalid)?;
        indices.push(index);
        out.extend((0..11).rev().map(|bit| index & (1 << bit) != 0));
    }
    if echoes(&indices, |_| 4) {
        return Err(Refusal::NotMixed);
    }
    if bits == 256 {
        append_flips(&mut out, parts.next().ok_or(Refusal::Invalid)?, 7)?;
    }
    if parts.next().is_some() {
        return Err(Refusal::Invalid);
    }
    Ok(pack(&out))
}
