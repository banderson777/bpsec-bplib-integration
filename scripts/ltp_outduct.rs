//! Separate Linux loopback control for the cost of socket setup per LTP block.
use bpsec_bplib_rust::ltp::{self, Availability, Options, Outduct, Receiver};
use std::net::{Ipv4Addr, SocketAddrV4};
use std::time::{Duration, Instant};

const COUNT: usize = 4096;

/// Charge only the sender thread, including kernel time in its system calls.
fn cpu_ns() -> u64 {
    let mut value = libc::timespec {
        tv_sec: 0,
        tv_nsec: 0,
    };
    // SAFETY: the result points to a writable native timespec.
    assert_eq!(
        unsafe { libc::clock_gettime(libc::CLOCK_THREAD_CPUTIME_ID, &mut value) },
        0
    );
    value.tv_sec as u64 * 1_000_000_000 + value.tv_nsec as u64
}

/// Use independent sessions on a fixed peer with alternating small and large blocks.
fn sample(reuse: bool) {
    let mut rx = Receiver::bind(
        SocketAddrV4::new(Ipv4Addr::LOCALHOST, 0),
        Ipv4Addr::LOCALHOST,
        1,
    )
    .unwrap();
    let std::net::SocketAddr::V4(addr) = rx.local_addr().unwrap() else {
        unreachable!()
    };
    let o = Options {
        segment_bytes: 1024,
        checkpoint_ms: 1000,
        report_ms: 1000,
        ..Default::default()
    };
    rx.configure(o).unwrap();
    let mut tx = Outduct::new(addr, 1, false, o).unwrap();
    let sizes = [4300, 200];
    let bytes = [42; 4300];
    std::thread::scope(|scope| {
        let worker = scope.spawn(|| {
            for i in 0..COUNT {
                loop {
                    assert!(rx.wait_readable(Duration::from_secs(2)).unwrap());
                    if rx
                        .poll_burst(|block| {
                            assert_eq!(block, &bytes[..sizes[i % 2]]);
                            Ok(())
                        })
                        .unwrap()
                    {
                        break;
                    }
                }
            }
        });
        let wall = Instant::now();
        let before = cpu_ns();
        for i in 0..COUNT {
            let data = &bytes[..sizes[i % 2]];
            if reuse {
                tx.transfer_started(data, || Availability::Open, || {})
                    .unwrap();
            } else {
                ltp::transfer(addr, 1, data, false, o, || Availability::Open).unwrap();
            }
        }
        let cost = cpu_ns() - before;
        let elapsed = wall.elapsed().as_nanos();
        worker.join().unwrap();
        println!("{reuse},{COUNT},{cost},{elapsed}");
    });
}

// Run the outbound LTP test peer and report failure to the caller.
fn main() {
    println!("reuse,sessions,cpu_ns,elapsed_ns");
    for _ in 0..3 {
        for reuse in [false, true, true, false] {
            sample(reuse);
        }
    }
}
