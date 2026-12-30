//! Loopback comparison. Each endpoint owns its sockets, keys and durable store.
use bpsec_bplib_rust::{
    bib::{add_payload_bib_with_scope, verify_payload_bib_with_scope, IntegrityScope},
    bpsec,
    bundle::{Bundle, Ipn},
    custody::{self, CustodyTransfer},
    epp,
    host_custody::Store,
    ltp, read_stcp_frame,
    tcpcl::{receive_bundle, send_bundle, SessionInit},
    tcpcl_tls::{credentials, negotiate, Transport},
    write_stcp_frame,
};
use bpsec_crypto::{SoftwareCryptoProvider, Usage};
use std::{
    env,
    ffi::{c_char, c_void, CString},
    io,
    net::{Ipv4Addr, SocketAddrV4, TcpListener, TcpStream, UdpSocket},
    os::fd::{AsRawFd, IntoRawFd},
    path::Path,
    sync::Barrier,
    thread,
    time::{Duration, Instant, SystemTime, UNIX_EPOCH},
};

const LIMIT: usize = 17_000;
const WAIT: Duration = Duration::from_secs(5);
const COUNT: u64 = 16;
type Result<T> = std::result::Result<T, Box<dyn std::error::Error>>;

extern "C" {
    // Initialize the native contact for the selected trial.
    fn pair_open(
        mode: *const c_char,
        node: u32,
        peer: u32,
        port: u16,
        tx: bool,
        fd: i32,
    ) -> *mut c_void;
    // Submit the current test payload to the native contact.
    fn pair_send(link: *mut c_void, data: *const u8, n: usize);
    // Read a payload from the native test peer.
    fn pair_receive(link: *mut c_void, buf: *mut u8, cap: usize) -> usize;
    // Wait for contact readiness within the trial deadline.
    fn pair_wait(link: *mut c_void, wait_ms: u32) -> i32;
    // Drain queued work before closing the trial.
    fn pair_drain(
        link: *mut c_void,
        budget: u32,
        admit: unsafe extern "C" fn(*mut c_void, *const u8, usize) -> i32,
        ctx: *mut c_void,
    ) -> i32;
    // Pass the packet slices to the vectored sender.
    fn pair_vector(fd: i32, header: *const u8, h: usize, data: *const u8, n: usize);
    // Release the native contact at the end of the trial.
    fn pair_close(link: *mut c_void);
}
// Carry the native adapter's state across the language boundary.
struct Native(*mut c_void, bool);
impl Drop for Native {
    // Release owned resources when the value leaves scope.
    fn drop(&mut self) {
        // SAFETY: unique non-cloneable handle, destroyed after all synchronous calls.
        unsafe { pair_close(self.0) }
    }
}

// Hold peer and transport state for one contact.
enum Link {
    C(Native),
    Stcp(TcpStream),
    Tcp(Box<dyn Transport>, SessionInit, usize),
    Packet(epp::Channel),
    Vector(UdpSocket),
    Udp(UdpSocket),
    Receiver(Box<ltp::Receiver>),
    Sender(SocketAddrV4, u64, bool),
}

