// SPDX-License-Identifier: Apache-2.0
//! Native rover and Australia record generation for the lunar cFE library.
use std::collections::{BTreeMap, BTreeSet};

// Read the requested scenario argument.
fn arg(out: &mut Vec<u8>, major: u8, value: u64) {
    let (additional, width) = match value {
        0..=23 => (value as u8, 0),
        24..=255 => (24, 1),
        256..=65535 => (25, 2),
        65536..=4294967295 => (26, 4),
        _ => (27, 8),
    };
    out.push(major + additional);
    out.extend_from_slice(&value.to_be_bytes()[8 - width..]);
}

// Construct the wire representation used by the peer.
fn encode(node: u8, kind: u8, data: &[u8]) -> Option<Vec<u8>> {
    if kind == b'T' && data.len() == 40 {
        let mut out = vec![0x86, node];
        for (i, field) in data.chunks_exact(8).enumerate() {
            let n = u64::from_be_bytes(field.try_into().ok()?);
            if i == 4 && n == u64::MAX {
                out.push(0xf6);
            } else {
                arg(&mut out, 0, n);
            }
        }
        return Some(out);
    }
    if kind != b'R' || data.is_empty() || data.len() > 512 * 9 || data.len() % 9 != 0 {
        return None;
    }
    let mut streams = BTreeMap::<u8, BTreeSet<u64>>::new();
    for row in data.chunks_exact(9) {
        if !(10..=12).contains(&row[0]) {
            return None;
        }
        streams
            .entry(row[0])
            .or_default()
            .insert(u64::from_be_bytes(row[1..].try_into().ok()?));
    }
    let mut out = vec![0x82, 14, 0xa1, 0, 0x80 + streams.len() as u8];
    for (suit, numbers) in streams {
        out.extend([0x83, 0x82, 2, 0x82, suit, 0]);
        let mut iter = numbers.into_iter();
        let mut prev = iter.next()?;
        arg(&mut out, 0, prev);
        let mut runs = vec![1u64];
        for n in iter {
            if n - prev == 1 {
                *runs.last_mut()? += 1;
            } else {
                runs.extend([n - prev - 1, 1]);
            }
            prev = n;
        }
        arg(&mut out, 128, runs.len() as u64);
        for n in runs {
            arg(&mut out, 0, n);
        }
    }
    Some(out)
}

/// # Safety
/// The private worker supplies distinct writable and readable slices of the given lengths.
#[no_mangle]
pub unsafe extern "C" fn lunar_record(
    out: *mut u8,
    capacity: usize,
    node: u8,
    kind: u8,
    data: *const u8,
    size: usize,
) -> usize {
    if out.is_null() || data.is_null() || size > 512 * 9 {
        return 0;
    }
    match encode(node, kind, std::slice::from_raw_parts(data, size)) {
        Some(bytes) if bytes.len() <= capacity => {
            std::ptr::copy_nonoverlapping(bytes.as_ptr(), out, bytes.len());
            bytes.len()
        }
        _ => 0,
    }
}
