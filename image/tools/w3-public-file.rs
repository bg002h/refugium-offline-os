//! Build in the pinned mr-codec source tree. Restrict this program to a nonprivileged user.
use mr_codec::sitting::{closing, handback, plan, sealed};
use mr_codec::{seatcheck, seatkey};
use serde_json::Value;
use sha2::{Digest, Sha256};
use std::io::{self, Read};
use std::process::ExitCode;

/// The largest approval the sitting program reads.
const APPROVAL_LIMIT: usize = 1024 * 1024;

/// The characters a card string holds after its kind (bech32's).
const CARD_CHARACTERS: &str = "qpzry9x8gf2tvdw0s3jn54khce6mua7l";

fn sha256(bytes: &[u8]) -> String {
    format!("{:x}", Sha256::digest(bytes))
}

/// The wallet's approval and the plan's own bytes inside it. An approval is named by its SHA-256.
fn approved_plan(id: &str, input: &[u8]) -> Option<(Value, String)> {
    if input.len() > APPROVAL_LIMIT || sha256(input) != id {
        return None;
    }
    let approval: Value = serde_json::from_slice(input).ok()?;
    if approval["format"] != "refugium-offline-sitting-3" {
        return None;
    }
    // Fields emitted by the offline-sitting-3 writer, including the optional
    // route marker, receipt states and typed tip confirmation.
    let known = [
        "format",
        "network",
        "height",
        "median_time",
        "clock",
        "names",
        "policy",
        "kits",
        "consents",
        "receipt_states",
        "configuration",
        "plan",
        "owner_heir",
        "tip_source",
        "node_height",
        "node_median_time",
        "typing_confirmed",
    ];
    if approval
        .as_object()?
        .keys()
        .any(|k| !known.contains(&k.as_str()))
    {
        return None;
    }
    let text = approval["plan"].as_str()?.to_owned();
    let item = plan::parse(text.as_bytes()).ok()?;
    (plan::write(&item) == text.as_bytes()).then_some((approval, text))
}

/// A release number such as 0.1.0-alpha.8: too short for a seed string or a key.
fn release(version: &str) -> bool {
    version.len() <= 24
        && version.starts_with(|c: char| c.is_ascii_digit())
        && version
            .bytes()
            .all(|b| b.is_ascii_alphanumeric() || b".-+".contains(&b))
}

fn answers(plan_bytes: &[u8], input: &[u8]) -> Option<String> {
    let submitted = plan::parse(plan_bytes).ok()?;
    let answer = handback::parse(input).ok()?;
    (answer.plan_id == submitted.plan_id
        && answer.network == submitted.network
        && answer.plan_sha256 == sha256(plan_bytes)
        && answer.check_plan_coverage(&submitted).is_ok()
        && release(&answer.made_by_version)
        && handback::write(&answer) == input)
        .then_some(submitted.plan_id)
}

/// `value` is an object with these keys and no other.
fn keys(value: &Value, names: &[&str]) -> Option<()> {
    let object = value.as_object()?;
    (object.len() == names.len() && names.iter().all(|name| object.contains_key(*name)))
        .then_some(())
}

/// `value` is a list, and every entry of it fits.
fn every(value: &Value, fits: impl Fn(&Value) -> Option<()>) -> Option<()> {
    value.as_array()?.iter().try_for_each(fits)
}

fn one_of(value: &Value, words: &[&str]) -> Option<()> {
    words.contains(&value.as_str()?).then_some(())
}

/// A text of at least one character.
fn filled(value: &Value) -> Option<&str> {
    value.as_str().filter(|text| !text.is_empty())
}

fn number(text: &str) -> bool {
    // Seats go up to 255 and roots to 15.
    (1..=3).contains(&text.len()) && text.bytes().all(|b| b.is_ascii_digit())
}

fn hex(text: &str, length: usize) -> bool {
    text.len() == length && text.bytes().all(|b| matches!(b, b'0'..=b'9' | b'a'..=b'f'))
}

fn letter(text: &str) -> bool {
    matches!(text.as_bytes(), [b'A'..=b'Z'])
}

/// The name the wallet gives a set of seed words: never the words.
fn seed_name(text: &str) -> bool {
    text.strip_prefix("seed ").is_some_and(letter)
        || text.strip_prefix("hot ").is_some_and(letter)
        || text.strip_prefix("root ").is_some_and(number)
}

