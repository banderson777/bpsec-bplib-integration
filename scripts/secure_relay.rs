// SPDX-License-Identifier: Apache-2.0
//! Disposable matrix endpoint. One process and private SQLite store per BP identity.
use bpsec_bplib_rust::{
    bib::{add_payload_bib_with_scope, verify_payload_bib_with_scope, IntegrityScope},
    bpsec,
    bundle::{Bundle, Ipn},
    custody::{self, CustodyTransfer},
    host_custody::Store,
};
use bpsec_crypto::{SoftwareCryptoProvider, Usage};
use std::{
    env,
    io::{self, Read, Write},
    net::UdpSocket,
    path::Path,
    time::{Duration, SystemTime, UNIX_EPOCH},
};

type Result<T> = std::result::Result<T, Box<dyn std::error::Error>>;
const PEER: &str = "ipn:50.0";

fn now() -> u64 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .unwrap()
        .as_millis() as u64
        - 946684800000
}

fn main() -> Result<()> {
    let args: Vec<_> = env::args().collect();
    let source = match args[1].as_str() {
        "source" => true,
        "sink" => false,
        _ => return Err("role".into()),
    };
    let epoch: u64 = args[2].parse()?;
    let port: u16 = args[3].parse()?;
    let ack = UdpSocket::bind(("127.0.0.1", if source { port } else { port + 1 }))?;
    ack.connect(("127.0.0.1", if source { port + 1 } else { port }))?;
    ack.set_read_timeout(Some(Duration::from_secs(4)))?;
    let enc = SoftwareCryptoProvider::load("bcb", Usage::Confidentiality)?;
    let mac = SoftwareCryptoProvider::load("bib", Usage::Integrity)?;
    let path = Path::new("custody.db");
    let mut store = Store::open(path)?;
    let mut input = io::stdin().lock();
    let mut output = io::stdout().lock();
    output.write_all(b"READY")?;
    output.flush()?;
    loop {
        let mut head = [0u8; 9];
        input.read_exact(&mut head)?;
        let seq = u32::from_be_bytes(head[1..5].try_into()?) as u64;
        let size = u32::from_be_bytes(head[5..].try_into()?) as usize;
        assert!(size <= 17000);
        let mut packet = vec![0; size];
        input.read_exact(&mut packet)?;
        let data: Vec<_> = (0..4096).map(|n| (n + seq) as u8).collect();
        let bundle = Bundle {
            source: Ipn(10, 1),
            destination: Ipn(50, 1),
            report_to: None,
            creation_time_ms: epoch,
            sequence: seq,
            lifetime_ms: 300000,
            payload: &data,
        };
        let transfer = CustodyTransfer {
            admin: Ipn(10, 0),
            sequence_id: epoch,
            sequence_number: seq,
        };
        let durable = (17..=48).contains(&seq);
        let plain = if durable {
            bundle.encode_with_custody_crc32c(transfer)
        } else {
            bundle.encode_with_crc32c()
        };
        let mut frame = (seq as u128).to_be_bytes().to_vec();
        frame.extend_from_slice(&plain);
        let mut result = Vec::new();
        match head[0] {
            b'S' if source => {
                result = bpsec::protect(&enc, &plain)?;
                if durable {
                    store.accept(&frame)?;
                    let t = now();
                    assert!(store.arm_transmission(
                        &frame,
                        Some(PEER),
                        t,
                        t + 1000,
                        Duration::from_millis(100),
                        Some(&result)
                    )?);
                }
            }
            b'R' if source && durable => {
                let pending = store.pending_sequences(0, 2)?;
                assert_eq!(pending.len(), 1);
                assert_eq!(
                    store.pending_frame(pending[0])?.as_deref(),
                    Some(frame.as_slice())
                );
                result = store.protected_retry(&frame)?.ok_or("lost retry")?;
                bpsec::validate_protected_retry(&enc, &plain, &result, bpsec::LunarPair::DEFAULT)?;
                let due = store.next_retry_after(0)?.ok_or("no retry deadline")?;
                if let Some(ms) = due.checked_sub(now()) {
                    assert!(ms <= 1000);
                    std::thread::sleep(Duration::from_millis(ms));
                }
                assert!(now() >= due);
            }
            b'D' if !source => {
                let opened = bpsec::unprotect(&enc, &packet)?;
                let (got, offer) = Bundle::decode_local_with_custody(&opened)?;
                assert_eq!(got, bundle);
                assert_eq!(offer, durable.then_some(transfer));
                if let Some(ct) = offer {
                    let mut delivered = (seq as u128).to_be_bytes().to_vec();
                    delivered.extend_from_slice(&opened);
                    store.accept(&delivered)?;
                    assert!(store.is_pending(&delivered)?);
                    let ccs = custody::encode_acceptance(Ipn(50, 0), ct, now(), seq)?;
                    let signed =
                        add_payload_bib_with_scope(&ccs, &mac, Ipn(50, 0), IntegrityScope::FULL)?;
                    assert_eq!(ack.send(&signed)?, signed.len());
                    result.extend_from_slice(&(signed.len() as u32).to_be_bytes());
                }
            }
            b'A' if source && durable => {
                let mut buf = [0u8; 17000];
                let n = ack.recv(&mut buf)?;
                let ccs = verify_payload_bib_with_scope(
                    &buf[..n],
                    &mac,
                    Ipn(50, 0),
                    IntegrityScope::FULL,
                )?;
                let signals = custody::decode_ccs_bundle(&ccs, Ipn(50, 0), Ipn(10, 0))?;
                assert!(custody::confirms_acceptance_at(
                    &signals,
                    transfer,
                    Some(bundle.destination)
                ));
                if seq == 17 {
                    buf[n / 2] ^= 1;
                    assert!(verify_payload_bib_with_scope(
                        &buf[..n],
                        &mac,
                        Ipn(50, 0),
                        IntegrityScope::FULL
                    )
                    .is_err());
                    assert!(store.is_pending(&frame)?);
                }
                store.release_matching_offers(PEER, |f| f == frame)?;
                assert!(!store.is_pending(&frame)?);
            }
            b'X' if !source => {
                assert!(bpsec::unprotect(&enc, &packet).is_err());
                assert!(store.pending_sequences(0, 1)?.is_empty());
            }
            b'V' => {
                drop(store);
                store = Store::open(path)?;
                let rows = store.pending_sequences(0, 100)?;
                assert_eq!(rows.len(), if source { 0 } else { seq as usize });
                if !source {
                    for (offset, id) in rows.iter().enumerate() {
                        let saved = store.pending_frame(*id)?.ok_or("missing delivery")?;
                        let (b, ct) = Bundle::decode_local_with_custody(&saved[16..])?;
                        let i = 17 + offset as u64;
                        assert_eq!(b.sequence, i);
                        assert_eq!(b.creation_time_ms, epoch);
                        assert_eq!(ct.unwrap().sequence_number, i);
                        assert!(
                            b.payload.len() == 4096
                                && b.payload
                                    .iter()
                                    .enumerate()
                                    .all(|(k, v)| *v == (k as u64 + i) as u8)
                        );
                    }
                }
            }
            b'Q' => break,
            _ => return Err("unexpected command".into()),
        }
        output.write_all(&(result.len() as u32).to_be_bytes())?;
        output.write_all(&result)?;
        output.flush()?;
    }
    Ok(())
}
