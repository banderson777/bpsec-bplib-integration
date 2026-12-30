//! Matched Linux component test. Two processes, one block in flight.
//! The only callers of the component selectors are disposable loopback tests.
use bpsec_bplib_rust::{
    bib::{add_payload_bib_with_scope, verify_payload_bib_with_scope, IntegrityScope},
    bpsec,
    bundle::{Bundle, Ipn},
    custody::{self, CustodyTransfer},
    host_custody::Store,
    ltp,
};
use bpsec_crypto::{KeyHandle, SoftwareCryptoProvider as Software, Usage};
use std::{
    env,
    ffi::c_void,
    fs,
    io::{self, Write},
    net::{Ipv4Addr, SocketAddrV4},
    path::Path,
    time::{Duration, Instant, SystemTime, UNIX_EPOCH},
};

const CAP: usize = 17000;
const TIMER: u64 = 1000;
const PEER: &str = "ipn:50.0";

extern "C" {
    // Initialize the native contact for the selected trial.
    fn iso_open(port: u16, peer: u64) -> *mut c_void;
    // Poll the test contact for incoming traffic.
    fn iso_poll(rx: *mut c_void, out: *mut u8, cap: usize, ms: u32) -> i32;
    // Complete the current native LTP exchange before cleanup.
    fn BP_LtpFinish(rx: *mut c_void, ok: i32);
    // Release socket and session storage after all users have stopped.
    fn BP_LtpClose(rx: *mut c_void);
    // Submit the current test payload to the native contact.
    fn iso_send(port: u16, engine: u64, wire: *const u8, size: usize) -> i32;
    // Initialize the measurement or protection context for this run.
    fn iso_init(source: i32, aes: *const u8, mac: *const u8) -> i32;
    // Apply the selected protection mode to the test payload.
    fn iso_transform(
        ccs: i32,
        protect: i32,
        input: *const u8,
        n: usize,
        out: *mut u8,
        cap: usize,
    ) -> usize;
    // Release the active BSL security context.
    fn BPLib_BSL_SecurityClose();
    // Read the measured outbound byte count.
    fn iso_bytes() -> u64;
    // Read the measured outbound packet count.
    fn iso_packets() -> u64;
}

/// Comparable Linux monotonic and process CPU timestamps.
fn ns(id: libc::clockid_t) -> u64 {
    let mut t = libc::timespec {
        tv_sec: 0,
        tv_nsec: 0,
    };
    // SAFETY: output is an initialized writable native timespec.
    assert_eq!(unsafe { libc::clock_gettime(id, &mut t) }, 0);
    t.tv_sec as u64 * 1_000_000_000 + t.tv_nsec as u64
}
// Read the clock used to measure elapsed time in this test.
fn clock() -> u64 {
    ns(libc::CLOCK_MONOTONIC)
}
// Read the clock for the current operation.
fn now() -> u64 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .unwrap()
        .as_millis() as u64
        - 946684800000
}

// Manage protection state for the selected cost measurement.
enum Crypto {
    C,
    Rust(KeyHandle, KeyHandle),
}
impl Crypto {
    // Initialize the requested resource before processing records.
    fn open(c: bool, source: bool) -> Self {
        if c {
            let aes: [u8; 32] = fs::read("aes").unwrap().try_into().unwrap();
            let mac: [u8; 64] = fs::read("mac").unwrap().try_into().unwrap();
            // SAFETY: fixed-length keys are copied by the direct BSL profile at startup.
            assert_eq!(
                unsafe { iso_init(source.into(), aes.as_ptr(), mac.as_ptr()) },
                0
            );
            Self::C
        } else {
            Self::Rust(
                Software::load("aes", Usage::Confidentiality).unwrap(),
                Software::load("mac", Usage::Integrity).unwrap(),
            )
        }
    }
    // Transform a record according to the selected security mode.
    fn apply(&self, ccs: bool, protect: bool, wire: &[u8]) -> Option<Vec<u8>> {
        match self {
            Self::C => {
                let mut out = vec![0; CAP];
                // SAFETY: disjoint slices live throughout this synchronous transform.
                let n = unsafe {
                    iso_transform(
                        ccs.into(),
                        protect.into(),
                        wire.as_ptr(),
                        wire.len(),
                        out.as_mut_ptr(),
                        out.len(),
                    )
                };
                if n == 0 || n > CAP {
                    return None;
                }
                out.truncate(n);
                Some(out)
            }
            Self::Rust(aes, mac) => match (ccs, protect) {
                (false, true) => bpsec::protect(aes, wire).ok(),
                (false, false) => bpsec::unprotect(aes, wire).ok(),
                (true, true) => {
                    add_payload_bib_with_scope(wire, mac, Ipn(50, 0), IntegrityScope::FULL).ok()
                }
                (true, false) => {
                    verify_payload_bib_with_scope(wire, mac, Ipn(50, 0), IntegrityScope::FULL).ok()
                }
            },
        }
    }
}
impl Drop for Crypto {
    // Release owned resources when the value leaves scope.
    fn drop(&mut self) {
        if matches!(self, Self::C) {
            // SAFETY: the only owner closes the process-wide bridge after all calls.
            unsafe { BPLib_BSL_SecurityClose() }
        }
    }
}

