// SPDX-License-Identifier: Apache-2.0
// The caller owns the full received slice for this synchronous call.
#[no_mangle]
unsafe extern "C" fn Agency_Check(p: *const u8, len: usize, source: u32, dest: u32) -> bool {
    let wire = std::slice::from_raw_parts(p, len);
    match bpsec_bplib_rust::bpsec::protected_custody_metadata(wire) {
        Ok(packet) => packet.source.0 == u64::from(source) && packet.destination.0 == u64::from(dest),
        Err(error) => {
            eprintln!("Agency Rust bundle validation failed: {error}");
            false
        }
    }
}