/// Connect both ends before the clock starts. Passive endpoints bind first.
fn open(lang: &str, mode: &str, port: u16, tx: bool, source: bool, sync: &Barrier) -> Result<Link> {
    let (node, peer) = if source { (10u32, 50u32) } else { (50, 10) };
    let addr = |p| SocketAddrV4::new(Ipv4Addr::LOCALHOST, p);
    let stream = if matches!(mode, "stcp" | "v4" | "tls") {
        let socket = if tx {
            sync.wait();
            TcpStream::connect_timeout(&addr(port).into(), WAIT)?
        } else {
            let server = TcpListener::bind(addr(port))?;
            sync.wait();
            server.accept()?.0
        };
        socket.set_read_timeout(Some(WAIT))?;
        socket.set_write_timeout(Some(WAIT))?;
        socket.set_nodelay(true)?;
        Some(socket)
    } else {
        None
    };
    if lang == "C" {
        let name = CString::new(mode)?;
        let fd = stream.map_or(-1, IntoRawFd::into_raw_fd);
        // SAFETY: C consumes the descriptor, never retains the string, and either
        // returns an owned handle or terminates this disposable trial.
        return Ok(Link::C(Native(
            unsafe { pair_open(name.as_ptr(), node, peer, port, tx, fd) },
            mode == "epp",
        )));
    }
    assert_eq!(lang, "Rust");
    let (local, remote) = if tx {
        (port - 1, port)
    } else {
        (port, port - 1)
    };
    Ok(match mode {
        "udp" => {
            let sock = UdpSocket::bind(addr(local))?;
            sock.connect(addr(remote))?;
            sock.set_read_timeout(Some(WAIT))?;
            Link::Udp(sock)
        }
        "stcp" => Link::Stcp(stream.unwrap()),
        "v4" | "tls" => {
            let tls = if mode == "tls" {
                let dir = Path::new("..").join(node.to_string());
                Some(credentials(
                    &dir.join("ca.pem"),
                    &dir.join("peer.pem"),
                    &dir.join("peer.key"),
                )?)
            } else {
                None
            };
            let segment = if env::var_os("PAIR_WIDE").is_some() {
                LIMIT
            } else {
                512
            };
            let init = SessionInit {
                node_id: format!("ipn:{node}.0"),
                keepalive_seconds: 0,
                segment_mru: segment as u64,
                transfer_mru: LIMIT as u64,
            };
            let (socket, other) = negotiate(stream.unwrap(), tx, &init, tls.as_ref())?;
            assert_eq!(other.node_id, format!("ipn:{peer}.0"));
            Link::Tcp(socket, if tx { other } else { init }, segment)
        }
        "epp" if tx && env::var_os("PAIR_VECTOR").is_some() => {
            let socket = UdpSocket::bind(addr(local))?;
            socket.connect(addr(remote))?;
            socket.set_nonblocking(true)?;
            Link::Vector(socket)
        }
        "epp" => Link::Packet(epp::Channel::open(addr(local), addr(remote))?),
        "ltp" | "ltpepp" if tx => Link::Sender(addr(port), node.into(), mode == "ltpepp"),
        "ltp" | "ltpepp" => {
            let bind = if mode == "ltpepp" {
                ltp::Receiver::bind_epp
            } else {
                ltp::Receiver::bind
            };
            let mut rx = bind(addr(port), Ipv4Addr::LOCALHOST, peer.into())?;
            if env::var_os("PAIR_STREAM").is_some() {
                rx.configure(ltp::Options {
                    sessions: 4,
                    ..Default::default()
                })?;
            }
            Link::Receiver(Box::new(rx))
        }
        _ => return Err("unknown CLA".into()),
    })
}

thread_local! {
    // Diagnostic counters apply only on the receiving benchmark thread.
    static IDLE: std::cell::Cell<Option<(bool,u64,u64)>> = const {std::cell::Cell::new(None)};
}