fn card_string(kind: &str, text: &str) -> bool {
    if !text.starts_with(kind)
        || !text[kind.len()..]
            .chars()
            .all(|c| CARD_CHARACTERS.contains(c))
    {
        return false;
    }
    // A kit can hold just one part of a card. Read the string layer
    // without accepting error correction on program-written records.
    match kind {
        "mr1" => mr_codec::codex32::unwrap(text).is_ok(),
        "md1" => md_codec::codex32::unwrap_string(text).is_ok(),
        "mk1" => mk_codec::string_layer::bch::decode_string(text)
            .is_ok_and(|s| s.corrections_applied == 0),
        _ => false,
    }
}

/// A field that holds JSON as text, in the compact form that the wallet writes.
fn compact(value: &Value) -> Option<Value> {
    let text = value.as_str()?;
    let inner: Value = serde_json::from_str(text).ok()?;
    (inner.to_string().as_bytes() == text.as_bytes()).then_some(inner)
}

/// Reuse the writer's origin and extended public key parser.
fn public_key(key: &str, network: &str) -> bool {
    mr_codec::plates::parse_record(1, key).is_ok_and(|record| {
        record.xpub.network
            == if network == "main" {
                bitcoin::NetworkKind::Main
            } else {
                bitcoin::NetworkKind::Test
            }
    })
}

fn seat_record(word: &str, network: &str) -> bool {
    word.strip_prefix('@')
        .and_then(|v| v.split_once('='))
        .is_some_and(|(seat, key)| number(seat) && public_key(key, network))
}

/// The phone check as printed by parentage_step and expanded by the wallet.
/// Older wallets omitted the seat labels on the parent's public records.
fn phone_check(record: &closing::ClosingIn, hot: &handback::Hot) -> Option<()> {
    let mut words = record
        .args
        .strip_prefix(record.cards.as_slice())?
        .iter()
        .map(String::as_str)
        .peekable();
    for word in ["--network", &record.network, "--seeds", "-", "--keys"] {
        if words.next()? != word {
            return None;
        }
    }
    while words
        .peek()
        .is_some_and(|word| public_key(word, &record.network) || seat_record(word, &record.network))
    {
        words.next();
    }
    let child = format!("{}/{}/{}", hot.letter, hot.words, hot.index);
    if words.next()? != "--hot-record" || words.next()? != child || words.next()? != "--hot-key" {
        return None;
    }
    for _ in &hot.keys {
        if !public_key(words.next()?, &record.network) {
            return None;
        }
    }
    if words.next()? != "--hot-parent-passphrase" || !matches!(words.next()?, "yes" | "no") {
        return None;
    }
    if words.peek() == Some(&"--hot-parent-fp") {
        words.next();
        if !hex(words.next()?, 8) {
            return None;
        }
    }
    (words.next()? == "--first-hot-child"
        && words.next()? == hot.letter.to_string()
        && words.next().is_none())
    .then_some(())
}

/// The closing record: the wallet's own, for this plan, this hand-back and these card strings.
fn closing_fits(core: &Value, plan_text: &str, handback_text: &str) -> Option<()> {
    let text = core["closing"].as_str()?;
    let record = closing::parse_i8(text.as_bytes()).ok()?;
    let planned = plan::parse(plan_text.as_bytes()).ok()?;
    let answer = handback::parse(handback_text.as_bytes()).ok()?;
    let cards: Vec<&str> = core["card"]
        .as_array()?
        .iter()
        .filter_map(Value::as_str)
        .collect();
    // Unlike an individual kit item, the closing contains the complete card.
    mr_codec::chunked::decode_strings(&cards, planned.network.parse().ok()?).ok()?;
    match (&planned.hot, &answer.hot) {
        (Some(_), Some(hot)) => phone_check(&record, hot)?,
        _ if !record.args.is_empty() => return None,
        _ => {}
    }
    (closing::write_i8(&record) == text.as_bytes()
        && record.network == planned.network
        && record.plan_id == planned.plan_id
        && record.plan_sha256 == sha256(plan_text.as_bytes())
        && record.handback_sha256 == sha256(handback_text.as_bytes())
        && record.cards == cards
        && record
            .records
            .iter()
            .all(|v| seat_record(v, &planned.network)))
    .then_some(())
}

