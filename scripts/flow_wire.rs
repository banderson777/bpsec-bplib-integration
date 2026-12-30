// SPDX-License-Identifier: Apache-2.0
//! Interoperate with the LTP-enabled C bridge using only public fixture keys.
use bpsec_bplib_rust::{
    bpsec::{protect_for_pair, unprotect_for_pair, EndpointPair},
    bundle::{Bundle, Ipn},
    crypto::SoftwareCryptoProvider,
};

#[link(name = "bplib_bsl_security")]
extern "C" {
    // Select a sender or receiver and install its role-specific fixture keys.
    fn BPLib_BSL_FlowInit(
        flow: *const std::ffi::c_char,
        slot: u32,
        aes: *const u8,
        up: *const u8,
        down: *const u8,
    ) -> i32;
    // Transform a complete bundle into the supplied bounded output buffer.
    fn BPLib_BSL_SecurityTransform(
        protect: bool,
        input: *const u8,
        size: usize,
        output: *mut u8,
        capacity: usize,
        written: *mut usize,
    ) -> i32;
    // Release the active profile before switching endpoint roles.
    fn BPLib_BSL_SecurityClose();
}

// Use a fresh C profile for each direction. The C bridge owns one profile per process.
fn transform(protect: bool, input: &[u8]) -> Option<Vec<u8>> {
    let mut out = vec![0; 4096];
    let mut size = 0;
    let hop = [2; 64];
    let missing = std::ptr::null();
    let (slot, up, down) = if protect {
        (1, missing, hop.as_ptr())
    } else {
        (5, hop.as_ptr(), missing)
    };
    // SAFETY: the fixed C string and keys live through initialization. The bridge
    // copies keys. Buffers do not overlap, and their actual capacities are passed.
    unsafe {
        assert_eq!(
            BPLib_BSL_FlowInit(c"101,4021".as_ptr(), slot, [6; 32].as_ptr(), up, down),
            0
        );
        let rc = BPLib_BSL_SecurityTransform(
            protect,
            input.as_ptr(),
            input.len(),
            out.as_mut_ptr(),
            out.len(),
            &mut size,
        );
        BPLib_BSL_SecurityClose();
        if rc != 0 {
            assert_eq!(size, 0);
            return None;
        }
    }
    assert!(size > 0 && size <= out.len());
    out.truncate(size);
    Some(out)
}

// Check both producers, then change the destination without changing the shared key.
fn main() {
    let key = SoftwareCryptoProvider::relay_vectors().1;
    let pair = EndpointPair::nodes(101, 4021).unwrap();
    let wrong = EndpointPair::nodes(101, 4022).unwrap();
    let (source, destination) = pair.endpoints();
    let bundle = Bundle {
        source,
        destination,
        report_to: Some(Ipn(0, 0)),
        creation_time_ms: 100,
        sequence: 1,
        lifetime_ms: 60000,
        payload: b"policy",
    };
    let plain = bundle.encode_with_block_crcs();
    let c_wire = transform(true, &plain).expect("C protection");
    let rust_plain = unprotect_for_pair(&key, &c_wire, pair).expect("Rust reception");
    assert_eq!(Bundle::decode(&rust_plain).unwrap(), bundle);
    assert!(unprotect_for_pair(&key, &c_wire, wrong).is_err());
    let rust_wire = protect_for_pair(&key, &plain, pair).unwrap();
    let c_plain = transform(false, &rust_wire).expect("C reception");
    assert_eq!(Bundle::decode(&c_plain).unwrap(), bundle);
    let other = Bundle {
        destination: wrong.endpoints().1,
        ..bundle
    }
    .encode_with_block_crcs();
    assert!(transform(false, &protect_for_pair(&key, &other, wrong).unwrap()).is_none());
    println!("Both directions recovered the application data and rejected a different destination");
}
