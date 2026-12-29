use projivator::discovery::{DiscoveredProject, DiscoveryLimits, DiscoverySession};
use projivator::domain::ProjectAvailability;
use projivator::editor::{resolve_zed, validate_project};
use std::ffi::{OsStr, OsString};
use std::fs;
use std::io::ErrorKind;
use std::os::unix::ffi::OsStringExt;
use std::os::unix::fs::{DirBuilderExt, PermissionsExt, symlink};
use std::path::{Path, PathBuf};

struct Fixture(PathBuf);

impl Fixture {
    fn new(name: &str) -> Self {
        let path = Path::new(env!("CARGO_TARGET_TMPDIR"))
            .join(format!("editor-{name}-{}", std::process::id()));
        fs::DirBuilder::new().mode(0o700).create(&path).unwrap();
        Self(path)
    }

    fn home(&self) -> &Path {
        &self.0
    }

    fn dir(&self, name: &str, mode: u32) -> PathBuf {
        let path = self.0.join(name);
        fs::DirBuilder::new().mode(mode).create(&path).unwrap();
        fs::set_permissions(&path, fs::Permissions::from_mode(mode)).unwrap();
        path
    }

    fn setup_editor(&self) -> PathBuf {
        self.dir(".local", 0o700);
        self.dir(".local/bin", 0o775);
        self.dir(".local/zed.app", 0o755);
        self.dir(".local/zed.app/bin", 0o755);
        let target = self.0.join(".local/zed.app/bin/zed");
        fake_elf(&target);
        symlink(&target, self.0.join(".local/bin/zed")).unwrap();
        target
    }

    fn alias(&self) -> PathBuf {
        self.0.join(".local/bin/zed")
    }

    fn path(&self) -> OsString {
        std::env::join_paths([self.0.join(".local/bin"), self.0.join(".local/zed.app/bin")])
            .unwrap()
    }

    fn setup_project(&self) -> DiscoveredProject {
        let root = self.0.join("DevStudio/Projects/OpenSource");
        fs::create_dir_all(&root).unwrap();
        let name = OsString::from_vec(b"-project with space;\xff".to_vec());
        fs::create_dir(root.join(name)).unwrap();
        let mut session = DiscoverySession::new(1).unwrap();
        let mut snapshot = session
            .discover(self.home(), DiscoveryLimits::new(20).unwrap())
            .unwrap();
        snapshot.workspaces[0].projects.remove(0)
    }
}

impl Drop for Fixture {
    fn drop(&mut self) {
        // Tests only mutate permissions inside this owned private fixture.
        // Restore the one directory whose permissions a test may revoke.
        let local = self.0.join(".local");
        if fs::symlink_metadata(&local).is_ok_and(|m| m.is_dir()) {
            let _ = fs::set_permissions(&local, fs::Permissions::from_mode(0o700));
        }
        let _ = fs::remove_dir_all(&self.0);
    }
}

// Shape-only fixture: not a real executable, and never executed.
fn fake_elf(path: &Path) {
    let mut header = [0u8; 64];
    header[..7].copy_from_slice(b"\x7fELF\x02\x01\x01");
    header[16..18].copy_from_slice(&3u16.to_le_bytes());
    header[18..20].copy_from_slice(&62u16.to_le_bytes());
    header[20..24].copy_from_slice(&1u32.to_le_bytes());
    header[52..54].copy_from_slice(&64u16.to_le_bytes());
    fs::write(path, header).unwrap();
    fs::set_permissions(path, fs::Permissions::from_mode(0o755)).unwrap();
}

#[test]
fn only_known_path_sources_are_considered() {
    let f = Fixture::new("source");
    let target = f.setup_editor();
    let hostile = f.dir("project", 0o700);
    fake_elf(&hostile.join("zed"));
    let untrusted =
        std::env::join_paths([hostile, PathBuf::from(""), PathBuf::from(".local/bin")]).unwrap();
    assert_eq!(
        resolve_zed(f.home(), &untrusted).unwrap_err().kind(),
        ErrorKind::NotFound
    );
    let valid = resolve_zed(f.home(), &f.path()).unwrap();
    assert_eq!(valid.path(), target);
    assert_eq!(
        valid.revalidate(f.home(), &f.path()).unwrap().path(),
        target
    );
    assert!(resolve_zed(f.home(), OsStr::new(&"x".repeat(16385))).is_err());
    assert!(resolve_zed(f.home(), OsStr::new(&":".repeat(128))).is_err());
}

#[test]
fn missing_alias_may_fall_through_but_invalid_alias_may_not() {
    let f = Fixture::new("alias");
    let target = f.setup_editor();
    fs::remove_file(f.alias()).unwrap();
    assert_eq!(resolve_zed(f.home(), &f.path()).unwrap().path(), target);
    symlink("../zed.app/bin/zed", f.alias()).unwrap();
    assert!(resolve_zed(f.home(), &f.path()).is_err());
    fs::remove_file(f.alias()).unwrap();
    symlink(f.home().join("untrusted"), f.alias()).unwrap();
    assert!(resolve_zed(f.home(), &f.path()).is_err());
    fs::remove_file(f.alias()).unwrap();
    fs::create_dir(f.alias()).unwrap();
    assert!(resolve_zed(f.home(), &f.path()).is_err());
    fs::remove_dir(f.alias()).unwrap();
    symlink(&target, f.alias()).unwrap();
    fs::remove_file(&target).unwrap();
    assert_ne!(
        resolve_zed(f.home(), &f.path()).unwrap_err().kind(),
        ErrorKind::NotFound
    );
}