impl Link {
    /// Submit exactly one protected bundle.
    fn send(&mut self, i: u64, wire: &[u8]) -> io::Result<()> {
        assert!((1..=LIMIT).contains(&wire.len()));
        match self {
            Self::C(l) => {
                // SAFETY: C reads only this slice during the call.
                unsafe { pair_send(l.0, wire.as_ptr(), wire.len()) }
                Ok(())
            }
            Self::Udp(s) => {
                assert_eq!(s.send(wire)?, wire.len());
                Ok(())
            }
            Self::Stcp(s) => write_stcp_frame(s, wire, LIMIT),
            Self::Tcp(s, p, segment) => send_bundle(s, p, i, *segment, wire),
            Self::Packet(c) => c.send(wire),
            Self::Vector(sock) => {
                let mut header = [0u8; 8];
                let n = epp::header(epp::Protocol::Bundle, wire.len(), &mut header)?;
                // SAFETY: The C helper borrows both slices and the connected socket
                // for exactly one synchronous sendmsg, retaining no pointers.
                unsafe {
                    pair_vector(
                        sock.as_raw_fd(),
                        header.as_ptr(),
                        n,
                        wire.as_ptr(),
                        wire.len(),
                    )
                };
                Ok(())
            }
            Self::Sender(p, e, w) => {
                let send = if *w { ltp::send_epp } else { ltp::send };
                send(*p, *e, wire, Duration::from_secs(1))
            }
            _ => unreachable!(),
        }
    }
    /// Drain no more than the remaining credits from one submitted group.
    fn drain_native<F: FnMut(&[u8])>(
        link: &Native,
        budget: usize,
        verify: &mut F,
    ) -> io::Result<usize> {
        // Validate the incoming record before adding it to the receiving queue.
        unsafe extern "C" fn admit<F: FnMut(&[u8])>(
            ctx: *mut c_void,
            data: *const u8,
            len: usize,
        ) -> i32 {
            if len == 0 || len > LIMIT || data.is_null() {
                return -1;
            }
            // SAFETY: pair_drain borrows this closure synchronously and supplies
            // one validated, live C packet slice at a time without reentry.
            let verify = unsafe { &mut *ctx.cast::<F>() };
            let bytes = unsafe { std::slice::from_raw_parts(data, len) };
            match std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| verify(bytes))) {
                Ok(()) => 0,
                Err(_) => -1,
            }
        }
        // SAFETY: the unique link owner keeps both handle and closure alive.
        let count = unsafe {
            pair_drain(
                link.0,
                budget as u32,
                admit::<F>,
                std::ptr::from_mut(verify).cast(),
            )
        };
        usize::try_from(count).map_err(|_| io::Error::other("C EPP receive"))
    }

    // Wait for the next packet within the measurement interval.
    fn wait_packet(&self, end: Instant) -> io::Result<()> {
        let left = end.saturating_duration_since(Instant::now());
        match self {
            Self::C(link) => {
                let ms = left.as_nanos().div_ceil(1_000_000) as u32;
                // SAFETY: the owner holds the link open throughout poll.
                if unsafe { pair_wait(link.0, ms) } < 0 {
                    return Err(io::Error::other("C packet wait"));
                }
            }
            Self::Packet(c) => {
                c.wait_readable(left)?;
            }
            Self::Receiver(r) => {
                r.wait_readable(left)?;
            }
            _ => unreachable!(),
        }
        Ok(())
    }

    /// Keep the four-frame submission boundary and time each verified frame.
    /// Never read into the next group. Diagnostics retain the old idle policy.
    fn receive_group(
        &mut self,
        buffer: &mut [u8; epp::MAX_BUNDLE + 9],
        mut verify: impl FnMut(&[u8]),
    ) -> io::Result<()> {
        if IDLE.get().is_none() && matches!(self, Self::Packet(_) | Self::C(Native(_, true))) {
            let mut remaining = 4;
            let end = Instant::now() + WAIT;
            while remaining > 0 {
                if Instant::now() >= end {
                    return Err(io::ErrorKind::TimedOut.into());
                }
                let n = match self {
                    Self::C(l) => Self::drain_native(l, remaining, &mut verify)?,
                    Self::Packet(channel) => channel.drain(buffer, remaining, |data| {
                        verify(data);
                        Ok(())
                    })?,
                    _ => unreachable!(),
                };
                remaining -= n;
                if n == 0 {
                    self.wait_packet(end)?;
                }
            }
            return Ok(());
        }
        for _ in 0..4 {
            verify(&self.receive()?);
        }
        Ok(())
    }

    /// Wait only when a bounded nonblocking turn produces no bundle.
    fn receive(&mut self) -> io::Result<Vec<u8>> {
        let end = Instant::now() + WAIT;
        let mut buf = [0; epp::MAX_BUNDLE + 9];
        let mut wire = Vec::new();
        while Instant::now() < end {
            let admit = |data: &[u8]| {
                wire.extend_from_slice(data);
                Ok(())
            };
            let ready = match self {
                Self::C(l) => {
                    // SAFETY: caller exclusively owns the handle and at least LIMIT bytes.
                    let n = unsafe { pair_receive(l.0, buf.as_mut_ptr(), LIMIT) };
                    if n > 0 {
                        return Ok(buf[..n].to_vec());
                    }
                    false
                }
                Self::Udp(s) => {
                    let n = s.recv(&mut buf)?;
                    assert!(n <= LIMIT);
                    return Ok(buf[..n].to_vec());
                }
                Self::Stcp(s) => return read_stcp_frame(s, LIMIT),
                Self::Tcp(s, p, _) => return receive_bundle(s, p, LIMIT).map(|(_, wire)| wire),
                Self::Packet(c) => c.poll(&mut buf, admit)?,
                Self::Receiver(r) => r.poll_burst(admit)?,
                _ => unreachable!(),
            };
            if ready {
                return Ok(wire);
            }
            if IDLE.get().is_none() {
                self.wait_packet(end)?;
                continue;
            }
            if let Some((active, empty, ns)) = IDLE.get() {
                if active {
                    std::hint::spin_loop();
                    IDLE.set(Some((active, empty + 1, ns)));
                } else {
                    let start = Instant::now();
                    thread::sleep(Duration::from_micros(50));
                    IDLE.set(Some((
                        active,
                        empty + 1,
                        ns + start.elapsed().as_nanos() as u64,
                    )));
                }
            } else {
                thread::sleep(Duration::from_micros(50));
            }
        }
        Err(io::ErrorKind::TimedOut.into())
    }
}

