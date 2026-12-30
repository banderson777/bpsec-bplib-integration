// SPDX-License-Identifier: Apache-2.0
//! Disposable matrix endpoint. One process and private SQLite store per BP identity.
use bpsec_bplib_rust::{
    bib::{add_payload_bib_with_scope, verify_payload_bib_with_scope, IntegrityScope},
    bpsec,
    bundle::{Bundle, Ipn},
    custody::{self, CustodyTransfer},
    host_custody::{delivery, Store},
    read_stcp_frame,
    tcpcl::{receive_bundle, send_bundle, SessionInit},
    tcpcl_tls::negotiate,
    write_stcp_frame,
};
use bpsec_crypto::{SoftwareCryptoProvider, Usage};
use std::{
    env,
    io::{self, Read, Write},
    net::{TcpListener, TcpStream, UdpSocket},
    path::Path,
    time::{Duration, Instant, SystemTime, UNIX_EPOCH},
};

type Result<T> = std::result::Result<T, Box<dyn std::error::Error>>;
const PEER: &str = "ipn:50.0";

// Read the clock for the current operation.
fn now() -> u64 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .unwrap()
        .as_millis() as u64
        - 946684800000
}

// Run the protected forwarding trial and report failure to the caller.
fn main() -> Result<()> {
    let args: Vec<_> = env::args().collect();
    let source = match args[1].as_str() {
        "source" => true,
        "sink" => false,
        _ => return Err("role".into()),
    };
    let epoch: u64 = args[2].parse()?;
    let port: u16 = args[3].parse()?;
    // In routed mode there is no endpoint-to-endpoint UDP socket.
    let reverse = args.get(4).map(|s| s.parse::<u16>()).transpose()?;
    let ack = if reverse.is_none() {
        let socket = UdpSocket::bind(("127.0.0.1", if source { port } else { port + 1 }))?;
        socket.connect(("127.0.0.1", if source { port + 1 } else { port }))?;
        socket.set_read_timeout(Some(Duration::from_secs(4)))?;
        Some(socket)
    } else {
        None
    };
    let return_listener = match (source, reverse) {
        (true, Some(base)) => Some(TcpListener::bind((
            "127.0.0.1",
            base.checked_add(20).ok_or("return port")?,
        ))?),
        _ => None,
    };
    let mut feedback = None;
    let mut sender = None;
    let local = SessionInit {
        node_id: "ipn:10.0".into(),
        keepalive_seconds: 0,
        segment_mru: 512,
        transfer_mru: 17000,
    };
    let enc = SoftwareCryptoProvider::load("bcb", Usage::Confidentiality)?;
    let mac = SoftwareCryptoProvider::load("bib", Usage::Integrity)?;
    let path = Path::new("custody.db");
    let mut store = Store::open(path)?;
    let mut session = None;
    let mut listener = None;
    let mut incoming = None;
    let mut outgoing = Vec::new();
    let mut ready = std::collections::VecDeque::new();
    let publish = env::var_os("LAB_PUBLISH").is_some();
    let mut publish_ns = 0u64;
    let mut deliveries = Vec::new();
    let mut receipts = Vec::new();
    let mut verified = Vec::new();
    let mut commits = 0u64;
    let mut storage_ns = 0u64;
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
            // Orbital lab only. Keep the same outer CLAs as the native 20-node run.
            b'C' if source && session.is_none() => {
                match TcpStream::connect(("127.0.0.1", u16::try_from(seq)?)) {
                    Err(e) if e.kind() == io::ErrorKind::ConnectionRefused => {
                        result.extend_from_slice(b"closed");
                    }
                    Err(e) => return Err(e.into()),
                    Ok(stream) => {
                        stream.set_nodelay(true)?;
                        stream.set_read_timeout(Some(Duration::from_secs(5)))?;
                        stream.set_write_timeout(Some(Duration::from_secs(5)))?;
                        let (socket, peer) = negotiate(stream, true, &local, None)?;
                        assert_eq!(peer.node_id, "ipn:11.0");
                        session = Some((socket, peer));
                    }
                }
            }
            b'T' if source && durable => {
                let (socket, peer) = session.as_mut().ok_or("no TCPCL session")?;
                assert_eq!(
                    store.protected_retry(&frame)?.as_deref(),
                    Some(packet.as_slice())
                );
                send_bundle(socket, peer, seq, 512, &packet)?;
            }
            b'N' if !source && listener.is_none() => {
                listener = Some(TcpListener::bind(("127.0.0.1", u16::try_from(seq)?))?);
            }
            b'W' if !source => {
                if incoming.is_none() {
                    let (stream, _) = listener.as_ref().ok_or("no STCP listener")?.accept()?;
                    stream.set_read_timeout(Some(Duration::from_secs(6)))?;
                    incoming = Some(stream);
                }
                result = read_stcp_frame(incoming.as_mut().unwrap(), 17000)?;
            }
            b'P' | b'B' if source && durable => {
                assert!(outgoing.len() < 8 && ready.is_empty());
                outgoing.push((seq, frame, bpsec::protect(&enc, &plain)?));
                if head[0] == b'B' {
                    let batch: Vec<_> = outgoing
                        .iter()
                        .map(|(_, f, w)| (f.as_slice(), w.as_slice()))
                        .collect();
                    let start = Instant::now();
                    let t = now();
                    store.admit_protected_offers(PEER, &batch, t, t + 1000)?;
                    storage_ns += start.elapsed().as_nanos() as u64;
                    commits += 1;
                    ready.extend(outgoing.drain(..).map(|(id, _, wire)| (id, wire)));
                }
            }
            b'G' if source && durable => {
                let (id, wire) = ready.pop_front().ok_or("uncommitted offer")?;
                assert_eq!(id, seq);
                result = wire;
            }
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
            b'D' | b'F' | b'L' if !source => {
                let opened = bpsec::unprotect(&enc, &packet)?;
                let (got, offer) = Bundle::decode_local_with_custody(&opened)?;
                assert_eq!(got, bundle);
                assert_eq!(offer, durable.then_some(transfer));
                if let Some(ct) = offer {
                    let mut delivered = (seq as u128).to_be_bytes().to_vec();
                    delivered.extend_from_slice(&opened);
                    assert!(deliveries.len() < 8);
                    deliveries.push(delivered);
                    receipts.push((ct, seq));
                    if head[0] != b'F' {
                        let start = Instant::now();
                        store.accept_batch(&deliveries)?;
                        storage_ns += start.elapsed().as_nanos() as u64;
                        commits += 1;
                        for f in &deliveries {
                            assert!(store.is_pending(f)?);
                        }
                        if publish {
                            let start = Instant::now();
                            let records: Vec<_> = receipts
                                .iter()
                                .zip(&deliveries)
                                .map(|((_, id), f)| (*id, &f[16..]))
                                .collect();
                            delivery::publish(Path::new("."), &records)?;
                            publish_ns += start.elapsed().as_nanos() as u64;
                        }
                        deliveries.clear();
                        // No positive control traffic until every member is durable.
                        for (offer, number) in receipts.drain(..) {
                            let encode = if reverse.is_some() {
                                custody::encode_routed_acceptance
                            } else {
                                custody::encode_acceptance
                            };
                            let ccs = encode(Ipn(50, 0), offer, now(), number)?;
                            let signed = add_payload_bib_with_scope(
                                &ccs,
                                &mac,
                                Ipn(50, 0),
                                IntegrityScope::FULL,
                            )?;
                            if let Some(base) = reverse {
                                if sender.is_none() {
                                    let tcp = TcpStream::connect((
                                        "127.0.0.1",
                                        base.checked_add(2456).ok_or("return port")?,
                                    ))?;
                                    tcp.set_nodelay(true)?;
                                    tcp.set_write_timeout(Some(Duration::from_secs(5)))?;
                                    sender = Some(tcp);
                                }
                                write_stcp_frame(sender.as_mut().unwrap(), &signed, 17000)?;
                                std::fs::write(format!("signed-{number}"), &signed)?;
                            } else {
                                assert_eq!(ack.as_ref().unwrap().send(&signed)?, signed.len());
                            }
                            result.extend_from_slice(&(signed.len() as u32).to_be_bytes());
                        }
                    }
                }
            }
            b'A' | b'J' | b'K' if source && durable => {
                let mut buf = [0u8; 17000];
                let n = if let Some(bound) = &return_listener {
                    if feedback.is_none() {
                        let (tcp, _) = bound.accept()?;
                        tcp.set_nodelay(true)?;
                        tcp.set_read_timeout(Some(Duration::from_secs(5)))?;
                        tcp.set_write_timeout(Some(Duration::from_secs(5)))?;
                        let (socket, peer) = negotiate(tcp, false, &local, None)?;
                        assert_eq!(peer.node_id, "ipn:11.0");
                        feedback = Some(socket);
                    }
                    let (_, wire) = receive_bundle(feedback.as_mut().unwrap(), &local, buf.len())?;
                    buf[..wire.len()].copy_from_slice(&wire);
                    std::fs::write(format!("received-{seq}"), &wire)?;
                    wire.len()
                } else {
                    ack.as_ref().unwrap().recv(&mut buf)?
                };
                let ccs = verify_payload_bib_with_scope(
                    &buf[..n],
                    &mac,
                    Ipn(50, 0),
                    IntegrityScope::FULL,
                )?;
                let admin = Bundle::decode_legacy_admin(&ccs)?;
                let clock = now();
                assert_eq!(admin.sequence, seq);
                assert!(
                    admin.creation_time_ms <= clock
                        && clock - admin.creation_time_ms <= admin.lifetime_ms
                );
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
                if head[0] == b'A' {
                    store.release_matching_offers(PEER, |f| f == frame)?;
                    assert!(!store.is_pending(&frame)?);
                } else {
                    assert!(verified.len() < 8);
                    verified.push(frame);
                    if head[0] == b'K' {
                        let exact: Vec<_> = verified.iter().map(Vec::as_slice).collect();
                        let start = Instant::now();
                        store.release_verified_offers(PEER, &exact)?;
                        storage_ns += start.elapsed().as_nanos() as u64;
                        commits += 1;
                        for f in verified.drain(..) {
                            assert!(!store.is_pending(&f)?);
                        }
                    }
                }
            }
            b'X' if !source => {
                assert!(bpsec::unprotect(&enc, &packet).is_err());
                assert!(store.pending_sequences(0, 1)?.is_empty());
            }
            b'M' => {
                result.extend_from_slice(&commits.to_be_bytes());
                result.extend_from_slice(&storage_ns.to_be_bytes());
                commits = 0;
                storage_ns = 0;
            }
            b'P' if publish && !source => {
                result.extend_from_slice(&publish_ns.to_be_bytes());
                publish_ns = 0;
            }
            b'V' => {
                assert!(
                    outgoing.is_empty()
                        && ready.is_empty()
                        && deliveries.is_empty()
                        && receipts.is_empty()
                        && verified.is_empty()
                );
                drop(store);
                store = Store::open(path)?;
                let rows = store.pending_sequences(0, 100)?;
                assert_eq!(rows.len(), if source { 0 } else { seq as usize });
                if !source {
                    for (offset, id) in rows.iter().enumerate() {
                        let saved = store.pending_frame(*id)?.ok_or("missing delivery")?;
                        let (b, ct) = Bundle::decode_local_with_custody(&saved[16..])?;
                        let i = 17 + offset as u64;
                        if publish {
                            delivery::verify(Path::new(&format!("record-{i}.adu")), &saved[16..])?;
                        }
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
