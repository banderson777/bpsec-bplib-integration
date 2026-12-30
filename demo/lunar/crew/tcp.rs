// SPDX-License-Identifier: Apache-2.0
// Compile against the same TCPCLv4 session code as the Rust BPNode.
#[allow(dead_code)]
mod memory;
#[allow(dead_code)]
mod tcpcl;
use std::{net::TcpStream, os::fd::FromRawFd, time::Duration};

// Hold peer and transport state for one contact.
struct Link {
    stream: TcpStream,
    local: tcpcl::SessionInit,
    peer: tcpcl::SessionInit,
    sequence: u64,
}

// All entry points are confined to one owner thread in aux.c.
#[no_mangle]
unsafe extern "C" fn connect_link(fd: i32, node: u8, remote: u8, active: bool) -> *mut Link {
    let mut stream = TcpStream::from_raw_fd(fd);
    let timeout = Some(Duration::from_secs(2));
    if stream.set_read_timeout(timeout).is_err() || stream.set_write_timeout(timeout).is_err() {
        return std::ptr::null_mut();
    }
    let local = tcpcl::SessionInit {
        keepalive_seconds: 0,
        segment_mru: 16384,
        transfer_mru: 16384,
        node_id: format!("ipn:{node}.0"),
    };
    let Ok(peer) = tcpcl::handshake(&mut stream, active, &local) else {
        return std::ptr::null_mut();
    };
    if peer.node_id != format!("ipn:{remote}.0") {
        return std::ptr::null_mut();
    }
    Box::into_raw(Box::new(Link {
        stream,
        local,
        peer,
        sequence: 0,
    }))
}

// Serialize the current data extent and update send progress after submission.
#[no_mangle]
unsafe extern "C" fn transmit(link: &mut Link, data: *const u8, size: usize) -> bool {
    let bytes = std::slice::from_raw_parts(data, size);
    let id = link.sequence;
    link.sequence += 1;
    tcpcl::send_single_segment(&mut link.stream, &link.peer, id, bytes).is_ok()
}

// Read the next framed unit from this connection.
#[no_mangle]
unsafe extern "C" fn receive_link(link: &mut Link, out: *mut u8, capacity: usize) -> usize {
    match tcpcl::receive_single_segment(&mut link.stream, &link.local, capacity) {
        Ok((_, bytes)) if bytes.len() <= capacity => {
            std::ptr::copy_nonoverlapping(bytes.as_ptr(), out, bytes.len());
            bytes.len()
        }
        _ => 0,
    }
}

// Release the connection after the exchange ends.
#[no_mangle]
unsafe extern "C" fn close_link(link: *mut Link) {
    drop(Box::from_raw(link));
}