/// Milliseconds since the DTN epoch.
fn now() -> u64 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .unwrap()
        .as_millis() as u64
        - 946684800000
}

// Collect timing samples for one transport trial.
struct Timing {
    begin: Instant,
    end: Instant,
    marks: Vec<Instant>,
    cpu_us: i64,
    idle_kib: u64,
}

/// Read process memory only for separate Linux profiling runs.
fn memory(key: &str) -> u64 {
    let status = std::fs::read_to_string("/proc/self/status").unwrap();
    status
        .lines()
        .find_map(|l| l.strip_prefix(key))
        .unwrap()
        .split_whitespace()
        .next()
        .unwrap()
        .parse()
        .unwrap()
}

/// POSIX process CPU clock on the Linux x86-64 measurement host.
fn cpu() -> i64 {
    extern "C" {
        // Read the clock used to measure elapsed time in this test.
        fn clock() -> std::ffi::c_long;
    }
    // SAFETY: clock has no arguments and returns ticks at 1 MHz on this host.
    let value = unsafe { clock() };
    assert!(value >= 0);
    value as i64
}

/// A separate store and link set per node. Payload generation is deterministic.
fn endpoint(args: &[String], source: bool, sync: &Barrier, epoch: u64) -> Result<Timing> {
    let lang = &args[if source { 1 } else { 2 }];
    let port: u16 = args[5].parse()?;
    assert!((1025..=65000).contains(&port));
    let mut data = open(lang, &args[3], port, source, source, sync)?;
    let mut ack = if args[4] == "off" {
        None
    } else {
        Some(open(lang, &args[4], port + 2, !source, source, sync)?)
    };
    let encrypt = SoftwareCryptoProvider::load("bcb", Usage::Confidentiality)?;
    let mac = SoftwareCryptoProvider::load("bib", Usage::Integrity)?;
    let path = Path::new(if source { "source.db" } else { "sink.db" });
    let store = Store::open(path)?;
    let payloads: Vec<Vec<u8>> = (1..=COUNT)
        .map(|i| (0..4096).map(|x| (x + i) as u8).collect())
        .collect();
    let profile = env::var_os("CLA_METER").is_some();
    let mut marks = Vec::new();
    let mut idle_kib = 0;
    let mut cpu_us = 0;
    if profile {
        marks.reserve_exact(COUNT as usize);
        sync.wait();
        if source {
            idle_kib = memory("VmRSS:");
            cpu_us = cpu();
        }
    }
    sync.wait();
    let begin = Instant::now();
    for i in 1..=COUNT {
        let bundle = Bundle {
            source: Ipn(10, 1),
            destination: Ipn(50, 1),
            report_to: None,
            creation_time_ms: epoch,
            sequence: i,
            lifetime_ms: 300000,
            payload: &payloads[i as usize - 1],
        };
        let ct = CustodyTransfer {
            admin: Ipn(10, 0),
            sequence_id: 1,
            sequence_number: i,
        };
        let mut frame = (i as u128).to_be_bytes().to_vec();
        if source {
            let plain = if ack.is_some() {
                bundle.encode_with_custody_crc32c(ct)
            } else {
                bundle.encode_with_crc32c()
            };
            let wire = bpsec::protect(&encrypt, &plain)?;
            if ack.is_some() {
                frame.extend_from_slice(&plain);
                store.accept(&frame)?;
                let t = now();
                assert!(store.arm_transmission(
                    &frame,
                    Some("ipn:50.0"),
                    t,
                    t + 1000,
                    Duration::from_millis(100),
                    Some(&wire)
                )?);
            }
            if profile {
                marks.push(Instant::now());
            }
            data.send(i, &wire)?;
            if let Some(link) = &mut ack {
                let response = link.receive()?;
                let ccs = verify_payload_bib_with_scope(
                    &response,
                    &mac,
                    Ipn(50, 0),
                    IntegrityScope::FULL,
                )?;
                let signals = custody::decode_ccs_bundle(&ccs, Ipn(50, 0), Ipn(10, 0))?;
                assert!(custody::confirms_acceptance_at(
                    &signals,
                    ct,
                    Some(bundle.destination)
                ));
                store.release_matching_offers("ipn:50.0", |f| f == frame)?;
                assert!(!store.is_pending(&frame)?);
            }
        } else {
            let wire = data.receive()?;
            let plain = bpsec::unprotect(&encrypt, &wire)?;
            let (got, offer) = Bundle::decode_local_with_custody(&plain)?;
            assert_eq!(got, bundle);
            assert_eq!(offer, ack.is_some().then_some(ct));
            frame.extend_from_slice(&plain);
            store.accept(&frame)?;
            if profile {
                marks.push(Instant::now());
            }
            if let (Some(link), Some(request)) = (&mut ack, offer) {
                let ccs = custody::encode_acceptance(Ipn(50, 0), request, now(), i)?;
                let signed =
                    add_payload_bib_with_scope(&ccs, &mac, Ipn(50, 0), IntegrityScope::FULL)?;
                link.send(i, &signed)?;
            }
        }
    }
    let end = Instant::now();
    if profile {
        sync.wait();
        if source {
            cpu_us = cpu() - cpu_us;
        }
        sync.wait();
    }
    drop(store);
    let saved = Store::open(path)?;
    assert_eq!(
        saved.pending_sequences(0, 100)?.len(),
        if source { 0 } else { COUNT as usize }
    );
    Ok(Timing {
        begin,
        end,
        marks,
        cpu_us,
        idle_kib,
    })
}

