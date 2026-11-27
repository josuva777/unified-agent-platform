// Unified Agent Platform — Tauri v2 Lightweight Desktop Shell (<35 MB RAM)
// Connects to local control plane at http://127.0.0.1:8420 (Alt+Space Omni-Bar ready).

#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

fn main() {
    tauri::Builder::default()
        .run(tauri::generate_context!())
        .expect("error while running Unified Agent Studio");
}
