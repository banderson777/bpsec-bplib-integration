// SPDX-License-Identifier: Apache-2.0
//! Keep a stream on its preferred visible contact unless its backlog is excessive.

/// # Safety
/// The caller supplies count contiguous serializer wait estimates in microseconds.
#[no_mangle]
pub unsafe extern "C" fn lunar_route(
    wait_us: *const u64,
    count: u32,
    stream: u32,
    tolerance_us: u64,
) -> u32 {
    if wait_us.is_null() || !(1..=7).contains(&count) {
        return u32::MAX;
    }
    let waits = std::slice::from_raw_parts(wait_us, count as usize);
    let preferred = (stream % count) as usize;
    let best = (0..waits.len()).min_by_key(|&i| waits[i]).unwrap();
    if waits[preferred] - waits[best] <= tolerance_us {
        preferred as u32
    } else {
        best as u32
    }
}