/// Compare clocks in the same process. Use the later completion on either side.
/// Send a four-record group, optionally as concurrent LTP sessions.
fn group(link: &mut Link, i: usize, data: &[Vec<u8>], width: usize) -> Result<usize> {
    if width == 1 {
        for (j, frame) in data.iter().enumerate() {
            link.send((i + j + 1) as u64, frame)?;
        }
        return Ok(0);
    }
    assert_eq!(width, data.len());
    match link {
        Link::C(native) => {
            let frames: Vec<_> = data
                .iter()
                .map(|b| NativeFrame {
                    wire: b.as_ptr(),
                    size: b.len(),
                })
                .collect();
            // SAFETY: The native adapter borrows all four live buffers until return.
            Ok(unsafe { pair_window(native.0, frames.as_ptr(), width as u32) } as usize)
        }
        Link::Sender(peer, engine, wrapped) => {
            let mut duct = ltp::Outduct::new(
                *peer,
                *engine,
                *wrapped,
                ltp::Options {
                    segment_bytes: LIMIT,
                    checkpoint_ms: 1000,
                    ..Default::default()
                },
            )?;
            Ok(duct.send_window(&data.iter().map(Vec::as_slice).collect::<Vec<_>>())?)
        }
        _ => Err("window requires LTP".into()),
    }
}

