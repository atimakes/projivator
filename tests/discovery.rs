use projivator::discovery::{DiscoveryLimits, DiscoverySession, WorkspaceStatus};
use projivator::domain::{Category, ProjectAvailability};
use std::ffi::OsString;
use std::fs::{self, DirBuilder, Permissions};
use std::os::unix::ffi::{OsStrExt, OsStringExt};
use std::os::unix::fs::{DirBuilderExt, PermissionsExt, symlink};
use std::path::{Path, PathBuf};

struct Fixture(PathBuf);
impl Fixture {
    fn new(suffix: &str) -> Self {
        let path = Path::new(env!("CARGO_TARGET_TMPDIR"))
            .join(format!("m4-d-{}-{suffix}", std::process::id()));
        DirBuilder::new().mode(0o700).create(&path).unwrap();
        Self(path)
    }
    fn open(&self) -> PathBuf {
        self.0.join("DevStudio/Projects/OpenSource")
    }
    fn private(&self) -> PathBuf {
        self.0.join("DevStudio/Projects/Private")
    }
    fn play(&self) -> PathBuf {
        self.0.join("DevStudio/Playground")
    }
}
impl Drop for Fixture {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

#[test]
fn discovers_and_sorts_only_direct_visible_directories() {
    let fixture = Fixture::new("standard");
    let open = fixture.open();
    let private = fixture.private();
    for name in ["Zulu", "Beta Project", "Alpha", ".hidden"] {
        fs::create_dir_all(open.join(name)).unwrap();
    }
    fs::create_dir(open.join("Alpha/Nested")).unwrap();
    let raw = OsString::from_vec(b"nonutf8-\xff".to_vec());
    fs::create_dir(open.join(raw)).unwrap();
    fs::write(open.join("regular"), b"fixture").unwrap();
    symlink("Alpha", open.join("alias")).unwrap();
    fs::create_dir_all(private.join("Alpha")).unwrap();
    fs::create_dir_all(fixture.play()).unwrap();
    let mut session = DiscoverySession::new(1).unwrap();
    let limits = DiscoveryLimits::new(100).unwrap();
    let snapshot = session.discover(&fixture.0, limits).unwrap();
    assert_eq!(snapshot.project_count(), 5);
    assert_eq!(
        snapshot
            .workspaces
            .iter()
            .map(|root| root.workspace.category())
            .collect::<Vec<_>>(),
        Category::ALL
    );
    let report = &snapshot.workspaces[0];
    assert_eq!(report.status, WorkspaceStatus::Complete);
    assert_eq!(report.counts.examined, 7);
    assert_eq!(report.counts.filtered, 2);
    assert_eq!(report.counts.security_rejected, 1);
    assert_eq!(report.counts.uncertain, 0);
    assert_eq!(
        report
            .projects
            .iter()
            .map(|item| item.project.name().as_bytes())
            .collect::<Vec<_>>(),
        vec![
            b"Alpha".as_slice(),
            b"Beta Project",
            b"Zulu",
            b"nonutf8-\xff"
        ]
    );
    assert!(
        report
            .projects
            .iter()
            .all(|item| item.project.availability() == ProjectAvailability::Unknown)
    );
    assert_ne!(
        report.projects[0].project.id(),
        snapshot.workspaces[1].projects[0].project.id()
    );
    assert_eq!(snapshot.workspaces[2].status, WorkspaceStatus::Complete);
    assert!(snapshot.workspaces[2].projects.is_empty());
    let second = session.discover(&fixture.0, limits).unwrap();
    assert_eq!(second.project_count(), snapshot.project_count());
    assert_ne!(
        second.workspaces[0].projects[0].project.id(),
        report.projects[0].project.id()
    );
}

#[test]
fn handles_independent_root_failures_and_entry_budgets() {
    let fixture = Fixture::new("budget");
    for name in ["A", "B", "C"] {
        fs::create_dir_all(fixture.open().join(name)).unwrap();
    }
    symlink(fixture.open(), fixture.play()).unwrap();
    let mut session = DiscoverySession::new(1).unwrap();
    let snapshot = session
        .discover(&fixture.0, DiscoveryLimits::new(2).unwrap())
        .unwrap();
    assert_eq!(snapshot.workspaces[0].status, WorkspaceStatus::Incomplete);
    assert_eq!(snapshot.workspaces[0].counts.examined, 2);
    assert!(snapshot.workspaces[0].counts.budget_exhausted);
    assert_eq!(snapshot.workspaces[0].projects.len(), 2);
    assert_eq!(snapshot.workspaces[1].status, WorkspaceStatus::Missing);
    assert_eq!(snapshot.workspaces[2].status, WorkspaceStatus::Unsafe);
    let exact = session
        .discover(&fixture.0, DiscoveryLimits::new(3).unwrap())
        .unwrap();
    assert_eq!(exact.workspaces[0].status, WorkspaceStatus::Complete);
    assert_eq!(exact.workspaces[0].projects.len(), 3);
    assert!(!exact.workspaces[0].counts.budget_exhausted);
}

#[test]
fn permission_failures_are_distinguished_from_empty_roots() {
    let fixture = Fixture::new("permissions");
    fs::create_dir_all(fixture.open()).unwrap();
    fs::create_dir_all(fixture.private()).unwrap();
    fs::create_dir_all(fixture.play()).unwrap();
    // These checks run on the approved unprivileged reference host.
    fs::set_permissions(fixture.open(), Permissions::from_mode(0o400)).unwrap();
    fs::set_permissions(fixture.private(), Permissions::from_mode(0o100)).unwrap();
    let result = DiscoverySession::new(1)
        .unwrap()
        .discover(&fixture.0, DiscoveryLimits::new(10).unwrap());
    // Restore permissions before assertions and fixture cleanup.
    fs::set_permissions(fixture.open(), Permissions::from_mode(0o700)).unwrap();
    fs::set_permissions(fixture.private(), Permissions::from_mode(0o700)).unwrap();
    let snapshot = result.unwrap();
    assert_eq!(snapshot.workspaces[0].status, WorkspaceStatus::Inaccessible);
    assert_eq!(snapshot.workspaces[1].status, WorkspaceStatus::Inaccessible);
    assert_eq!(snapshot.workspaces[2].status, WorkspaceStatus::Complete);
    assert_eq!(snapshot.project_count(), 0);
}