// Hold peer and transport state for one contact.
enum Link {
    C(*mut c_void, u16, u64),
    Rust(Box<ltp::Receiver>, ltp::Outduct),
}
impl Drop for Link {
    // Release owned resources when the value leaves scope.
    fn drop(&mut self) {
        if let Self::C(rx, ..) = self {
            // SAFETY: the induct is non-null, uniquely owned and no calls are outstanding.
            unsafe { BP_LtpClose(*rx) }
        }
    }
}
impl Link {
    // Initialize the requested resource before processing records.
    fn open(c: bool, source: bool, base: u16) -> Self {
        let (local, remote, engine, peer) = if source {
            (base + 1, base, 10, 50)
        } else {
            (base, base + 1, 50, 10)
        };
        if c {
            // SAFETY: iso_open returns a uniquely owned, configured induct or aborts.
            Self::C(unsafe { iso_open(local, peer) }, remote, engine)
        } else {
            let ip = Ipv4Addr::LOCALHOST;
            let opts = ltp::Options {
                checkpoint_ms: 1000,
                report_ms: 1000,
                segment_bytes: 1024,
                sessions: 2,
                ..Default::default()
            };
            let mut rx = ltp::Receiver::bind(SocketAddrV4::new(ip, local), ip, peer).unwrap();
            rx.configure(opts).unwrap();
            Self::Rust(
                Box::new(rx),
                ltp::Outduct::new(SocketAddrV4::new(ip, remote), engine, false, opts).unwrap(),
            )
        }
    }
    // Observe send calls while forwarding them to the system implementation.
    fn send(&mut self, data: &[u8]) {
        match self {
            Self::C(_, port, engine) => {
                // SAFETY: the C sender borrows the immutable block only for this call.
                assert_eq!(
                    unsafe { iso_send(*port, *engine, data.as_ptr(), data.len()) },
                    0
                );
            }
            Self::Rust(_, tx) => tx
                .transfer_started(data, || ltp::Availability::Open, || {})
                .unwrap(),
        }
    }
    /// Admit before the LTP report in both stacks. Reject a timed-out trial
    /// instead of mixing retransmission delays with clean-contact costs.
    fn receive(&mut self, deadline: Instant, mut admit: impl FnMut(&[u8])) {
        loop {
            let wait = deadline
                .saturating_duration_since(Instant::now())
                .min(Duration::from_millis(100));
            assert!(!wait.is_zero(), "response deadline exceeded");
            match self {
                Self::C(rx, ..) => {
                    let mut buf = [0; CAP];
                    // SAFETY: sole owner, bounded output and exactly one finish per admitted block.
                    let n = unsafe {
                        iso_poll(
                            *rx,
                            buf.as_mut_ptr(),
                            buf.len(),
                            wait.as_millis().max(1) as u32,
                        )
                    };
                    assert!(n >= 0);
                    if n > 0 {
                        admit(&buf[..n as usize]);
                        unsafe { BP_LtpFinish(*rx, 1) }
                        return;
                    }
                }
                Self::Rust(rx, _) => {
                    if rx.wait_readable(wait).unwrap()
                        && rx
                            .poll_burst(|wire| {
                                admit(wire);
                                Ok(())
                            })
                            .unwrap()
                    {
                        return;
                    }
                }
            }
        }
    }
}

/// Charge successful storage writes for just this process.
fn writes() -> u64 {
    fs::read_to_string("/proc/self/io")
        .unwrap()
        .lines()
        .find_map(|s| s.strip_prefix("write_bytes: "))
        .unwrap()
        .parse()
        .unwrap()
}

