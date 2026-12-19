use anyhow::{Context as _, Result};
use base64::Engine as _;
use clap::{Parser, Subcommand};
use ed25519_dalek::Signer as _;
use reqwest::StatusCode;
use sha2::Digest as _;
#[cfg(feature = "zk")]
use std::path::Path;
use std::time::Duration;

const STEVEMON_F64: f64 = 1_000_000.0;

fn url_join(base: &str, path: &str) -> String {
    format!(
        "{}/{}",
        base.trim_end_matches('/'),
        path.trim_start_matches('/')
    )
}

fn red_bold() -> &'static str {
    "\x1b[1;31m"
}
fn green_bold() -> &'static str {
    "\x1b[1;32m"
}
fn reset() -> &'static str {
    "\x1b[0m"
}

async fn http_text_or_error(r: reqwest::Response) -> Result<(StatusCode, String)> {
    let status = r.status();
    let body = r.text().await.unwrap_or_default();
    Ok((status, body))
}

async fn fetch_next_nonce(http: &reqwest::Client, base: &str, wallet_id: &str) -> Result<u64> {
    let url = url_join(base, format!("/wallet/nonce/{wallet_id}").as_str());
    let r = http
        .get(url.clone())
        .send()
        .await
        .with_context(|| format!("failed to GET {url}"))?;
    let (status, body) = http_text_or_error(r).await?;
    if !status.is_success() {
        anyhow::bail!("nonce lookup HTTP {}: {}", status.as_u16(), body.trim());
    }
    let v: serde_json::Value = serde_json::from_str(&body)
        .with_context(|| format!("invalid nonce JSON: {}", body.trim()))?;
    Ok(v.get("next_nonce").and_then(|x| x.as_u64()).unwrap_or(1))
}

async fn print_ledger_state(http: &reqwest::Client, base: &str) -> Result<()> {
    let url = url_join(base, "/ledger/state");
    let r = http
        .get(url.clone())
        .send()
        .await
        .with_context(|| format!("failed to GET {url}"))?;
    let (status, body) = http_text_or_error(r).await?;
    if !status.is_success() {
        anyhow::bail!("node status HTTP {}: {}", status.as_u16(), body.trim());
    }
    let v: serde_json::Value = serde_json::from_str(&body)
        .with_context(|| format!("invalid JSON from {url}: {}", body.trim()))?;
    let bh = v.get("block_height").and_then(|x| x.as_u64()).unwrap_or(0);
    let mp = v.get("mempool_len").and_then(|x| x.as_u64()).unwrap_or(0);
    let sr = v.get("state_root").and_then(|x| x.as_str()).unwrap_or("");

    println!("Node: {}", base);
    println!("Block Height: {}", bh);
    println!("Mempool: {} pending", mp);
    println!("State Root: {}", sr);
    Ok(())
}

async fn admin_mine_and_print_status(http: &reqwest::Client, base: &str) -> Result<()> {
    let api_key = std::env::var("TET_ADMIN_API_KEY")
        .ok()
        .map(|s| s.trim().to_string())
        .filter(|s| !s.is_empty())
        .context("TET_ADMIN_API_KEY is not set (required for mining)")?;

    let url = url_join(base, "/ledger/mine");
    let r = http
        .post(url.clone())
        .header(reqwest::header::AUTHORIZATION, format!("Bearer {api_key}"))
        .send()
        .await
        .with_context(|| format!("failed to POST {url}"))?;
    let (status, body) = http_text_or_error(r).await?;
    if !status.is_success() {
        anyhow::bail!("mine HTTP {}: {}", status.as_u16(), body.trim());
    }
    let v: serde_json::Value = serde_json::from_str(&body)
        .with_context(|| format!("invalid JSON from {url}: {}", body.trim()))?;
    let mined = v.get("mined").and_then(|x| x.as_bool()).unwrap_or(false);
    let bh = v.get("block_height").and_then(|x| x.as_u64()).unwrap_or(0);
    let tx_count = v.get("tx_count").and_then(|x| x.as_u64()).unwrap_or(0);
    let state_root = v.get("state_root").and_then(|x| x.as_str()).unwrap_or("");

    if mined {
        println!("{}Block mined.{}", green_bold(), reset());
        println!("block_height: {}", bh);
        println!("tx_count: {}", tx_count);
        println!("state_root: {}", state_root);
    } else {
        println!("Mine completed. block_height={bh} tx_count={tx_count}");
    }

    println!();
    println!("--- node status (post-mine) ---");
    print_ledger_state(http, base).await?;
    Ok(())
}

