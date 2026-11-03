//! Link the extension so the bundled FFmpeg provider resolves at runtime.
//!
//! The provider's shared libraries are installed next to `movix/_native.so`
//! (the ELF counterpart of the Windows DLL bundle that
//! `tools/native/build_native.py` copies), so the extension needs its own
//! directory on the runtime search path.  `$ORIGIN` stays literal here and is
//! resolved by the dynamic loader for the file that contains the entry.
//!
//! Windows does not need an equivalent: the package loader adds the extension
//! directory with `os.add_dll_directory` before importing the module.

fn main() {
    println!("cargo:rerun-if-changed=build.rs");
    if std::env::var("CARGO_CFG_TARGET_OS").as_deref() == Ok("linux") {
        println!("cargo:rustc-link-arg=-Wl,-rpath,$ORIGIN");
    }
}
