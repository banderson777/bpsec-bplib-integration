// SPDX-License-Identifier: Apache-2.0
//! Paired CCSDS 133.1-B-3 host checks. Each implementation must
//! independently match the expected header and service indication.
use bpsec_bplib_rust::epp::{decapsulate, header, Protocol};
use std::ffi::c_uint;

#[link(name = "bplib_epp_cla")]
extern "C" {
    // Build the encapsulation header for the selected protocol and payload length.
    fn BP_EppHeader(out: *mut u8, epi: c_uint, size: usize) -> usize;
    // Validate packet framing and determine where the encapsulated payload starts.
    fn BP_EppOffset(packet: *const u8, size: usize, epi: c_uint) -> usize;
}

// Check the payload returned through the packet indication interface.
fn indication(packet: &[u8], p: Protocol, expected: Option<usize>) {
    // The C API borrows exactly packet.len() readable bytes.
    let offset = unsafe { BP_EppOffset(packet.as_ptr(), packet.len(), p as c_uint) };
    assert_eq!(offset, expected.unwrap_or(0), "C: {p:?} {}", packet.len());
    let got = decapsulate(packet, p);
    if let Some(n) = expected {
        assert_eq!(got.unwrap().unwrap(), &packet[n..]);
    } else {
        assert!(
            !matches!(got, Ok(Some(_))),
            "Rust submitted an invalid or idle packet"
        );
    }
}

// Check inclusive lengths for both service identifiers.
#[test]
fn inclusive_lengths_and_both_service_identifiers() {
    for p in [Protocol::Ltp, Protocol::Bundle] {
        // Published protocol fields plus independently constructed length bytes.
        let base = if p == Protocol::Ltp { 0xe4 } else { 0xf0 };
        for (n, wire) in [
            (1, vec![base + 1, 3]),
            (253, vec![base + 1, 255]),
            (254, vec![base + 2, 0, 1, 2]),
            (65531, vec![base + 2, 0, 255, 255]),
            (65532, vec![base + 3, 0, 0, 0, 0, 1, 0, 4]),
            (4294967287, vec![base + 3, 0, 0, 0, 255, 255, 255, 255]),
        ] {
            let mut c = [0x55; 8];
            let mut rust = [0xaa; 8];
            // Both functions receive an eight-byte writable header buffer.
            let k = unsafe { BP_EppHeader(c.as_mut_ptr(), p as c_uint, n) };
            let j = header(p, n, &mut rust).unwrap();
            assert_eq!(&c[..k], wire);
            assert_eq!(&rust[..j], wire);
            if n > 65532 {
                continue;
            }
            let mut packet = wire;
            packet.resize(n + k, 0xa5);
            indication(&packet, p, Some(k));
            indication(&packet[..packet.len() - 1], p, None);
            packet.push(0);
            indication(&packet, p, None);
        }
        for n in [0, 4294967288, usize::MAX] {
            let mut buf = [0; 8];
            // No data buffer is involved even at the u32 size boundary.
            assert_eq!(unsafe { BP_EppHeader(buf.as_mut_ptr(), p as c_uint, n) }, 0);
            assert!(header(p, n, &mut buf).is_err());
        }
    }
}

// Check protocol selection for all first octets with a one-byte payload.
#[test]
fn every_first_octet_with_one_payload_byte() {
    for p in [Protocol::Ltp, Protocol::Bundle] {
        for first in 0..=255u8 {
            let h = [1, 2, 4, 8][(first & 3) as usize];
            let mut packet = vec![0; h + 1];
            packet[0] = first;
            if h > 1 {
                packet[h - 1] = (h + 1) as u8;
            }
            packet[h] = 0x5a;
            let accept = match p {
                Protocol::Ltp => matches!(first, 0xe5..=0xe7),
                Protocol::Bundle => matches!(first, 0xf1..=0xf3),
            };
            indication(&packet, p, accept.then_some(h));
            for end in 0..h {
                indication(&packet[..end], p, None);
            }
        }
    }
}

// Check that ancillary fields and idle are not payload.
#[test]
fn ancillary_fields_and_idle_are_not_payload() {
    for p in [Protocol::Ltp, Protocol::Bundle] {
        indication(&[0xe0], p, None);
        assert!(decapsulate(&[0xe0], p).unwrap().is_none());
        let first = if p == Protocol::Ltp { 0xe7 } else { 0xf3 };
        for value in 0..=255 {
            let mut data = [first, value, 0, 0, 0, 0, 0, 9, 42];
            indication(&data, p, (value & 15 == 0).then_some(8));
            for i in [2, 3] {
                data[1] = 0;
                data[i] = value;
                indication(&data, p, (value == 0).then_some(8));
                data[i] = 0;
            }
        }
    }
}