// Describe the packet buffer passed to the native driver.
#[repr(C)]
struct NativeFrame {
    wire: *const u8,
    size: usize,
}

extern "C" {
    // Submit a bounded window of test frames.
    fn pair_window(link: *mut c_void, frames: *const NativeFrame, count: u32) -> u32;
}

/// Coordinate nftables snapshots without including setup or teardown.
fn signal(message: &str) {
    use std::io::Write;
    println!("{message}");
    io::stdout().flush().unwrap();
    let mut reply = String::new();
    io::stdin().read_line(&mut reply).unwrap();
    assert_eq!(reply, "go\n");
}

/// Snapshot the isolated loopback interface once per boundary. RX counts
/// both directions once. No external traffic is present in this namespace.
fn snapshot(start: Instant) -> [u64; 7] {
    let elapsed = start.elapsed().as_nanos() as u64;
    let ticks = cpu() as u64;
    let stats = std::fs::read_to_string("/proc/self/net/dev").unwrap();
    let bytes = stats
        .lines()
        .find_map(|l| l.trim_start().strip_prefix("lo:"))
        .unwrap()
        .split_whitespace()
        .next()
        .unwrap()
        .parse::<u64>()
        .unwrap();
    let fds = std::fs::read_dir("/proc/self/fd").unwrap().count() - 1;
    let io = std::fs::read_to_string("/proc/self/io").unwrap();
    let written = io
        .lines()
        .find_map(|l| l.strip_prefix("write_bytes:"))
        .unwrap()
        .trim()
        .parse::<u64>()
        .unwrap();
    [
        elapsed,
        ticks,
        bytes,
        memory("VmRSS:"),
        memory("Threads:"),
        fds as u64,
        written,
    ]
}

