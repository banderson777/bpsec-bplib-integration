// SPDX-License-Identifier: Apache-2.0
//! Offline durability and identity checks for the noncustodial crew handoff.
use bpsec_bplib_rust::host_custody::Store;
use std::path::Path;

// Run the handover validation and report failure to the caller.
fn main() {
    let inbox = Path::new("crew-in.db");
    let outbox = Path::new("crew-out.db");
    assert!(!inbox.exists() && !outbox.exists(), "use an empty scratch directory");
    let mut frame = [7u8; 32];
    let first = Store::open(inbox).unwrap();
    first.admit_crew_transit(&frame).unwrap();
    let timestamp = first.receipt_time_ms(&frame).unwrap().unwrap();
    drop(first);
    let input = Store::open(inbox).unwrap();
    let output = Store::open(outbox).unwrap();
    input.admit_crew_transit(&frame).unwrap();
    frame[30] ^= 1;
    assert!(input.admit_crew_transit(&frame).is_err());
    frame[30] ^= 1;
    assert!(input.try_flush_report_handoff(&output).unwrap());
    assert!(output.is_pending(&frame).unwrap());
    assert_eq!(output.receipt_time_ms(&frame).unwrap(), Some(timestamp));
    assert!(!input.try_flush_report_handoff(&output).unwrap());
    output.release_local(&frame).unwrap();
    input.admit_crew_transit(&frame).unwrap();
    assert!(!input.try_flush_report_handoff(&output).unwrap());
    assert!(!output.is_pending(&frame).unwrap());
    println!("PASS durable handoff, receipt age, replay and ID conflict");
}