/// Payload `x` of `y` of a kit payload plan: public card strings and their digest.
fn payload_plan(text: &str, x: usize, y: usize, network: mr_codec::Network) -> Option<()> {
    let mut lines = text.strip_suffix("\nend\n")?.split('\n');
    if lines.next()? != "refugium-kit-payload 1"
        || !hex(lines.next()?.strip_prefix("set ")?, 16)
        || lines.next()? != format!("payload {x} of {y}")
    {
        return None;
    }
    let digest = lines.next()?;
    let count = lines.next()?;
    let mut records = Vec::new();
    // A payload row holds every part of one card, in writer order.
    let mut lines = lines.peekable();
    let mut cards = 0;
    while let Some(line) = lines.next() {
        let (place, kind) = line.strip_prefix("card ")?.split_once(' ')?;
        cards += 1;
        if place != cards.to_string() {
            return None;
        }
        let start = records.len();
        while let Some(string) = lines.peek().and_then(|l| l.strip_prefix("record ")) {
            if !card_string(kind, string) {
                return None;
            }
            records.push(string);
            lines.next();
        }
        let parts = &records[start..];
        match (kind, parts) {
            (_, []) => return None,
            ("mr1", _) => {
                mr_codec::chunked::decode_strings(parts, network).ok()?;
            }
            ("mk1", _) => {
                mk_codec::key_card::decode(parts).ok()?;
            }
            ("md1", [one]) => {
                md_codec::decode_md1_string(one).ok()?;
            }
            ("md1", _) => {
                md_codec::chunk::reassemble(parts).ok()?;
            }
            _ => return None,
        }
    }
    let public = sealed::format_hash(&sealed::public_data_hash(&records, false));
    (!records.is_empty()
        && digest == format!("digest {public}")
        && count == format!("records {}", records.len()))
    .then_some(())
}

/// The kit inventory: `[closing SHA-256, [[kit, label, value]], [payload plan]]`.
fn inventory_fits(
    inventory: &Value,
    closing_sha256: &str,
    network: mr_codec::Network,
) -> Option<()> {
    let [bound, items, plans] = inventory.as_array()?.as_slice() else {
        return None;
    };
    if bound != closing_sha256 || items.as_array()?.is_empty() {
        return None;
    }
    every(items, |item| {
        let [kit, label, value] = item.as_array()?.as_slice() else {
            return None;
        };
        // Kit and label are the wallet's titles: they hold the holders' names.
        filled(kit)?;
        filled(label)?;
        let value = value.as_str()?;
        (seed_name(value)
            || ["mr1", "mk1", "md1"]
                .iter()
                .any(|kind| card_string(kind, value)))
        .then_some(())
    })?;
    let plans = plans.as_array()?;
    plans
        .iter()
        .enumerate()
        .try_for_each(|(i, text)| payload_plan(text.as_str()?, i + 1, plans.len(), network))
}

/// One public value of a holder's kit: a card string, a seat's key, or a line that checks one.
fn holder_value(value: &Value, digest: &str) -> Option<()> {
    let value = value.as_str()?;
    if let Some(check) = value.strip_prefix("--seat-check ") {
        return (!seatcheck::parse(check).ok()?.former).then_some(());
    }
    if value.starts_with(seatkey::PREFIX) {
        let one_line = !value.contains('\n') && seatkey::parse(value).is_ok_and(|l| l.len() == 1);
        // The reader of this line takes any text as the typed seat number.
        let typed = value
            .split_once(" (typed @")
            .is_none_or(|(_, rest)| rest.split_once(", ").is_some_and(|(j, _)| number(j)));
        return (one_line && typed).then_some(());
    }
    let seat_card = value
        .strip_prefix('@')
        .and_then(|rest| rest.split_once('='))
        .is_some_and(|(seat, card)| number(seat) && card_string("mk1", card));
    (seat_card || card_string("mr1", value) || value.strip_prefix("card digest: ") == Some(digest))
        .then_some(())
}

/// The holders' kits: `[closing SHA-256, [[token, role, [value], [seed name]]]]`. A token is one
/// word of letters and digits, as the wallet reads it from a kit's header.
fn holders_fit(holders: &Value, closing_sha256: &str, digest: &str) -> Option<()> {
    let [bound, kits] = holders.as_array()?.as_slice() else {
        return None;
    };
    if bound != closing_sha256 {
        return None;
    }
    every(kits, |kit| {
        let [token, role, values, seeds] = kit.as_array()?.as_slice() else {
            return None;
        };
        let token = filled(token)?;
        if !token.bytes().all(|b| b.is_ascii_alphanumeric()) {
            return None;
        }
        one_of(role, &["creator", "cosigner", "heir", "executor"])?;
        every(values, |value| holder_value(value, digest))?;
        every(seeds, |seed| seed_name(seed.as_str()?).then_some(()))
    })
}

