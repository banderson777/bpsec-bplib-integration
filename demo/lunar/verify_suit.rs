// SPDX-License-Identifier: Apache-2.0
//! Run from a fresh private test folder containing only public pins and the session.
use bpsec_crypto::bpk1::verify_relay;
use std::{fs, path::PathBuf};
// Run the source delivery checks and report failure to the caller.
fn main() {
    let root = PathBuf::from(std::env::var("T").unwrap());
    let pass = root.join("moon0/runtime");
    for k in ["session", "kem.pub", "sign.pub"] {
        fs::copy(pass.join("node2").join(k), k).unwrap();
    }
    let pkg = fs::read(pass.join("node11/pq.package")).unwrap();
    verify_relay(&pkg).unwrap();
    for index in [0, 4, 12, 24, 56, 88, 1176, 4484] {
        let mut bad = pkg.clone();
        bad[index] ^= 1;
        assert!(verify_relay(&bad).is_err());
    }
    assert!(verify_relay(&pkg[..4484]).is_err());
    for k in ["session", "kem.pub", "sign.pub"] {
        if k == "session" {
            let mut wrong = fs::read(k).unwrap();
            wrong[0] ^= 1;
            fs::write(k, wrong).unwrap();
        } else {
            let alg = if k == "kem.pub" {
                "ML-KEM-768"
            } else {
                "ML-DSA-65"
            };
            let key = std::process::Command::new("openssl")
                .args(["genpkey", "-algorithm", alg])
                .output()
                .unwrap();
            assert!(key.status.success());
            let mut pubkey = std::process::Command::new("openssl")
                .args(["pkey", "-pubout", "-out", k])
                .stdin(std::process::Stdio::piped())
                .spawn()
                .unwrap();
            std::io::Write::write_all(&mut pubkey.stdin.take().unwrap(), &key.stdout).unwrap();
            assert!(pubkey.wait().unwrap().success());
        }
        assert!(verify_relay(&pkg).is_err());
        fs::copy(pass.join("node2").join(k), k).unwrap();
    }
    verify_relay(&pkg).unwrap();
    println!("PASS original and 12 negative tests on BPK1 relay verification");
}