// Run one LTP cost trial and report failure to the caller.
fn main() {
    let args: Vec<_> = env::args().collect();
    assert_eq!(args.len(), 9);
    let c = args[1] == "C";
    let source = args[2] == "tx";
    let encrypted = args[3] == "1";
    let custody = args[4] == "1";
    let medium = &args[5];
    let port: u16 = args[6].parse().unwrap();
    let count: usize = args[7].parse().unwrap();
    let epoch: u64 = args[8].parse().unwrap();
    assert!((1..=4096).contains(&count) && (1024..=65000).contains(&port));
    let path = Path::new(if source { "source.db" } else { "sink.db" });
    let store = match medium.as_str() {
        "xfs" => Some(Store::open(path).unwrap()),
        "memory" => Some(Store::open(Path::new(":memory:")).unwrap()),
        "none" => None,
        _ => panic!("unknown storage"),
    };
    let mut link = Link::open(c, source, port);
    let crypto = Crypto::open(c, source);
    let payloads = fs::read("payload").unwrap();
    assert_eq!(payloads.len(), count * 4096);
    let mut marks = Vec::with_capacity(count);
    let mut retained = Vec::new();
    let mut security_ns = 0;
    let mut custody_ns = 0;
    let mut sql_ns = 0;
    let mut last = Vec::new();
    println!("READY");
    io::stdout().flush().unwrap();
    let mut line = String::new();
    io::stdin().read_line(&mut line).unwrap();
    assert_eq!(line, "GO\n");
    let before = writes();
    let cpu = ns(libc::CLOCK_PROCESS_CPUTIME_ID);
    let begin = clock();
    for (index, payload) in payloads.chunks_exact(4096).enumerate() {
        let i = index as u64 + 1;
        let b = Bundle {
            source: Ipn(10, 1),
            destination: Ipn(50, 1),
            report_to: None,
            creation_time_ms: epoch,
            sequence: i,
            lifetime_ms: 300000,
            payload,
        };
        let transfer = CustodyTransfer {
            admin: Ipn(10, 0),
            sequence_id: 1,
            sequence_number: i,
        };
        let mut frame = (i as u128).to_be_bytes().to_vec();
        if source {
            let plain = if custody {
                b.encode_with_custody_crc32c(transfer)
            } else {
                b.encode_with_crc32c()
            };
            frame.extend_from_slice(&plain);
            let t = clock();
            let wire = if encrypted {
                crypto.apply(false, true, &plain).expect("BCB source")
            } else {
                plain
            };
            security_ns += clock() - t;
            let start = clock();
            if let Some(db) = &store {
                db.accept(&frame).unwrap();
            }
            let t = now();
            if custody {
                if let Some(db) = &store {
                    assert!(db
                        .arm_transmission(
                            &frame,
                            Some(PEER),
                            t,
                            t + TIMER,
                            Duration::from_millis(100),
                            encrypted.then_some(wire.as_slice())
                        )
                        .unwrap());
                }
            }
            sql_ns += clock() - start;
            let deadline = Instant::now() + Duration::from_millis(TIMER);
            marks.push(clock());
            link.send(&wire);
            if custody {
                link.receive(deadline, |response| {
                    let t = clock();
                    let checked = crypto
                        .apply(true, false, response)
                        .expect("CCS verification");
                    let signals =
                        custody::decode_ccs_bundle(&checked, Ipn(50, 0), Ipn(10, 0)).unwrap();
                    let admin = Bundle::decode_legacy_admin(&checked).unwrap();
                    assert_eq!(admin.sequence, i);
                    assert!(now().saturating_sub(admin.creation_time_ms) <= admin.lifetime_ms);
                    assert!(custody::confirms_acceptance_at(
                        &signals,
                        transfer,
                        Some(b.destination)
                    ));
                    custody_ns += clock() - t;
                    if i == count as u64 {
                        last = response.to_vec();
                    }
                });
            }
            if let Some(db) = &store {
                let start = clock();
                if custody {
                    db.release_matching_offers(PEER, |f| f == frame).unwrap();
                } else {
                    db.release_local(&frame).unwrap();
                }
                assert!(!db.is_pending(&frame).unwrap());
                sql_ns += clock() - start;
            }
        } else {
            link.receive(Instant::now() + Duration::from_secs(5), |wire| {
                let t = clock();
                let opened = if encrypted {
                    Some(crypto.apply(false, false, wire).expect("BCB sink"))
                } else {
                    None
                };
                security_ns += clock() - t;
                let plain = opened.as_deref().unwrap_or(wire);
                let (got, ct) = Bundle::decode_local_with_custody(plain).unwrap();
                assert_eq!(b, got);
                assert_eq!(ct, custody.then_some(transfer));
                frame.extend_from_slice(plain);
                let start = clock();
                if let Some(db) = &store {
                    db.accept(&frame).unwrap();
                } else {
                    retained.push(std::mem::take(&mut frame));
                }
                sql_ns += clock() - start;
                marks.push(clock());
                if encrypted && i == count as u64 {
                    last = wire.to_vec();
                }
            });
            if custody {
                let t = clock();
                let ccs = custody::encode_acceptance(Ipn(50, 0), transfer, now(), i).unwrap();
                let signed = crypto.apply(true, true, &ccs).expect("CCS signing");
                custody_ns += clock() - t;
                link.send(&signed);
            }
        }
    }
    let end = clock();
    let cpu = ns(libc::CLOCK_PROCESS_CPUTIME_ID) - cpu;
    let disk = writes() - before;
    // SAFETY: process-local counters, used by a single-threaded loopback worker.
    let (bytes, packets) = unsafe { (iso_bytes(), iso_packets()) };
    if !last.is_empty() {
        let middle = last.len() / 2;
        last[middle] ^= 1;
        assert!(
            crypto.apply(source, false, &last).is_none(),
            "modified envelope accepted"
        );
    }
    if medium == "xfs" {
        drop(store);
        let reopened = Store::open(path).unwrap();
        assert_eq!(
            reopened.pending_sequences(0, 4097).unwrap().len(),
            if source { 0 } else { count }
        );
    } else if let Some(db) = store {
        assert_eq!(
            db.pending_sequences(0, 4097).unwrap().len(),
            if source { 0 } else { count }
        );
    } else if !source {
        assert_eq!(retained.len(), count);
    }
    println!("{begin} {end} {cpu} {security_ns} {custody_ns} {sql_ns} {disk} {bytes} {packets}");
    for stamp in marks {
        println!("{stamp}");
    }
}