/// What the wallet's finalizer wrote.
fn core_fits(id: &str, plan_text: &str, core: &Value) -> Option<()> {
    keys(
        core,
        &[
            "approval",
            "card",
            "closing",
            "digest",
            "format",
            "handback",
            "holders",
            "inventory",
        ],
    )?;
    let digest = core["digest"].as_str()?;
    if core["approval"] != id || core["format"] != "refugium-offline-result-1" || !hex(digest, 16) {
        return None;
    }
    every(&core["card"], |card| {
        card_string("mr1", card.as_str()?).then_some(())
    })?;
    let handback_text = core["handback"].as_str()?;
    answers(plan_text.as_bytes(), handback_text.as_bytes())?;
    closing_fits(core, plan_text, handback_text)?;
    let bound = sha256(core["closing"].as_str()?.as_bytes());
    inventory_fits(
        &compact(&core["inventory"])?,
        &bound,
        plan::parse(plan_text.as_bytes())
            .ok()?
            .network
            .parse()
            .ok()?,
    )?;
    holders_fit(&compact(&core["holders"])?, &bound, digest)
}

/// The people of the plan, by the ids the plan gives them.
fn persons(plan_text: &str) -> Option<Vec<String>> {
    let planned = plan::parse(plan_text.as_bytes()).ok()?;
    let mut tokens: Vec<&str> = Vec::new();
    tokens.extend(planned.roots.iter().map(|root| root.person.as_str()));
    tokens.extend(planned.keys.iter().map(|key| key.person.as_str()));
    tokens.extend(planned.records.iter().map(|record| record.person.as_str()));
    if let Some(hot) = &planned.hot {
        tokens.push(&hot.holder);
        if let plan::HotParent::Brought { person, .. } = &hot.parent {
            tokens.push(person);
        }
    }
    Some(tokens.into_iter().map(str::to_owned).collect())
}

/// The name that the sitting program gives a person: the approval's, or the id itself.
fn person_name(approval: &Value, token: &str) -> String {
    let plain = token.strip_suffix("-emergency").unwrap_or(token);
    approval["names"][plain]
        .as_str()
        .unwrap_or(token)
        .to_owned()
}

fn seed_fits(seed: &Value, names: &[String]) -> Option<()> {
    let mut expected = vec!["letter", "holder", "origin", "passphrase"];
    if let Some(device) = seed.get("device") {
        one_of(device, &["sitting", "later"])?;
        expected.push("device");
    }
    keys(seed, &expected)?;
    let shown = seed["letter"].as_str()?;
    let origin = seed["origin"].as_str()?;
    let origin_known = ["drawn", "brought", "phone brought"].contains(&origin)
        || origin.strip_prefix("grown root ").is_some_and(number)
        || origin.strip_prefix("phone child of ").is_some_and(letter);
    let holder = seed["holder"].as_str()?;
    one_of(&seed["passphrase"], &["set", "none"])?;
    (origin_known
        && (letter(shown) || shown.strip_prefix("root ").is_some_and(number))
        && names.iter().any(|name| name == holder))
    .then_some(())
}

/// The kind of an inventory item, from its value.
fn kind_of(value: &str) -> &'static str {
    ["seed ", "root ", "hot ", "mr1", "mk1"]
        .iter()
        .zip(["seed", "root", "hot", "mr1", "mk1"])
        .find_map(|(start, kind)| value.starts_with(start).then_some(kind))
        .unwrap_or("md1")
}

/// The receipt's items: the inventory in its order, then what the sitting added itself.
fn items_fit(items: &Value, inventory: &[Value], skip: bool) -> Option<()> {
    let items = items.as_array()?;
    if items.len() < inventory.len() || (skip && items.len() != inventory.len()) {
        return None;
    }
    items.iter().enumerate().try_for_each(|(i, item)| {
        keys(item, &["index", "kit", "label", "kind", "state", "copies"])?;
        let label = item["label"].as_str()?;
        let kind = item["kind"].as_str()?;
        let placed = match inventory.get(i) {
            Some(planned) => {
                item["kit"] == planned[0]
                    && item["label"] == planned[1]
                    && kind == kind_of(planned[2].as_str()?)
            }
            None => {
                let added = match kind {
                    "label" => label
                        .strip_prefix("Root ")
                        .and_then(|rest| rest.strip_suffix(" label plate"))
                        .is_some_and(number),
                    "md1" => label == "Wallet card (md1) (0, 0)",
                    "seed" => label.strip_prefix("SEED ").is_some_and(letter),
                    _ => false,
                };
                added && inventory.iter().any(|planned| planned[0] == item["kit"])
            }
        };
        every(&item["copies"], |copy| {
            keys(copy, &["form"])?;
            one_of(&copy["form"], &["paper", "steel"])
        })?;
        let copies = item["copies"].as_array()?.len();
        let state = match item["state"].as_str()? {
            "skipped-test-network" => skip && copies == 0,
            "printed-not-read-back" => !skip,
            "verified" => !skip && copies > 0,
            _ => false,
        };
        (placed && state && item["index"].as_u64() == Some(i as u64)).then_some(())
    })
}

