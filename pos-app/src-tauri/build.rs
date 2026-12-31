fn main() {
    // Listed commands need a permission: capabilities/start.json for the start page, till.rs for the till.
    let commands = tauri_build::AppManifest::new().commands(&[
        "print_escpos_lan",
        "current_address",
        "check_address",
        "open_till",
    ]);
    tauri_build::try_build(tauri_build::Attributes::new().app_manifest(commands)).expect("failed to run the build script");
}