#[derive(Debug, Parser)]
#[command(name = "tet", version, about = "TET developer CLI (tet-cli)")]
struct Cli {
    /// Target node base URL (REST).
    #[arg(long, default_value = "http://localhost:8010", global = true)]
    node_url: String,

    #[command(subcommand)]
    command: Command,
}

#[derive(Debug, Subcommand)]
enum Command {
    Keys {
        #[command(subcommand)]
        action: KeysAction,
    },
    Node {
        #[command(subcommand)]
        action: NodeAction,
    },
    Tx {
        #[command(subcommand)]
        action: TxAction,
    },
    Zk {
        #[command(subcommand)]
        action: ZkAction,
    },
    Admin {
        #[command(subcommand)]
        action: AdminAction,
    },
    Faucet {
        #[command(subcommand)]
        action: FaucetAction,
    },
    /// Agent identity: sign and verify arbitrary bytes with a TET hybrid key.
    Agent {
        #[command(subcommand)]
        action: AgentAction,
    },
}

#[derive(Debug, Subcommand)]
enum AgentAction {
    /// Hybrid-sign a file and write a detached `<file>.sig.json` envelope.
    ///
    /// The signed bytes are NOT the file's bytes: they are the agent pre-image, which binds the
    /// chain and the payload type as length-prefixed fields (see docs/AGENT_IDENTITY.md). A generic
    /// signer without that binding is a signing oracle, so there is no way to ask this command for a
    /// bare signature over raw bytes.
    Sign {
        /// File to sign. `-` reads stdin.
        #[arg(long = "in")]
        input: String,
        /// Label bound into the signature, e.g. `text/plain`.
        #[arg(long, default_value = "application/octet-stream")]
        payload_type: String,
        /// Where to write the envelope. Defaults to `<in>.sig.json`.
        #[arg(long)]
        out: Option<String>,
        /// 12/24-word phrase. Prefer the `TET_MNEMONIC` environment variable: an argument is
        /// visible in shell history and to every other process on the machine via `ps`.
        #[arg(long)]
        mnemonic: Option<String>,
    },
    /// Verify a detached envelope, and optionally that a file on disk is what it signed.
    Verify {
        /// The `.sig.json` envelope.
        #[arg(long)]
        sig: String,
        /// If given, also require the envelope's payload to equal this file's bytes.
        #[arg(long)]
        payload: Option<String>,
    },
}

#[derive(Debug, Subcommand)]
enum KeysAction {
    /// Placeholder: key management commands will live here.
    Dummy,
    /// Generate a new mnemonic + wallet address (non-custodial).
    Generate {
        /// Mnemonic word count (12 or 24).
        #[arg(long, default_value_t = 24)]
        words: u16,
    },
}

#[derive(Debug, Subcommand)]
enum NodeAction {
    /// Fetch node ledger state (height, mempool, state root).
    Status,
}

#[derive(Debug, Subcommand)]
enum TxAction {
    /// Send a signed transfer transaction.
    Send {
        to_address: String,
        amount_tet: f64,
        /// Mnemonic phrase (12/24 words). Wrap in quotes.
        #[arg(long)]
        mnemonic: String,
        /// Transfer fee in basis points. Consensus accepts only
        /// [`fees::TRANSFER_FEE_BPS_MIN`, `MAX`] = [100, 1000]; the old default of 0
        /// built a tx that passed signature verification, entered the mempool, and
        /// was then rejected at mining time with "fee_bps 0 outside accepted range",
        /// so no `tx send` with default flags could ever settle.
        #[arg(long, default_value_t = tet_core::fees::TRANSFER_FEE_BPS_DEFAULT)]
        fee_bps: u64,

        /// Auto-mine a block after this tx is accepted (God Mode).
        #[arg(long)]
        mine: bool,
    },
}