#[test]
fn unsafe_target_types_modes_and_format_are_rejected() {
    let f = Fixture::new("target");
    let target = f.setup_editor();
    fs::set_permissions(&target, fs::Permissions::from_mode(0o775)).unwrap();
    assert!(resolve_zed(f.home(), &f.path()).is_err());
    fs::set_permissions(&target, fs::Permissions::from_mode(0o644)).unwrap();
    assert!(resolve_zed(f.home(), &f.path()).is_err());
    fs::write(&target, b"#!/bin/sh\nexit 0\n").unwrap();
    fs::set_permissions(&target, fs::Permissions::from_mode(0o755)).unwrap();
    assert!(resolve_zed(f.home(), &f.path()).is_err());
    fs::remove_file(&target).unwrap();
    let other = f.home().join("other-elf");
    fake_elf(&other);
    symlink(&other, &target).unwrap();
    assert!(resolve_zed(f.home(), &f.path()).is_err());
    fs::remove_file(&target).unwrap();
    assert!(
        std::process::Command::new("/usr/bin/mkfifo")
            .arg(&target)
            .status()
            .unwrap()
            .success()
    );
    assert!(resolve_zed(f.home(), &f.path()).is_err());
}

#[test]
fn private_ancestor_and_target_directory_policy() {
    let f = Fixture::new("ancestors");
    f.setup_editor();
    let local = f.home().join(".local");
    fs::set_permissions(&local, fs::Permissions::from_mode(0o750)).unwrap();
    assert!(resolve_zed(f.home(), &f.path()).is_err());
    fs::set_permissions(&local, fs::Permissions::from_mode(0o700)).unwrap();
    let app = local.join("zed.app");
    fs::set_permissions(&app, fs::Permissions::from_mode(0o775)).unwrap();
    assert!(resolve_zed(f.home(), &f.path()).is_err());
    fs::set_permissions(&app, fs::Permissions::from_mode(0o755)).unwrap();
    let moved = local.join("renamed");
    fs::rename(&app, &moved).unwrap();
    symlink(&moved, &app).unwrap();
    assert!(resolve_zed(f.home(), &f.path()).is_err());
}

#[test]
fn alias_permissions_are_checked_again_before_dispatch() {
    let f = Fixture::new("alias-modes");
    f.setup_editor();
    let bin = f.home().join(".local/bin");
    for mode in [0o755, 0o775] {
        fs::set_permissions(&bin, fs::Permissions::from_mode(mode)).unwrap();
        let pinned = resolve_zed(f.home(), &f.path()).unwrap();
        for unsafe_mode in [0o757, 0o777] {
            fs::set_permissions(&bin, fs::Permissions::from_mode(unsafe_mode)).unwrap();
            assert!(resolve_zed(f.home(), &f.path()).is_err());
            assert!(pinned.revalidate(f.home(), &f.path()).is_err());
        }
    }
    fs::set_permissions(&bin, fs::Permissions::from_mode(0o775)).unwrap();
    fs::set_permissions(f.home().join(".local"), fs::Permissions::from_mode(0o755)).unwrap();
    assert!(resolve_zed(f.home(), &f.path()).is_err());
}

#[test]
fn replacements_invalidate_a_pinned_observation() {
    let f = Fixture::new("replacement");
    let target = f.setup_editor();
    let original = resolve_zed(f.home(), &f.path()).unwrap();
    fs::rename(&target, target.with_extension("old")).unwrap();
    fake_elf(&target);
    assert!(original.revalidate(f.home(), &f.path()).is_err());
    let fresh = resolve_zed(f.home(), &f.path()).unwrap();
    fs::remove_file(f.alias()).unwrap();
    symlink(&target, f.alias()).unwrap();
    assert!(fresh.revalidate(f.home(), &f.path()).is_err());
    let fresh = resolve_zed(f.home(), &f.path()).unwrap();
    fs::set_permissions(&target, fs::Permissions::from_mode(0o555)).unwrap();
    assert!(fresh.revalidate(f.home(), &f.path()).is_err());
}

#[test]
fn project_revalidation_preserves_bytes_and_rejects_replacement() {
    let f = Fixture::new("project");
    let mut selected = f.setup_project();
    let path = selected.project.path().to_path_buf();
    let validated = validate_project(f.home(), &selected).unwrap();
    assert_eq!(validated.path().as_os_str(), path.as_os_str());
    assert_eq!(validated.identity().unwrap(), selected.identity);
    selected
        .project
        .record_availability(ProjectAvailability::Conflict);
    assert!(validate_project(f.home(), &selected).is_err());
    selected
        .project
        .record_availability(ProjectAvailability::Unknown);
    let original = path.with_file_name("original");
    fs::rename(&path, &original).unwrap();
    assert!(validate_project(f.home(), &selected).is_err());
    fs::create_dir(&path).unwrap();
    assert!(validate_project(f.home(), &selected).is_err());
    fs::remove_dir(&path).unwrap();
    symlink(&original, &path).unwrap();
    assert!(validate_project(f.home(), &selected).is_err());
    assert_eq!(validated.identity().unwrap(), selected.identity);
}

#[test]
fn project_access_is_checked_again_after_discovery() {
    let f = Fixture::new("access");
    let selected = f.setup_project();
    let path = selected.project.path();
    // Reference campaign runs as the ordinary user, not root.
    for mode in [0o400, 0o100, 0o000] {
        fs::set_permissions(path, fs::Permissions::from_mode(mode)).unwrap();
        let result = validate_project(f.home(), &selected);
        fs::set_permissions(path, fs::Permissions::from_mode(0o700)).unwrap();
        assert_eq!(result.unwrap_err().kind(), ErrorKind::PermissionDenied);
    }
    assert!(validate_project(f.home(), &selected).is_ok());
}
