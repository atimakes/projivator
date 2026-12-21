use projivator::discovery::{DiscoveryLimits, DiscoverySession, WorkspaceStatus};
use projivator::domain::{Category, ProjectAvailability, WorkspaceRoot, WorkspaceRootId};
use projivator::linux_fs::HomeAnchor;
use std::ffi::{OsStr, OsString};
use std::fs::{self, DirBuilder, Permissions};
use std::os::unix::ffi::{OsStrExt, OsStringExt};
use std::os::unix::fs::{DirBuilderExt, PermissionsExt, symlink};
use std::path::{Path, PathBuf};
use std::process::Command;

struct Fixture(PathBuf);
impl Fixture {
    fn new(name: &str) -> Self {
        let root = Path::new(env!("CARGO_TARGET_TMPDIR"))
            .join(format!("m4-e-{}-{name}", std::process::id()));
        DirBuilder::new().mode(0o700).create(&root).unwrap();
        Self(root)
    }
    fn open(&self) -> PathBuf {
        self.0.join("DevStudio/Projects/OpenSource")
    }
}
impl Drop for Fixture {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

/// Independent order-and-content oracle. Compare complete raw byte values.
fn exact_names(actual: &[Vec<u8>], expected: &[&[u8]]) -> bool {
    actual.len() == expected.len() && actual.iter().zip(expected).all(|(a, b)| a.as_slice() == *b)
}

#[test]
fn oracle_rejects_incomplete_duplicated_or_reordered_results() {
    let expected = [b"Alpha".as_slice(), b"Beta".as_slice()];
    let good = vec![b"Alpha".to_vec(), b"Beta".to_vec()];
    assert!(exact_names(&good, &expected));
    assert!(!exact_names(&[], &expected));
    assert!(!exact_names(&[b"Alpha".to_vec()], &expected));
    assert!(!exact_names(
        &[b"Beta".to_vec(), b"Alpha".to_vec()],
        &expected
    ));
    assert!(!exact_names(
        &[b"Alpha".to_vec(), b"Alpha".to_vec()],
        &expected
    ));
}

#[test]
fn special_files_and_names_are_handled_without_code_execution() {
    let fixture = Fixture::new("special");
    let open = fixture.open();
    fs::create_dir_all(open.join("Plain")).unwrap();
    fs::create_dir(open.join("Restricted")).unwrap();
    fs::create_dir(open.join(".hidden")).unwrap();
    let raw = OsString::from_vec(b"raw-\x1b[2J\n\r\t-\xff".to_vec());
    fs::create_dir(open.join(&raw)).unwrap();
    let metadata_script = open.join("metadata.sh");
    fs::write(&metadata_script, b"#!/bin/sh\n: > \"$0.executed\"\n").unwrap();
    fs::set_permissions(&metadata_script, Permissions::from_mode(0o700)).unwrap();
    let nested_script = open.join("Plain/build.sh");
    fs::write(&nested_script, b"#!/bin/sh\n: > \"$0.executed\"\n").unwrap();
    fs::set_permissions(&nested_script, Permissions::from_mode(0o700)).unwrap();
    symlink("loop", open.join("loop")).unwrap();
    assert!(
        Command::new("/usr/bin/mkfifo")
            .arg(open.join("fifo"))
            .status()
            .unwrap()
            .success()
    );
    fs::set_permissions(open.join("Restricted"), Permissions::from_mode(0o000)).unwrap();
    let outcome = DiscoverySession::new(1)
        .unwrap()
        .discover(&fixture.0, DiscoveryLimits::new(100).unwrap());
    // Restore before assertions and cleanup.
    fs::set_permissions(open.join("Restricted"), Permissions::from_mode(0o700)).unwrap();
    let snapshot = outcome.unwrap();
    assert!(!open.join("metadata.sh.executed").exists());
    assert!(!open.join("Plain/build.sh.executed").exists());
    let report = &snapshot.workspaces[0];
    assert_eq!(report.status, WorkspaceStatus::Complete);
    assert_eq!(report.counts.examined, 7);
    assert_eq!(report.counts.filtered, 3);
    assert_eq!(report.counts.security_rejected, 1);
    let actual: Vec<_> = report
        .projects
        .iter()
        .map(|item| item.project.name().as_bytes().to_vec())
        .collect();
    assert!(exact_names(
        &actual,
        &[b"Plain", b"Restricted", raw.as_bytes()]
    ));
    // O_PATH did not establish final access or launch authority.
    assert!(
        report
            .projects
            .iter()
            .all(|item| item.project.availability() == ProjectAvailability::Unknown)
    );
}

#[test]
fn pinned_workspace_stream_does_not_follow_replacement_link() {
    let fixture = Fixture::new("replacement");
    let open = fixture.open();
    fs::create_dir_all(open.join("Original")).unwrap();
    let replacement = fixture.0.join("replacement");
    fs::create_dir_all(replacement.join("Untrusted")).unwrap();
    let root = WorkspaceRoot::new(
        WorkspaceRootId::new(1).unwrap(),
        Category::OpenSource,
        open.clone(),
    )
    .unwrap();
    let anchor = HomeAnchor::open(&fixture.0).unwrap();
    let pinned = anchor.open_workspace(&root).unwrap();
    let before = pinned
        .open_project(OsStr::new("Original"))
        .unwrap()
        .identity()
        .unwrap();
    fs::rename(&open, open.with_file_name("OldOpenSource")).unwrap();
    symlink(&replacement, &open).unwrap();
    let names = pinned
        .names()
        .unwrap()
        .collect::<Result<Vec<_>, _>>()
        .unwrap();
    assert_eq!(names, vec![OsString::from("Original")]);
    assert_eq!(
        pinned
            .open_project(OsStr::new("Original"))
            .unwrap()
            .identity()
            .unwrap(),
        before
    );
    assert_eq!(
        pinned
            .open_project(OsStr::new("Untrusted"))
            .unwrap_err()
            .raw_os_error(),
        Some(2)
    );
    // Re-resolving the current configured path must refuse the link.
    assert_eq!(
        anchor.open_workspace(&root).unwrap_err().raw_os_error(),
        Some(40)
    );
}

#[test]
fn entry_budget_includes_filtered_and_rejected_entries() {
    let fixture = Fixture::new("mixed-budget");
    let open = fixture.open();
    fs::create_dir_all(open.join("Valid")).unwrap();
    fs::create_dir(open.join(".hidden")).unwrap();
    fs::write(open.join("file"), b"fixture").unwrap();
    symlink("Valid", open.join("alias")).unwrap();
    let mut session = DiscoverySession::new(1).unwrap();
    let short = session
        .discover(&fixture.0, DiscoveryLimits::new(3).unwrap())
        .unwrap();
    assert_eq!(short.workspaces[0].status, WorkspaceStatus::Incomplete);
    assert_eq!(short.workspaces[0].counts.examined, 3);
    assert!(short.workspaces[0].counts.budget_exhausted);
    let complete = session
        .discover(&fixture.0, DiscoveryLimits::new(4).unwrap())
        .unwrap();
    assert_eq!(complete.workspaces[0].status, WorkspaceStatus::Complete);
    assert_eq!(complete.workspaces[0].counts.examined, 4);
    assert_eq!(complete.workspaces[0].projects.len(), 1);
    assert_eq!(complete.workspaces[0].counts.security_rejected, 1);
    assert_eq!(complete.workspaces[0].counts.filtered, 2);
}