/// Saturate the adapters with a repeating, pre-encoded CRC32C BPv7 corpus.
/// The bounded side channel carries only group start times, never payload.
fn stream(args: &[String]) {
    let port: u16 = args[5].parse().unwrap();
    let size: usize = args[6].parse().unwrap();
    let seconds: usize = args[7].parse().unwrap();
    let width: usize = args[8].parse().unwrap();
    assert!(matches!(size, 4096 | 16384) && (1..=3600).contains(&seconds));
    assert!(width == 1 || (width == 4 && matches!(args[3].as_str(), "ltp" | "ltpepp")));
    let epoch = now();
    let frames: Vec<_> = (0..256)
        .map(|sequence| {
            let payload = vec![sequence as u8; size];
            Bundle {
                source: Ipn(10, 1),
                destination: Ipn(50, 1),
                report_to: None,
                creation_time_ms: epoch,
                sequence,
                lifetime_ms: 300000 + (seconds as u64).saturating_sub(120) * 1000,
                payload: &payload,
            }
            .encode_with_crc32c()
        })
        .collect();
    let sync = Barrier::new(2);
    let (tx, rx) = std::sync::mpsc::sync_channel::<(Instant, Instant)>(1);
    let (finished, drained) = std::sync::mpsc::sync_channel(1);
    thread::scope(|scope| {
        let shared = &frames;
        let gate = &sync;
        let other = scope.spawn(move || {
            let mut link = open(&args[2], &args[3], port, false, false, gate).unwrap();
            let mut bins = vec![0u64; seconds];
            let mut hist = vec![0u64; 100002];
            let mut received = 0;
            let interval = env::var_os("PAIR_INTERVALS").is_some();
            let mut delay = vec![[0u64; 3]; if interval { seconds } else { 0 }];
            let mut snapshots = Vec::new();
            let mut next = 1;
            if env::var_os("PAIR_DIAG").is_some() {
                IDLE.set(Some((env::var_os("PAIR_ACTIVE").is_some(), 0, 0)));
            }
            let mut buffer = [0; epp::MAX_BUNDLE + 9];
            gate.wait();
            while let Ok((start, submitted)) = rx.recv() {
                link.receive_group(&mut buffer, |wire| {
                    assert_eq!(
                        wire,
                        shared[received % shared.len()].as_slice(),
                        "frame {received}"
                    );
                    let now = Instant::now();
                    if let Some(bin) = bins.get_mut((now - start).as_secs() as usize) {
                        *bin += 1;
                        if interval {
                            let index = (now - start).as_secs() as usize;
                            if index >= next {
                                snapshots.push((index, snapshot(start)));
                                next = index + 1;
                            }
                            let d = (now - submitted).as_nanos() as u64;
                            let [min, sum, max] = &mut delay[index];
                            if *bin == 1 || d < *min {
                                *min = d;
                            }
                            *sum += d;
                            *max = (*max).max(d);
                        }
                    }
                    hist[(now - submitted).as_micros().min(100001) as usize] += 1;
                    received += 1;
                })
                .unwrap();
            }
            let (_, empty, sleep_ns) = IDLE.get().unwrap_or_default();
            finished
                .send((received, bins, hist, empty, sleep_ns, delay, snapshots))
                .unwrap();
            gate.wait();
        });
        let mut link = open(&args[1], &args[3], port, true, true, &sync).unwrap();
        sync.wait();
        signal("ready");
        let rss = memory("VmRSS:");
        let before = cpu();
        let begin = Instant::now();
        let interval = env::var_os("PAIR_INTERVALS").is_some();
        let first = interval.then(|| snapshot(begin));
        let mut sent = 0;
        let mut repeats = 0;
        while begin.elapsed() < Duration::from_secs(seconds as u64) {
            tx.send((begin, Instant::now())).unwrap();
            let first = sent % frames.len();
            repeats += group(&mut link, sent, &frames[first..first + 4], width).unwrap();
            sent += 4;
        }
        drop(tx);
        let (received, bins, hist, empty, sleep_ns, delay, snapshots) = drained.recv().unwrap();
        let elapsed = begin.elapsed().as_nanos();
        let used = cpu() - before;
        let mut fields = String::new();
        if let Some(first) = first {
            let last = snapshot(begin);
            let mut points = vec![(0, first)];
            points.extend(snapshots);
            points.push((seconds, last));
            let values: Vec<[u64; 8]> = points
                .into_iter()
                .map(|(i, [ts, clock, bytes, rss, tasks, fds, written])| {
                    [i as u64, ts, clock, bytes, rss, tasks, fds, written]
                })
                .collect();
            fields = format!(r#","latency_ns":{delay:?},"samples":{values:?}"#);
        }
        assert_eq!(sent, received);
        let percentile = |p: usize| {
            let mut total = 0;
            hist.iter()
                .position(|v| {
                    total += *v as usize;
                    total * 100 >= p * sent
                })
                .unwrap()
        };
        let peak = memory("VmHWM:");
        let p50 = percentile(50);
        let p95 = percentile(95);
        signal(&format!("{{\"records\":{sent},\"elapsed_ns\":{elapsed},\"bins\":{bins:?},\"cpu_us\":{used},\"ready_kib\":{rss},\"peak_kib\":{peak},\"p50_us\":{p50},\"p95_us\":{p95},\"repeats\":{repeats},\"empty\":{empty},\"sleep_ns\":{sleep_ns}{fields}}}"));
        sync.wait();
        other.join().unwrap();
    });
}

// Run one paired transport trial and report failure to the caller.
fn main() {
    let args: Vec<_> = env::args().collect();
    if args.len() == 9 && args[4] == "stream" {
        return stream(&args);
    }
    assert_eq!(args.len(), 6);
    let epoch = now();
    let sync = Barrier::new(2);
    thread::scope(|s| {
        let other = s.spawn(|| endpoint(&args, false, &sync, epoch).unwrap());
        let tx = endpoint(&args, true, &sync, epoch).unwrap();
        let rx = other.join().unwrap();
        println!("{}", tx.end.max(rx.end).duration_since(tx.begin).as_nanos());
        if !tx.marks.is_empty() {
            println!("{} {} {}", tx.cpu_us, tx.idle_kib, memory("VmHWM:"));
            for (sent, accepted) in tx.marks.iter().zip(rx.marks) {
                println!(
                    "{}",
                    accepted.checked_duration_since(*sent).unwrap().as_nanos()
                );
            }
        }
    });
}
