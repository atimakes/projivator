use std::fs::{File, OpenOptions};
use std::io::Read;
use std::os::fd::AsRawFd;
use std::os::unix::fs::{MetadataExt, OpenOptionsExt};
use std::path::{Component, Path};

const LIMIT: u64 = 1024 * 1024;

// Linux x86_64 UAPI (asm-generic/fcntl.h). lib.rs gates this entire module.
const O_PATH: i32 = 0o10000000;
const O_NOFOLLOW: i32 = 0o400000;
const O_NONBLOCK: i32 = 0o4000;

/// Read VERSION relative to the resolved development executable, never the cwd.
/// Requires Linux x86_64 with accessible /proc/self/fd. Fail closed otherwise.
pub fn version() -> Option<String> {
    let exe = std::env::current_exe().ok()?;
    let root = exe.parent()?.parent()?.parent()?;
    if !matches!(
        exe.strip_prefix(root).ok()?.to_str()?,
        "target/debug/projivator" | "target/release/projivator"
    ) {
        return None;
    }
    read_version(&root.join("VERSION"))
}

fn descriptor_path(file: &File) -> String {
    format!("/proc/self/fd/{}", file.as_raw_fd())
}

fn read_version(path: &Path) -> Option<String> {
    // Pin each component without following filesystem symlinks or opening devices
    // for I/O. Only the kernel's own descriptor links are followed intentionally.
    let mut pinned = File::open("/").ok()?;
    for component in path.components().skip(1) {
        let Component::Normal(name) = component else {
            return None;
        };
        pinned = OpenOptions::new()
            .read(true)
            .custom_flags(O_PATH | O_NOFOLLOW)
            .open(Path::new(&descriptor_path(&pinned)).join(name))
            .ok()?;
    }
    let original = pinned.metadata().ok()?;
    if !original.is_file() || original.len() > LIMIT {
        return None;
    }

    let file = OpenOptions::new()
        .read(true)
        .custom_flags(O_NONBLOCK)
        .open(descriptor_path(&pinned))
        .ok()?;
    let actual = file.metadata().ok()?;
    if !actual.is_file() || (actual.dev(), actual.ino()) != (original.dev(), original.ino()) {
        return None;
    }

    // Pinning prevents pathname substitution, not concurrent in-place writes.
    let mut text = String::new();
    let count = file.take(LIMIT + 1).read_to_string(&mut text).ok()?;
    if count as u64 > LIMIT || text.pop() != Some('\n') || !valid_semver(&text) {
        return None;
    }
    Some(text)
}

fn numeric(s: &str) -> bool {
    !s.is_empty() && (s == "0" || !s.starts_with('0')) && s.bytes().all(|b| b.is_ascii_digit())
}

fn identifiers(s: &str, prerelease: bool) -> bool {
    s.split('.').all(|id| {
        !id.is_empty()
            && id.bytes().all(|b| b.is_ascii_alphanumeric() || b == b'-')
            && (!prerelease || !id.bytes().all(|b| b.is_ascii_digit()) || numeric(id))
    })
}

fn valid_semver(mut s: &str) -> bool {
    if let Some((prefix, build)) = s.split_once('+') {
        if !identifiers(build, false) {
            return false;
        }
        s = prefix;
    }
    if let Some((core, pre)) = s.split_once('-') {
        if !identifiers(pre, true) {
            return false;
        }
        s = core;
    }
    let mut parts = s.split('.');
    (0..3).all(|_| parts.next().is_some_and(numeric)) && parts.next().is_none()
}

#[cfg(test)]
mod tests {
    use super::valid_semver;

    #[test]
    fn historical_semver_cases() {
        // The two candidate tables in tests/test-projivator.sh, in original order.
        let valid: [&str; 17] = [
            "0.0.0",
            "0.1.0",
            "0.1.0-dev",
            "1.2.3",
            "10.20.30",
            "1.0.0-alpha",
            "1.0.0-alpha.1",
            "1.0.0-beta.2",
            "1.0.0-rc.1",
            "1.0.0-0",
            "1.0.0-01a",
            "1.0.0-alpha-beta",
            "1.0.0+build.42",
            "1.0.0+001",
            "1.0.0-rc.1+build.007",
            "1.0.0--",
            "999999999999999999999.0.0",
        ];
        let invalid: [&str; 22] = [
            "",
            "1",
            "1.2",
            "1.2.3.4",
            "v1.2.3",
            "01.2.3",
            "1.02.3",
            "1.2.03",
            "-1.2.3",
            "1.2.3-",
            "1.2.3+",
            "1.2.3-01",
            "1.2.3-alpha.01",
            "1.2.3-alpha..1",
            "1.2.3-alpha.",
            "1.2.3+build..42",
            "1.2.3+build+42",
            "1.2.3-dev_test",
            "1.2.3-ä",
            " 1.2.3",
            "1.2.3 ",
            "1.2.3/dev",
        ];
        for value in valid {
            assert!(valid_semver(value), "{value:?}");
        }
        for value in invalid {
            assert!(!valid_semver(value), "{value:?}");
        }
    }

    #[test]
    fn preserves_long_numbers_and_identifier_rules() {
        let n = "9".repeat(65536);
        assert!(valid_semver(&format!("{n}.{n}.{n}-{n}.01a+001")));
    }
}
