// SPDX-License-Identifier: Apache-2.0
//! Run only from an empty scratch directory. Copy public relay pins, never keys.
use bpsec_crypto::bpk1::verify_suit;
use std::{fs, path::PathBuf};

// Run the crew delivery checks and report failure to the caller.
fn main() {
    let runtime = PathBuf::from(std::env::args().nth(1).unwrap());
    for id in 10..=12 {
        let dir = format!("suit{id}");
        fs::create_dir(&dir).unwrap();
        for pin in ["sign.pub", "kem.pub", "session"] {
            let file = PathBuf::from(&dir).join(pin);
            fs::copy(runtime.join("node2").join(&file), file).unwrap();
        }
    }
    for id in 10..=12 {
        let pkg = fs::read(runtime.join(format!("node11/suit{id}/pq.package"))).unwrap();
        verify_suit(&pkg, id).unwrap();
        for other in [10, 11, 12, 13] {
            if other != id {
                assert!(verify_suit(&pkg, other).is_err());
            }
        }
        for pos in [4, 6, 8, 24, 56, 88, 1176, 4484] {
            let mut bad = pkg.clone();
            bad[pos] ^= 1;
            assert!(verify_suit(&bad, id).is_err());
        }
        assert!(verify_suit(&pkg[..4484], id).is_err());
        for pin in ["sign.pub", "kem.pub", "session"] {
            let file = format!("suit{id}/{pin}");
            let original = fs::read(&file).unwrap();
            fs::copy(format!("suit{}/{pin}", if id == 10 { 11 } else { 10 }), &file).unwrap();
            assert!(verify_suit(&pkg, id).is_err());
            fs::write(file, original).unwrap();
        }
        verify_suit(&pkg, id).unwrap();
    }
    println!("Rust PASS 3 originals, 45 rejections, 3 restored");
}
