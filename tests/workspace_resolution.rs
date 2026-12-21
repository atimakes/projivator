use projivator::domain::{Category, WorkspaceRoot, WorkspaceRootId};
use projivator::linux_fs::HomeAnchor;
use std::ffi::{OsStr, OsString};
use std::fs::{self, DirBuilder};
use std::io;
use std::os::unix::ffi::OsStringExt;
use std::os::unix::fs::{DirBuilderExt, symlink};
use std::path::{Path, PathBuf};

struct Fixture(PathBuf);

impl Fixture {
    fn new() -> Self {
        let path = Path::new(env!("CARGO_TARGET_TMPDIR"))
            .join(format!("m4-c-workspace-{}", std::process::id()));
        DirBuilder::new().mode(0o700).create(&path).unwrap();
        Self(path)
    }
}

impl Drop for Fixture {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

fn workspace(id: u64, category: Category, path: PathBuf) -> WorkspaceRoot {
    WorkspaceRoot::new(WorkspaceRootId::new(id).unwrap(), category, path).unwrap()
}

#[test]
fn secure_workspace_resolution() {
    let fixture = Fixture::new();
    let home = fixture.0.join("home");
    let open = home.join("DevStudio/Projects/OpenSource");
    let play = home.join("DevStudio/Playground");
    fs::create_dir_all(open.join("Alpha")).unwrap();
    fs::create_dir_all(&play).unwrap();
    let raw = OsString::from_vec(b"nonutf8-\xff".to_vec());
    fs::create_dir(open.join(&raw)).unwrap();
    fs::write(open.join("file"), b"fixture").unwrap();
    symlink("Alpha", open.join("alias")).unwrap();
    symlink("absent", open.join("broken")).unwrap();
    symlink(&home, fixture.0.join("home-link")).unwrap();

    assert_eq!(
        HomeAnchor::open(Path::new("relative")).unwrap_err().kind(),
        io::ErrorKind::InvalidInput
    );
    assert_eq!(
        HomeAnchor::open(&fixture.0.join("home-link"))
            .unwrap_err()
            .raw_os_error(),
        Some(40)
    );
    let anchor = HomeAnchor::open(&home).unwrap();
    let category = workspace(1, Category::OpenSource, open.clone());
    let directory = anchor.open_workspace(&category).unwrap();
    assert_eq!(directory.id(), category.id());
    assert!(
        anchor
            .open_workspace(&workspace(2, Category::Playground, play))
            .is_ok()
    );
    assert_eq!(
        anchor
            .open_workspace(&workspace(
                3,
                Category::Private,
                home.join("DevStudio/Projects/Private")
            ))
            .unwrap_err()
            .raw_os_error(),
        Some(2)
    );
    assert_eq!(
        anchor
            .open_workspace(&workspace(4, Category::OpenSource, home.join("outside")))
            .unwrap_err()
            .kind(),
        io::ErrorKind::InvalidInput
    );
    assert!(directory.open_project(&raw).is_ok());
    assert_eq!(
        directory
            .open_project(OsStr::new("alias"))
            .unwrap_err()
            .raw_os_error(),
        Some(40)
    );
    assert_eq!(
        directory
            .open_project(OsStr::new("broken"))
            .unwrap_err()
            .raw_os_error(),
        Some(40)
    );
    assert_eq!(
        directory
            .open_project(OsStr::new("file"))
            .unwrap_err()
            .raw_os_error(),
        Some(20)
    );
    assert_eq!(
        directory
            .open_project(OsStr::new("missing"))
            .unwrap_err()
            .raw_os_error(),
        Some(2)
    );
    for name in ["", ".hidden", "..", "Alpha/nested", "/tmp"] {
        assert_eq!(
            directory.open_project(OsStr::new(name)).unwrap_err().kind(),
            io::ErrorKind::InvalidInput
        );
    }

    let first = directory.open_project(OsStr::new("Alpha")).unwrap();
    let observed = first.identity().unwrap();
    fs::rename(open.join("Alpha"), open.join("Original")).unwrap();
    fs::create_dir(open.join("Alpha")).unwrap();
    let replacement = directory.open_project(OsStr::new("Alpha")).unwrap();
    assert_ne!(replacement.identity().unwrap(), observed);
    assert_eq!(first.identity().unwrap(), observed);

    let second_home = fixture.0.join("second-home");
    fs::create_dir(&second_home).unwrap();
    symlink(home.join("DevStudio"), second_home.join("DevStudio")).unwrap();
    let second_anchor = HomeAnchor::open(&second_home).unwrap();
    let linked = workspace(
        1,
        Category::OpenSource,
        second_home.join("DevStudio/Projects/OpenSource"),
    );
    assert_eq!(
        second_anchor
            .open_workspace(&linked)
            .unwrap_err()
            .raw_os_error(),
        Some(40)
    );
}

#[test]
#[ignore = "requires the verified separate /tmp mount on the M4 reference host"]
fn reference_mount_transition() {
    assert_eq!(
        HomeAnchor::open(Path::new("/tmp"))
            .unwrap_err()
            .raw_os_error(),
        Some(18)
    );
}
