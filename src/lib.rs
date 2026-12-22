#[cfg(not(all(target_os = "linux", target_arch = "x86_64")))]
compile_error!("VERSION descriptor flags require Linux x86_64");

#[cfg(all(target_os = "linux", target_arch = "x86_64"))]
pub mod domain;

#[cfg(all(target_os = "linux", target_arch = "x86_64"))]
pub mod linux_fs;

#[cfg(all(target_os = "linux", target_arch = "x86_64"))]
pub mod discovery;

#[cfg(all(target_os = "linux", target_arch = "x86_64"))]
pub mod presentation;

#[cfg(all(target_os = "linux", target_arch = "x86_64"))]
pub mod editor;

#[cfg(all(target_os = "linux", target_arch = "x86_64"))]
mod version;

#[cfg(all(target_os = "linux", target_arch = "x86_64"))]
pub use version::{banner_bytes, version};

pub fn prototype_message() -> &'static str {
    "Projivator native development prototype"
}

#[cfg(test)]
mod tests {
    use super::prototype_message;

    #[test]
    fn identifies_native_development_prototype() {
        assert_eq!(
            prototype_message(),
            "Projivator native development prototype"
        );
    }
}
