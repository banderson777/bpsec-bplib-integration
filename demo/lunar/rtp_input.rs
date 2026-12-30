// SPDX-License-Identifier: Apache-2.0
//! Receive one ordered loopback RTP/UDP session into the C/Rust BPD1 input queue.
//! Lab source: run in the source node directory. No media keys enter this adapter.
use std::{
    fs, io,
    net::UdpSocket,
    os::{fd::AsFd, unix::net::UnixDatagram},
    path::Path,
    time::{Duration, Instant},
};

// Make the prepared result visible to the consumer.
fn publish(n: u32, session: &[u8], payload: &[u8]) -> io::Result<()> {
    let eof = payload.is_empty();
    let mut data = Vec::with_capacity(40 + payload.len());
    data.extend_from_slice(if eof { b"BPE1" } else { b"BPD1" });
    data.extend_from_slice(session);
    for v in [
        n,
        0,
        if eof { 0 } else { 1 },
        if eof { n } else { 0 },
        payload.len() as u32,
    ] {
        data.extend_from_slice(&v.to_be_bytes());
    }
    data.extend_from_slice(payload);
    fs::write("input/live.tmp", data)?;
    fs::rename("input/live.tmp", format!("input/{n:08}.adu"))
}

// Run the RTP input adapter and report failure to the caller.
fn main() -> Result<(), Box<dyn std::error::Error>> {
    let session = fs::read("session")?;
    let budget: u64 = std::env::args().nth(1).unwrap_or("60".into()).parse()?;
    if session.len() != 16
        || !(1..=500).contains(&budget)
        || Path::new("input/00000000.adu").exists()
    {
        return Err("invalid run".into());
    }
    let suit = match std::env::var("SUIT_INDEX") {
        Ok(s) if matches!(s.as_str(), "1" | "2" | "3") => s.parse::<u16>()?,
        Err(std::env::VarError::NotPresent) => 0,
        _ => return Err("invalid suit".into()),
    };
    // A dedicated local pair provides backpressure across large keyframe bursts.
    let timeout = Some(Duration::from_millis(5));
    let local = std::env::var("LUNAR_LOCAL_RTP").as_deref() == Ok("1");
    let (datagram, udp) = if local {
        let socket = UnixDatagram::from(io::stdin().as_fd().try_clone_to_owned()?);
        socket.peer_addr()?;
        socket.set_read_timeout(timeout)?;
        (Some(socket), None)
    } else {
        let socket = UdpSocket::bind(("127.0.0.1", 46720 + 2 * suit))?;
        socket.set_read_timeout(timeout)?;
        (None, Some(socket))
    };
    let mut pkt = [0; 1501];
    let mut batch = Vec::with_capacity(7580);
    let crew = std::env::var("LUNAR_CREW").as_deref() == Ok("3");
    let mut seq = [None; 3];
    let mut peer = [None; 3];
    let mut n = 0;
    let mut last = Instant::now();
    let mut started = last;
    fs::write("input/ready", [])?;
    loop {
        let mut end = false;
        let received = match (&datagram, &udp) {
            (Some(pair), _) => pair.recv(&mut pkt).map(|size| (size, None)),
            (_, Some(socket)) => socket
                .recv_from(&mut pkt)
                .map(|(size, addr)| (size, Some(addr))),
            _ => unreachable!(),
        };
        let len = match received {
            Ok((size, addr)) => {
                if !(13..=1500).contains(&size) || pkt[0] != 0x80 || pkt[1] & 127 != 96 {
                    return Err("unexpected RTP profile".into());
                }
                let source = u32::from_be_bytes(pkt[8..12].try_into()?);
                if suit != 0 && source != 1000 + u32::from(suit) {
                    return Err("incorrect camera for suit".into());
                }
                let channel = match (crew, source) {
                    (false, _) => 0,
                    (true, 1001..=1003) => (source - 1001) as usize,
                    _ => return Err("unregistered camera".into()),
                };
                let id = (addr, source);
                let cur = u16::from_be_bytes([pkt[2], pkt[3]]);
                if peer[channel].as_ref().is_some_and(|p| p != &id)
                    || seq[channel].is_some_and(|s| s != cur)
                {
                    return Err("RTP source or sequence changed".into());
                }
                seq[channel] = Some(cur.wrapping_add(1));
                peer[channel] = Some(id);
                last = Instant::now();
                size
            }
            Err(e)
                if matches!(
                    e.kind(),
                    io::ErrorKind::WouldBlock | io::ErrorKind::TimedOut
                ) =>
            {
                if last.elapsed() > Duration::from_secs(10) {
                    return Err("RTP stalled".into());
                }
                end = Path::new("input/stop").exists();
                0
            }
            Err(e) => return Err(e.into()),
        };
        if !batch.is_empty()
            && (end
                || batch.len() + len + 2 > 7580
                || started.elapsed() >= Duration::from_millis(budget))
        {
            if n >= 100000 {
                return Err("segment limit".into());
            }
            publish(n, &session, &batch)?;
            batch.clear();
            n += 1;
        }
        if end {
            if n == 0 {
                return Err("empty stream".into());
            }
            publish(n, &session, &[])?;
            fs::write("input/eof", n.to_string())?;
            return Ok(());
        }
        if len > 0 {
            if batch.is_empty() {
                started = Instant::now()
            }
            batch.extend_from_slice(&(len as u16).to_be_bytes());
            batch.extend_from_slice(&pkt[..len]);
        }
    }
}
