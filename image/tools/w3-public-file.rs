//! Build in the pinned mr-codec source tree. Restrict this program to a nonprivileged user.
use mr_codec::sitting::{handback, plan};
use serde_json::Value;
use sha2::{Digest, Sha256};
use std::io::{self, Read};
use std::process::ExitCode;

/// The largest approval the sitting program reads.
const APPROVAL_LIMIT: usize = 1024 * 1024;

fn sha256(bytes: &[u8]) -> String {
    format!("{:x}", Sha256::digest(bytes))
}

/// The plan's own bytes inside the wallet's approval. An approval is named by its SHA-256.
fn approved_plan(id: &str, input: &[u8]) -> Option<String> {
    if input.len() > APPROVAL_LIMIT || sha256(input) != id {
        return None;
    }
    let approval: Value = serde_json::from_slice(input).ok()?;
    if approval["format"] != "refugium-offline-sitting-3" {
        return None;
    }
    let text = approval["plan"].as_str()?;
    let item = plan::parse(text.as_bytes()).ok()?;
    (plan::write(&item) == text.as_bytes()).then(|| text.to_owned())
}

fn answers(plan_bytes: &[u8], input: &[u8]) -> Option<String> {
    let submitted = plan::parse(plan_bytes).ok()?;
    let answer = handback::parse(input).ok()?;
    (answer.plan_id == submitted.plan_id
        && answer.network == submitted.network
        && answer.plan_sha256 == sha256(plan_bytes)
        && handback::write(&answer) == input)
        .then_some(submitted.plan_id)
}

/// The wallet's result: exactly `{core, format, receipt}` as the sitting program writes it.
fn result_fits(id: &str, plan_text: &str, input: &[u8]) -> Option<()> {
    let result: Value = serde_json::from_slice(input).ok()?;
    let core = &result["core"];
    let fits = result.as_object()?.len() == 3
        && result["format"] == "refugium-offline-result-2"
        && result.to_string().as_bytes() == input
        && core["approval"] == id
        && result["receipt"]["core_sha256"] == sha256(core.to_string().as_bytes());
    if !fits {
        return None;
    }
    answers(plan_text.as_bytes(), core["handback"].as_str()?.as_bytes()).map(|_| ())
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
            let plan_text = approved_plan(id, &std::fs::read(approval_path).ok()?)?;
            result_fits(id, &plan_text, input)?;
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