/// What a build without the `zk` feature says for every `zk` subcommand, on stderr, and nothing else.
///
/// Such a build has no RISC Zero crate in it (that is what lets it build where the `methods` build
/// script cannot link), so it cannot check a receipt at all. It must not look as if it did: no
/// success, no request to a node, and no dev mock path, so a `MOCKJ1:` or `MOCKZC1:` file gets this
/// same sentence. The sentence and the code are pinned by tet-cli/scripts/test_no_zk_refusal.py.
#[cfg(not(feature = "zk"))]
const NO_ZK_SENTENCE: &str = "tet-cli: this build has no zero-knowledge support (built without the `zk` feature); no `zk` subcommand can run.";

/// The exit code of that refusal, used for nothing else: 1 is any other failure (an error, a failed
/// `agent verify`), 2 is a usage error from the argument parser.
#[cfg(not(feature = "zk"))]
const NO_ZK_EXIT_CODE: i32 = 3;

#[cfg(not(feature = "zk"))]
fn refuse_zk_without_support() -> ! {
    eprintln!("{NO_ZK_SENTENCE}");
    std::process::exit(NO_ZK_EXIT_CODE)
}

// Parsed the same in both builds, so the same command line is refused rather than called a usage
// error; a build without `zk` never reads the fields.
#[cfg_attr(not(feature = "zk"), allow(dead_code))]
#[derive(Debug, Subcommand)]
enum ZkAction {
    /// Placeholder: ZK proof helpers will live here.
    Dummy,
    /// Verify a RISC Zero receipt and enqueue into mempool.
    Verify {
        receipt_path: String,
        /// EnterpriseInference tx hash (64 hex). Links proof to an AI workload task for settlement.
        #[arg(long, default_value = "")]
        task_id: String,
        /// Auto-mine a block after this proof is accepted (God Mode).
        #[arg(long)]
        mine: bool,
    },
}

#[derive(Debug, Subcommand)]
enum AdminAction {
    /// Mine a block from the mempool (admin-only).
    Mine,
}

#[derive(Debug, Subcommand)]
enum FaucetAction {
    /// Claim the one-time welcome airdrop (1,000 TET) for your own wallet.
    ///
    /// Public and self-serve: no admin token. The claim is a hybrid-signed
    /// `TxV1::InitialAirdrop` submitted to `POST /ledger/initial_airdrop/claim`,
    /// which verifies the signature, enqueues into the mempool and gossips it,
    /// so the credit is applied by every node at block-apply rather than written
    /// directly on whichever node served the request.
    ///
    /// One claim per wallet, network-wide cap 10,000 recipients.
    Claim {
        /// Mnemonic phrase (12/24 words) of the wallet to fund. Wrap in quotes.
        #[arg(long)]
        mnemonic: String,

        /// Mine a block immediately so the credit lands without waiting for the
        /// auto-miner (dev convenience; needs TET_ADMIN_API_KEY).
        #[arg(long)]
        mine: bool,
    },
}