/// What the sitting program wrote about the sitting.
fn receipt_fits(approval: &Value, plan_text: &str, core: &Value, receipt: &Value) -> Option<()> {
    keys(
        receipt,
        &[
            "format",
            "core_sha256",
            "inventory_sha256",
            "network",
            "test_network_skip",
            "wallet_check",
            "made_by",
            "seeds",
            "items",
            "creator_sheet",
            "bags",
            "seedhammer_cleared",
            "recovery",
        ],
    )?;
    let planned = plan::parse(plan_text.as_bytes()).ok()?;
    let answer = handback::parse(core["handback"].as_str()?.as_bytes()).ok()?;
    let skip = receipt["test_network_skip"].as_bool()?;
    let made_by = format!(
        "mr-sitting {} ({})",
        answer.made_by_version, answer.made_by_commit
    );
    if receipt["format"] != "refugium-sitting-receipt-1"
        || receipt["core_sha256"] != sha256(core.to_string().as_bytes())
        || receipt["inventory_sha256"] != sha256(core["inventory"].as_str()?.as_bytes())
        || receipt["network"] != planned.network.as_str()
        || (skip && planned.network == "main")
        || receipt["wallet_check"] != "passed"
        || receipt["made_by"] != made_by
    {
        return None;
    }
    let names: Vec<String> = persons(plan_text)?
        .iter()
        .map(|token| person_name(approval, token))
        .collect();
    every(&receipt["seeds"], |seed| seed_fits(seed, &names))?;
    let inventory = compact(&core["inventory"])?;
    let inventory = inventory[1].as_array()?;
    let kit = |value: &Value| inventory.iter().any(|item| item[0] == *value).then_some(());
    items_fit(&receipt["items"], inventory, skip)?;
    one_of(&receipt["creator_sheet"], &["verified", "none"])?;
    every(&receipt["bags"], |bag| {
        keys(bag, &["kit", "state"])?;
        kit(&bag["kit"])?;
        one_of(&bag["state"], &["sealed (holder's word)"])
    })?;
    receipt["seedhammer_cleared"].as_bool()?;
    every(&receipt["recovery"], |row| {
        keys(row, &["refuge", "path", "holders", "restorable"])?;
        // The refuge's title and its path are the finalizer's words: they are not in the core.
        filled(&row["refuge"])?;
        filled(&row["path"])?;
        every(&row["holders"], kit)?;
        let restorable = row["restorable"].as_bool()?;
        (!(skip && restorable)).then_some(())
    })
}

/// The wallet's result: exactly `{core, format, receipt}` as the sitting program writes it.
fn result_fits(id: &str, approval: &Value, plan_text: &str, input: &[u8]) -> Option<()> {
    let result: Value = serde_json::from_slice(input).ok()?;
    keys(&result, &["core", "format", "receipt"])?;
    if result["format"] != "refugium-offline-result-2" || result.to_string().as_bytes() != input {
        return None;
    }
    core_fits(id, plan_text, &result["core"])?;
    receipt_fits(approval, plan_text, &result["core"], &result["receipt"])
}

fn inspect(args: &[String], input: &[u8]) -> Option<String> {
    match args {
        [kind, id] if kind == "plan" => {
            let item = plan::parse(input).ok()?;
            if item.plan_id != *id || plan::write(&item) != input {
                return None;
            }
            let temperature = if item.hot.is_some() { "hot" } else { "cold" };
            Some(format!("plan {id} {temperature}"))
        }
        [kind, id, plan_path] if kind == "handback" => {
            let plan_bytes = std::fs::read(plan_path).ok()?;
            if answers(&plan_bytes, input)? != *id {
                return None;
            }
            Some(format!("handback {id}"))
        }
        [kind, id] if kind == "approval" => {
            approved_plan(id, input)?;
            Some(format!("approval {id}"))
        }
        [kind, id, approval_path] if kind == "result" => {
            let (approval, plan_text) = approved_plan(id, &std::fs::read(approval_path).ok()?)?;
            result_fits(id, &approval, &plan_text, input)?;
            Some(format!("result {id}"))
        }
        _ => None,
    }
}

fn main() -> ExitCode {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let mut data = Vec::new();
    if io::stdin().read_to_end(&mut data).is_ok() {
        if let Some(public_metadata) = inspect(&args, &data) {
            println!("{public_metadata}");
            return ExitCode::SUCCESS;
        }
    }
    ExitCode::from(2)
}
