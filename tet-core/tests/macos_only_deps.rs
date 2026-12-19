//! macOS-only crates stay macOS-only in tet-core and tet-cli.
//!
//! `security-framework`, `security-framework-sys` and the `core-foundation` crates they pull in exist
//! for the Keychain signer (src/bin/tet-signer.rs, all inside `#[cfg(target_os = "macos")]`). Listed
//! as plain dependencies they were built on every system, and core-foundation 0.10 does not compile on
//! Windows (std::os::unix, libc::PATH_MAX): the windows-latest leg of CI stopped at `tet-cli — build`.
//!
//! Reads `cargo metadata` (the manifests as cargo resolves them, not a grep of Cargo.toml), twice:
//!  1. every direct dependency of tet-core and tet-cli named like a macOS-only crate must carry a
//!     `target` that names macOS;
//!  2. resolved for Windows and for Linux (`--filter-platform`), no macOS-only crate is reachable
//!     from tet-cli or tet-core through normal or build dependencies.
//! The second catches a macOS-only crate arriving through some other plain dependency, which the
//! first cannot see.

use std::collections::{BTreeSet, HashMap};
use std::path::Path;
use std::process::Command;

use serde_json::Value;

const MACOS_ONLY_PREFIXES: [&str; 2] = ["security-framework", "core-foundation"];
const NON_MAC_TARGETS: [&str; 2] = ["x86_64-pc-windows-gnu", "x86_64-unknown-linux-gnu"];
const CHECKED: [&str; 2] = ["tet-core", "tet-cli"];

fn is_macos_only(name: &str) -> bool {
    MACOS_ONLY_PREFIXES.iter().any(|p| name.starts_with(p))
}

fn metadata(extra: &[&str]) -> Value {
    let cargo = std::env::var("CARGO").unwrap_or_else(|_| "cargo".into());
    let manifest = Path::new(env!("CARGO_MANIFEST_DIR")).join("..").join("Cargo.toml");
    let out = Command::new(cargo)
        .args(["metadata", "--format-version", "1", "--locked", "--manifest-path"])
        .arg(&manifest)
        .args(extra)
        .output()
        .expect("cargo metadata runs");
    assert!(
        out.status.success(),
        "cargo metadata {extra:?} failed: {}",
        String::from_utf8_lossy(&out.stderr)
    );
    serde_json::from_slice(&out.stdout).expect("cargo metadata prints JSON")
}

/// Direct dependencies of `pkg` named like a macOS-only crate that are NOT limited to macOS.
fn unguarded_direct_deps(meta: &Value, pkg: &str) -> Vec<String> {
    let p = meta["packages"]
        .as_array()
        .unwrap()
        .iter()
        .find(|p| p["name"] == pkg && p["source"].is_null())
        .unwrap_or_else(|| panic!("{pkg} is a workspace member"));
    p["dependencies"]
        .as_array()
        .unwrap()
        .iter()
        .filter(|d| is_macos_only(d["name"].as_str().unwrap()))
        .filter(|d| {
            // Exactly macOS: `cfg(any(windows, target_os = "macos"))` names macOS too and is wrong.
            d["target"].as_str() != Some("cfg(target_os = \"macos\")")
        })
        .map(|d| format!("{} (target: {})", d["name"], d["target"]))
        .collect()
}

/// Names of every macOS-only crate reachable from `pkg` through normal and build edges.
fn reachable_macos_only(meta: &Value, pkg: &str) -> BTreeSet<String> {
    let resolve = &meta["resolve"];
    let nodes: HashMap<&str, &Value> = resolve["nodes"]
        .as_array()
        .unwrap()
        .iter()
        .map(|n| (n["id"].as_str().unwrap(), n))
        .collect();
    let names: HashMap<&str, &str> = meta["packages"]
        .as_array()
        .unwrap()
        .iter()
        .map(|p| (p["id"].as_str().unwrap(), p["name"].as_str().unwrap()))
        .collect();
    let root = meta["packages"]
        .as_array()
        .unwrap()
        .iter()
        .find(|p| p["name"] == pkg && p["source"].is_null())
        .unwrap()["id"]
        .as_str()
        .unwrap();
    let mut seen = BTreeSet::new();
    let mut stack = vec![root];
    let mut found = BTreeSet::new();
    while let Some(id) = stack.pop() {
        if !seen.insert(id) {
            continue;
        }
        if is_macos_only(names[id]) {
            found.insert(names[id].to_string());
        }
        for dep in nodes[id]["deps"].as_array().unwrap() {
            let not_dev_only = dep["dep_kinds"]
                .as_array()
                .unwrap()
                .iter()
                .any(|k| k["kind"].as_str() != Some("dev"));
            if not_dev_only {
                stack.push(dep["pkg"].as_str().unwrap());
            }
        }
    }
    found
}

#[test]
fn macos_only_crates_are_direct_dependencies_only_under_a_macos_target() {
    let meta = metadata(&["--no-deps"]);
    for pkg in CHECKED {
        let bad = unguarded_direct_deps(&meta, pkg);
        assert!(
            bad.is_empty(),
            "{pkg} lists a macOS-only crate outside [target.'cfg(target_os = \"macos\")'.dependencies]: {bad:?}"
        );
    }
}

#[test]
fn no_macos_only_crate_is_reachable_on_windows_or_linux() {
    for target in NON_MAC_TARGETS {
        let meta = metadata(&["--filter-platform", target]);
        for pkg in CHECKED {
            let found = reachable_macos_only(&meta, pkg);
            assert!(
                found.is_empty(),
                "{pkg} resolved for {target} reaches macOS-only crates: {found:?}"
            );
        }
    }
}

/// The detector itself: resolved for macOS, tet-core does reach security-framework and
/// core-foundation. Without this, a detector that never matches would pass the two tests above.
#[test]
fn detector_finds_them_when_resolved_for_macos() {
    let meta = metadata(&["--filter-platform", "aarch64-apple-darwin"]);
    let found = reachable_macos_only(&meta, "tet-core");
    assert!(found.contains("security-framework"), "{found:?}");
    assert!(found.iter().any(|n| n.starts_with("core-foundation")), "{found:?}");
}
