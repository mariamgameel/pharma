#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use std::io::Write;
use std::net::{Ipv4Addr, SocketAddr, TcpStream};
use std::time::Duration;

const MAX_ESCPOS_PAYLOAD_BYTES: usize = 262_144;
const ALLOWED_PRINTER_PORTS: [u16; 3] = [9100, 9101, 9102];

fn is_rfc1918_private_lan(ip: Ipv4Addr) -> bool {
    if ip.is_loopback()
        || ip.is_link_local()
        || ip.is_multicast()
        || ip.is_unspecified()
        || ip.is_broadcast()
        || ip.is_documentation()
    {
        return false;
    }
    let octets = ip.octets();
    octets[0] == 10
        || (octets[0] == 172 && (16..=31).contains(&octets[1]))
        || (octets[0] == 192 && octets[1] == 168)
}

/// Send raw ESC/POS bytes (including Arabic GS v 0 raster + QR + drawer kick)
/// directly to a LAN thermal receipt printer (allowed ports: 9100, 9101, 9102).
#[tauri::command]
fn print_escpos_lan(printer_ip: String, port: u16, payload: Vec<u8>) -> Result<String, String> {
    let ip: Ipv4Addr = printer_ip
        .trim()
        .parse()
        .map_err(|_| format!("Invalid IPv4 printer address: {printer_ip}"))?;

    if !is_rfc1918_private_lan(ip) {
        return Err(format!(
            "Printer IP {ip} rejected: only RFC1918 private LAN addresses (10.0.0.0/8, 172.16.0.0/12, 192.168.0.0/16) are allowed"
        ));
    }

    if !ALLOWED_PRINTER_PORTS.contains(&port) {
        return Err(format!(
            "Printer port {port} rejected: only thermal printer ports 9100, 9101, 9102 are allowed"
        ));
    }

    if payload.len() > MAX_ESCPOS_PAYLOAD_BYTES {
        return Err(format!(
            "ESC/POS payload too large ({} bytes; maximum is {} bytes)",
            payload.len(),
            MAX_ESCPOS_PAYLOAD_BYTES
        ));
    }

    let addr = SocketAddr::from((ip, port));
    let mut stream = TcpStream::connect_timeout(&addr, Duration::from_secs(5))
        .map_err(|e| format!("Failed to connect to printer {addr}: {e}"))?;

    stream
        .write_all(&payload)
        .map_err(|e| format!("Failed writing ESC/POS payload: {e}"))?;
    stream.flush().map_err(|e| format!("Flush failed: {e}"))?;
    Ok(format!("Sent {} bytes to {}", payload.len(), addr))
}

fn main() {
    tauri::Builder::default()
        .invoke_handler(tauri::generate_handler![print_escpos_lan])
        .run(tauri::generate_context!())
        .expect("error while running Nexus PharmaOS POS desktop shell");
}