#[tokio::main]
async fn main() -> Result<()> {
    let cli = Cli::parse();

    // Before anything else is built or read: no HTTP client, no receipt file, no key.
    #[cfg(not(feature = "zk"))]
    if matches!(cli.command, Command::Zk { .. }) {
        refuse_zk_without_support();
    }

    // Touch tet-core types to ensure path dependency is wired.
    let _type_smoke: Option<tet_core::protocol::SignedTxEnvelopeV1> = None;

    let http = reqwest::Client::builder()
        .timeout(Duration::from_secs(20))
        .build()
        .context("failed to build HTTP client")?;

    match cli.command {
        Command::Keys { action } => match action {
            KeysAction::Generate { words } => {
                let wi = tet_core::wallet::generate_new_wallet(words)?;
                let mnemonic = wi.mnemonic_12.as_deref().unwrap_or("<missing mnemonic>");

                println!();
                println!("==================== TET WALLET GENERATED ====================");
                println!("Public Address (ed25519 vk, hex):");
                println!("{}", wi.address_hex);
                println!();
                println!("ML-DSA Public Key (base64):");
                println!("{}", wi.dilithium_pubkey_b64);
                println!();
                println!("Mnemonic (DO NOT SHARE):");
                println!(
                    "{}NEVER SHARE THIS MNEMONIC. ANYONE WITH IT CAN STEAL YOUR FUNDS.{}",
                    red_bold(),
                    reset()
                );
                println!("{}", mnemonic);
                println!("==============================================================");
                println!();
            }
            other => {
                println!(
                    "Executing command... node_url={} action={:?}",
                    cli.node_url, other
                );
            }
        },
        Command::Node { action } => match action {
            NodeAction::Status => {
                let base = cli.node_url.trim_end_matches('/');

                let url = url_join(base, "/ledger/state");
                let r = http
                    .get(url.clone())
                    .send()
                    .await
                    .with_context(|| format!("failed to GET {url}"))?;
                let (status, body) = http_text_or_error(r).await?;

                if status == StatusCode::NOT_FOUND {
                    let url2 = url_join(base, "/network/stats");
                    let r2 = http
                        .get(url2.clone())
                        .send()
                        .await
                        .with_context(|| format!("failed to GET {url2}"))?;
                    let (s2, b2) = http_text_or_error(r2).await?;
                    if !s2.is_success() {
                        anyhow::bail!(
                            "node status: /ledger/state returned 404; /network/stats HTTP {}: {}",
                            s2.as_u16(),
                            b2.trim()
                        );
                    }
                    let v2: serde_json::Value = serde_json::from_str(&b2)
                        .with_context(|| format!("invalid JSON from {url2}: {}", b2.trim()))?;
                    let consensus_h = v2
                        .get("consensus_block_height")
                        .and_then(|x| x.as_u64())
                        .unwrap_or(0);
                    let active_workers = v2
                        .get("active_worker_nodes")
                        .and_then(|x| x.as_u64())
                        .unwrap_or(0);
                    let total_supply_micro = v2
                        .get("total_supply_micro")
                        .and_then(|x| x.as_u64())
                        .unwrap_or(0);

                    println!("Node: {}", base);
                    println!("Consensus Block Height: {}", consensus_h);
                    println!("Active Workers: {}", active_workers);
                    println!("Total Supply (micro-TET): {}", total_supply_micro);
                    println!(
                        "{}Note:{} /ledger/state not available on this node; State Root / mempool size not reported.",
                        red_bold(),
                        reset()
                    );
                    return Ok(());
                }

                if !status.is_success() {
                    anyhow::bail!("node status HTTP {}: {}", status.as_u16(), body.trim());
                }
                let v: serde_json::Value = serde_json::from_str(&body)
                    .with_context(|| format!("invalid JSON from {url}: {}", body.trim()))?;
                let bh = v.get("block_height").and_then(|x| x.as_u64()).unwrap_or(0);
                let mp = v.get("mempool_len").and_then(|x| x.as_u64()).unwrap_or(0);
                let sr = v.get("state_root").and_then(|x| x.as_str()).unwrap_or("");

                println!("Node: {}", base);
                println!("Block Height: {}", bh);
                println!("Mempool: {} pending", mp);
                println!("State Root: {}", sr);
            }
        },
        Command::Tx { action } => {
            match action {
                TxAction::Send {
                    to_address,
                    amount_tet,
                    mnemonic,
                    fee_bps,
                    mine,
                } => {
                    if !amount_tet.is_finite() || amount_tet <= 0.0 {
                        anyhow::bail!("amount must be a positive number (TET)");
                    }
                    // Fail here rather than let the node accept the tx into the mempool and
                    // silently drop it at mining time.
                    if !(tet_core::fees::TRANSFER_FEE_BPS_MIN
                        ..=tet_core::fees::TRANSFER_FEE_BPS_MAX)
                        .contains(&fee_bps)
                    {
                        anyhow::bail!(
                            "fee_bps {fee_bps} outside the range consensus accepts [{}, {}]",
                            tet_core::fees::TRANSFER_FEE_BPS_MIN,
                            tet_core::fees::TRANSFER_FEE_BPS_MAX
                        );
                    }
                    let amount_micro = (amount_tet * STEVEMON_F64).round().max(0.0) as u64;
                    if amount_micro == 0 {
                        anyhow::bail!("amount too small (rounded to 0 micro-TET)");
                    }

                    let wi = tet_core::wallet::recover_from_mnemonic_12(mnemonic.trim())
                        .context("invalid mnemonic")?;
                    let from_wallet = wi.address_hex;
                    let base = cli.node_url.trim_end_matches('/');
                    let next_nonce = fetch_next_nonce(&http, base, &from_wallet)
                        .await
                        .unwrap_or(1);

                    // Build tx.
                    let tx = tet_core::protocol::TxV1::Transfer {
                        from_wallet: from_wallet.clone(),
                        to_wallet: to_address.trim().to_ascii_lowercase(),
                        amount_micro,
                        fee_bps,
                    };
                    // Canonical hybrid preimage:
                    //   `tet tx v1|chain_id=..|genesis_hash=..|mldsa=<pk>|tx=<canonical-json>`
                    // This used to sign bare `serde_json::to_vec(&tx)`, which carries no chain_id
                    // or genesis_hash binding. `verify_envelope_v1` accepts that form ONLY through
                    // its non-mainnet fallback, so `tx send` worked against a dev node and would
                    // have failed against mainnet with "invalid signature or missing
                    // chain_id/genesis_hash binding". The UI has always signed the canonical form
                    // (ui/app/lib/transfer.ts:130); the CLI now matches it.
                    //
                    // chain_id and genesis_hash come from THIS process's env, so TET_CHAIN_ID,
                    // TET_TREASURY_ADDRESS and TET_GENESIS_FOUNDER_WALLET_ID must match the node.
                    let mldsa_kp = tet_core::wallet::mldsa_keypair_from_mnemonic(mnemonic.trim())
                        .context("failed to derive ML-DSA keypair")?;
                    let tx_bytes =
                        tet_core::wallet::tx_v1_auth_message_bytes(&tx, &wi.dilithium_pubkey_b64)
                            .map_err(anyhow::Error::msg)
                            .context("failed to build the hybrid auth message")?;

                    // Sign (Ed25519: base64 sig over the canonical preimage).
                    let sk = tet_core::wallet::ed25519_signing_key_from_mnemonic(mnemonic.trim())
                        .context("failed to derive ed25519 signing key")?;
                    let ed_sig = sk.sign(&tx_bytes);
                    let ed_sig_b64 =
                        base64::engine::general_purpose::STANDARD.encode(ed_sig.to_bytes());

                    // Sign (ML-DSA: deterministic base64 sig over the same bytes).
                    let mldsa_sig_bytes =
                        tet_core::wallet::mldsa_sign_deterministic(&mldsa_kp, &tx_bytes)
                            .context("ML-DSA signing failed")?;
                    let mldsa_sig_b64 =
                        base64::engine::general_purpose::STANDARD.encode(mldsa_sig_bytes);

                    let env = tet_core::protocol::SignedTxEnvelopeV1 {
                        v: 1,
                        tx,
                        sig: tet_core::protocol::HybridSigV1 {
                            ed25519_pubkey_hex: from_wallet.clone(),
                            ed25519_sig_b64: ed_sig_b64,
                            mldsa_pubkey_b64: wi.dilithium_pubkey_b64,
                            mldsa_sig_b64,
                        },
                        // In non-strict/dev mode, attestation is not required.
                        attestation: tet_core::protocol::AttestationV1 {
                            platform: String::new(),
                            report_b64: String::new(),
                        },
                    };

                    let txid = format!("0x{}", hex::encode(sha2::Sha256::digest(&tx_bytes)));
                    let url = url_join(base, "/ledger/transfer");
                    let r = http
                        .post(url.clone())
                        .json(&env)
                        .send()
                        .await
                        .with_context(|| format!("failed to POST {url}"))?;
                    let status = r.status();
                    let body = r.text().await.unwrap_or_default();

                    if status == StatusCode::ACCEPTED {
                        println!("{}Transaction sent to mempool.{}", green_bold(), reset());
                        println!("txid: {}", txid);
                        println!("from: {}", from_wallet);
                        println!("to:   {}", to_address.trim());
                        println!("amount_tet: {}", amount_tet);
                        println!("next_nonce (auto): {}", next_nonce);
                        if !body.trim().is_empty() {
                            println!("node_response: {}", body.trim());
                        }

                        if mine {
                            println!();
                            println!("--- auto mine (God Mode) ---");
                            admin_mine_and_print_status(&http, base).await?;
                        }
                    } else if status.is_success() {
                        // Unexpected success code but not 202.
                        println!(
                            "{}Transaction submitted (HTTP {}).{}",
                            green_bold(),
                            status.as_u16(),
                            reset()
                        );
                        println!("txid: {}", txid);
                        println!("node_response: {}", body.trim());
                    } else {
                        anyhow::bail!(
                            "transfer HTTP {}: {}{}",
                            status.as_u16(),
                            body.trim(),
                            if status == StatusCode::UNAUTHORIZED {
                                "\n  hint: 401 usually means this CLI's TET_CHAIN_ID / \
TET_TREASURY_ADDRESS / TET_GENESIS_FOUNDER_WALLET_ID do not match the node's."
                            } else {
                                ""
                            }
                        );
                    }
                }
            }
        }
        #[cfg(not(feature = "zk"))]
        Command::Zk { .. } => refuse_zk_without_support(),
        #[cfg(feature = "zk")]
        Command::Zk { action } => {
            match action {
                ZkAction::Verify {
                    receipt_path,
                    task_id,
                    mine,
                } => {
                    let base = cli.node_url.trim_end_matches('/');
                    let p = Path::new(receipt_path.trim());
                    let bytes = std::fs::read(p)
                        .with_context(|| format!("failed to read receipt file: {}", p.display()))?;

                    // Support dev-mode mock receipts by passing through UTF-8 starting with "MOCKJ1:".
                    let receipt_b64 = match std::str::from_utf8(&bytes) {
                        Ok(s) if s.trim_start().starts_with("MOCKJ1:") => s.trim().to_string(),
                        _ => base64::engine::general_purpose::STANDARD.encode(&bytes),
                    };

                    // Journal is best-effort; empty is allowed (server only attempts parse).
                    let journal_b64 = base64::engine::general_purpose::STANDARD.encode([]);
                    let image_id = methods::NEXUS_GUEST_ID;

                    // Create a signed envelope so tet-core accepts it (non-strict/dev: empty attestation ok).
                    let wi = tet_core::wallet::generate_new_wallet(12)?;
                    let mnemonic = wi.mnemonic_12.clone().unwrap_or_default();

                    let tx = tet_core::protocol::TxV1::VerifyZkProof {
                        task_id: task_id.trim().to_string(),
                        image_id,
                        journal_b64,
                        receipt_b64,
                    };
                    // Canonical, chain-bound preimage -- the only form verify_envelope_v1
                    // accepts since the dev fallback was removed.
                    let tx_bytes =
                        tet_core::wallet::tx_v1_auth_message_bytes(&tx, &wi.dilithium_pubkey_b64)
                            .map_err(anyhow::Error::msg)
                            .context("failed to build the hybrid auth message")?;

                    let sk = tet_core::wallet::ed25519_signing_key_from_mnemonic(mnemonic.trim())
                        .context("failed to derive ed25519 signing key")?;
                    let ed_sig = sk.sign(&tx_bytes);
                    let ed_sig_b64 =
                        base64::engine::general_purpose::STANDARD.encode(ed_sig.to_bytes());

                    let mldsa_kp = tet_core::wallet::mldsa_keypair_from_mnemonic(mnemonic.trim())
                        .context("failed to derive ML-DSA keypair")?;
                    let mldsa_sig_bytes =
                        tet_core::wallet::mldsa_sign_deterministic(&mldsa_kp, &tx_bytes)
                            .context("ML-DSA signing failed")?;
                    let mldsa_sig_b64 =
                        base64::engine::general_purpose::STANDARD.encode(mldsa_sig_bytes);

                    let env = tet_core::protocol::SignedTxEnvelopeV1 {
                        v: 1,
                        tx,
                        sig: tet_core::protocol::HybridSigV1 {
                            ed25519_pubkey_hex: wi.address_hex,
                            ed25519_sig_b64: ed_sig_b64,
                            mldsa_pubkey_b64: wi.dilithium_pubkey_b64,
                            mldsa_sig_b64,
                        },
                        attestation: tet_core::protocol::AttestationV1 {
                            platform: String::new(),
                            report_b64: String::new(),
                        },
                    };

                    let url = url_join(base, "/ledger/zk_verify");
                    let r = http
                        .post(url.clone())
                        .json(&env)
                        .send()
                        .await
                        .with_context(|| format!("failed to POST {url}"))?;
                    let (status, body) = http_text_or_error(r).await?;
                    if status == StatusCode::ACCEPTED {
                        println!(
                            "{}ZK Proof verified and added to mempool.{}",
                            green_bold(),
                            reset()
                        );
                        if !body.trim().is_empty() {
                            println!("node_response: {}", body.trim());
                        }
                        if mine {
                            println!();
                            println!("--- auto mine (God Mode) ---");
                            admin_mine_and_print_status(&http, base).await?;
                        }
                    } else if status.is_success() {
                        println!(
                            "{}ZK Proof submitted (HTTP {}).{}",
                            green_bold(),
                            status.as_u16(),
                            reset()
                        );
                        println!("node_response: {}", body.trim());
                    } else {
                        anyhow::bail!("zk verify HTTP {}: {}", status.as_u16(), body.trim());
                    }
                }
                other => {
                    println!(
                        "Executing command... node_url={} action={:?}",
                        cli.node_url, other
                    );
                }
            }
        }
        Command::Faucet { action } => match action {
            FaucetAction::Claim { mnemonic, mine } => {
                let wi = tet_core::wallet::recover_from_mnemonic_12(mnemonic.trim())
                    .context("invalid mnemonic")?;
                let wallet_id = wi.address_hex.clone();
                let base = cli.node_url.trim_end_matches('/');

                let tx = tet_core::protocol::TxV1::InitialAirdrop {
                    wallet_id: wallet_id.clone(),
                };

                // Canonical hybrid preimage, NOT `serde_json::to_vec(&tx)`. It binds the
                // signature to chain_id + genesis_hash, which is what `verify_envelope_v1`
                // requires on mainnet; the bare-JSON form is only accepted by the dev
                // fallback. Both are read from this process's env, so TET_CHAIN_ID,
                // TET_TREASURY_ADDRESS and TET_GENESIS_FOUNDER_WALLET_ID must match the
                // node or the node computes a different preimage and returns 401.
                let auth_bytes =
                    tet_core::wallet::tx_v1_auth_message_bytes(&tx, &wi.dilithium_pubkey_b64)
                        .map_err(anyhow::Error::msg)
                        .context("failed to build the hybrid auth message")?;

                let sk = tet_core::wallet::ed25519_signing_key_from_mnemonic(mnemonic.trim())
                    .context("failed to derive ed25519 signing key")?;
                let ed_sig_b64 =
                    base64::engine::general_purpose::STANDARD.encode(sk.sign(&auth_bytes).to_bytes());

                let mldsa_kp = tet_core::wallet::mldsa_keypair_from_mnemonic(mnemonic.trim())
                    .context("failed to derive ML-DSA keypair")?;
                let mldsa_sig_b64 = base64::engine::general_purpose::STANDARD.encode(
                    tet_core::wallet::mldsa_sign_deterministic(&mldsa_kp, &auth_bytes)
                        .context("ML-DSA signing failed")?,
                );

                let env = tet_core::protocol::SignedTxEnvelopeV1 {
                    v: 1,
                    tx,
                    sig: tet_core::protocol::HybridSigV1 {
                        // The node rejects the claim unless the signer equals wallet_id.
                        ed25519_pubkey_hex: wallet_id.clone(),
                        ed25519_sig_b64: ed_sig_b64,
                        mldsa_pubkey_b64: wi.dilithium_pubkey_b64.clone(),
                        mldsa_sig_b64,
                    },
                    attestation: tet_core::protocol::AttestationV1 {
                        platform: String::new(),
                        report_b64: String::new(),
                    },
                };

                let url = url_join(base, "/ledger/initial_airdrop/claim");
                let r = http
                    .post(url.clone())
                    .json(&env)
                    .send()
                    .await
                    .with_context(|| format!("failed to POST {url}"))?;
                let status = r.status();
                let body = r.text().await.unwrap_or_default();

                if status == StatusCode::ACCEPTED {
                    println!("{}Welcome airdrop claimed.{}", green_bold(), reset());
                    println!("wallet: {wallet_id}");
                    println!("status: pending — credited when the next block is mined");
                    println!("node_response: {}", body.trim());
                    if mine {
                        println!();
                        println!("--- auto mine ---");
                        admin_mine_and_print_status(&http, base).await?;
                    }
                } else if status.is_success() {
                    // 200 is the idempotent "already_claimed" answer, not a failure.
                    println!("{}Claim accepted (HTTP {}).{}", green_bold(), status.as_u16(), reset());
                    println!("wallet: {wallet_id}");
                    println!("node_response: {}", body.trim());
                } else {
                    anyhow::bail!(
                        "airdrop claim HTTP {}: {}{}",
                        status.as_u16(),
                        body.trim(),
                        if status == StatusCode::UNAUTHORIZED {
                            "\n  hint: 401 usually means this CLI's TET_CHAIN_ID / \
TET_TREASURY_ADDRESS / TET_GENESIS_FOUNDER_WALLET_ID do not match the node's."
                        } else {
                            ""
                        }
                    );
                }
            }
        },
        Command::Agent { action } => match action {
            AgentAction::Sign {
                input,
                payload_type,
                out,
                mnemonic,
            } => {
                let payload = if input == "-" {
                    use std::io::Read as _;
                    let mut buf = Vec::new();
                    std::io::stdin()
                        .read_to_end(&mut buf)
                        .context("failed to read stdin")?;
                    buf
                } else {
                    std::fs::read(&input).with_context(|| format!("failed to read {input}"))?
                };

                let phrase = match mnemonic {
                    Some(m) => {
                        eprintln!(
                            "{}warning:{} --mnemonic is visible in shell history and in `ps`; prefer TET_MNEMONIC",
                            red_bold(),
                            reset()
                        );
                        m
                    }
                    None => std::env::var("TET_MNEMONIC").context(
                        "no mnemonic: pass --mnemonic or set TET_MNEMONIC",
                    )?,
                };

                let envelope = tet_core::agent::sign_agent_payload_envelope(
                    phrase.trim(),
                    &payload_type,
                    &payload,
                )
                .map_err(|e| anyhow::anyhow!("signing failed: {e}"))?;

                let out_path = out.unwrap_or_else(|| {
                    if input == "-" {
                        "payload.sig.json".to_string()
                    } else {
                        format!("{input}.sig.json")
                    }
                });
                let json = serde_json::to_string_pretty(&envelope)?;
                std::fs::write(&out_path, format!("{json}\n"))
                    .with_context(|| format!("failed to write {out_path}"))?;

                println!("signed {} bytes as {payload_type}", payload.len());
                println!("chain      : {}", tet_core::genesis::chain_id_from_env());
                for sig in &envelope.signatures {
                    println!("keyid      : {}", sig.keyid);
                }
                println!("envelope   : {out_path}");
            }
            AgentAction::Verify { sig, payload } => {
                let raw = std::fs::read_to_string(&sig)
                    .with_context(|| format!("failed to read {sig}"))?;
                let envelope: tet_core::agent::AgentSigEnvelopeV1 = serde_json::from_str(&raw)
                    .with_context(|| format!("{sig} is not a TET agent envelope"))?;

                // Printed before the verdict: a verification tool that does not say WHICH chain it
                // checked against has not told you what it checked.
                println!("chain      : {}", tet_core::genesis::chain_id_from_env());
                println!("payloadType: {}", envelope.payload_type);
                println!("signer     : {}", envelope.tet.agent_ed25519_pubkey_hex);

                if let Err(e) = envelope.verify() {
                    println!("{}FAIL{}       : {e}", red_bold(), reset());
                    std::process::exit(1);
                }

                if let Some(path) = payload {
                    let on_disk =
                        std::fs::read(&path).with_context(|| format!("failed to read {path}"))?;
                    let signed = envelope
                        .payload_bytes()
                        .map_err(|e| anyhow::anyhow!("{e}"))?;
                    if on_disk != signed {
                        println!(
                            "{}FAIL{}       : {path} is not the {} bytes this envelope signed",
                            red_bold(),
                            reset(),
                            signed.len()
                        );
                        std::process::exit(1);
                    }
                    println!("payload    : {path} matches ({} bytes)", signed.len());
                }

                println!(
                    "{}OK{}         : ed25519 + ML-DSA-44 both verify",
                    green_bold(),
                    reset()
                );
            }
        },
        Command::Admin { action } => match action {
            AdminAction::Mine => {
                let base = cli.node_url.trim_end_matches('/');
                admin_mine_and_print_status(&http, base).await?;
            }
        },
    }

    Ok(())
}
