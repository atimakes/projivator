//! Linux x86_64 descriptor-relative resolution for the M4 reference host.
//!
//! The initial policy accepts an ext4 root mount and no mount transitions
//! below that anchor. Handles are observations, not permission to launch
//! an editor. The discovery caller must still check access and freshness.

use crate::domain::{WorkspaceRoot, WorkspaceRootId, valid_absolute_path, valid_visible_name};
use std::ffi::{CString, OsStr, c_long};
use std::fs::File;
use std::io::{self, Read};
use std::os::fd::{AsFd, AsRawFd, BorrowedFd, FromRawFd, OwnedFd};
use std::os::unix::ffi::OsStrExt;
use std::os::unix::fs::MetadataExt;
use std::path::{Path, PathBuf};

// Linux x86_64 UAPI. The implementation script verifies every value and
// the open_how layout against the reference host's installed headers.
const SYS_OPENAT2: c_long = 437;
const O_PATH: u64 = 0o10000000;
const O_DIRECTORY: u64 = 0o200000;
const O_NOFOLLOW: u64 = 0o400000;
const O_CLOEXEC: u64 = 0o2000000;
const RESOLVE_NO_XDEV: u64 = 0x01;
const RESOLVE_NO_MAGICLINKS: u64 = 0x02;
const RESOLVE_NO_SYMLINKS: u64 = 0x04;
const RESOLVE_BENEATH: u64 = 0x08;

#[repr(C)]
struct OpenHow {
    flags: u64,
    mode: u64,
    resolve: u64,
}

const _: () = assert!(std::mem::size_of::<OpenHow>() == 24);

unsafe extern "C" {
    fn syscall(number: c_long, ...) -> c_long;
}

fn invalid_input(message: &'static str) -> io::Error {
    io::Error::new(io::ErrorKind::InvalidInput, message)
}

fn unsupported(message: &'static str) -> io::Error {
    io::Error::new(io::ErrorKind::Unsupported, message)
}

/// The sole raw system-call boundary. No weaker fallback is provided.
fn open_path(anchor: &File, relative: &OsStr, flags: u64) -> io::Result<File> {
    if relative.is_empty() || relative.as_bytes().starts_with(b"/") {
        return Err(invalid_input("Expected a relative directory path"));
    }

    let path = CString::new(relative.as_bytes())
        .map_err(|_| invalid_input("Directory path contains NUL"))?;
    let how = OpenHow {
        flags: O_PATH | O_CLOEXEC | flags,
        mode: 0,
        resolve: RESOLVE_BENEATH | RESOLVE_NO_SYMLINKS | RESOLVE_NO_MAGICLINKS | RESOLVE_NO_XDEV,
    };

    // SAFETY: Linux x86_64 is enforced by lib.rs. The ABI constants and
    // structure layout are verified by the local C header check. The
    // descriptor is live, both pointers are valid for the duration of
    // the call, the pathname is NUL-terminated, and the size is exact.
    let result = unsafe {
        syscall(
            SYS_OPENAT2,
            c_long::from(anchor.as_raw_fd()),
            path.as_ptr(),
            &how as *const OpenHow,
            std::mem::size_of::<OpenHow>(),
        )
    };

    if result < 0 {
        return Err(io::Error::last_os_error());
    }
    let fd =
        i32::try_from(result).map_err(|_| io::Error::other("Invalid file descriptor returned"))?;

    // SAFETY: a successful openat2 returns a new, owned descriptor.
    // Ownership is transferred exactly once to OwnedFd, then to File.
    let owned = unsafe { OwnedFd::from_raw_fd(fd) };
    Ok(File::from(owned))
}

fn open_directory(anchor: &File, relative: &OsStr) -> io::Result<OpenedDirectory> {
    Ok(OpenedDirectory {
        file: open_path(anchor, relative, O_DIRECTORY)?,
    })
}

/// A short-lived filesystem observation, not a persistent project ID.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct DirectoryIdentity {
    pub device: u64,
    pub inode: u64,
}

/// An opened directory pinned by a descriptor.
#[derive(Debug)]
pub struct OpenedDirectory {
    file: File,
}

impl OpenedDirectory {
    pub(crate) fn metadata(&self) -> io::Result<std::fs::Metadata> {
        self.file.metadata()
    }

    pub(crate) fn child_directory(&self, name: &str) -> io::Result<Self> {
        open_directory(&self.file, OsStr::new(name))
    }

    // Only the fixed editor entry is exposed. Final symlinks are pinned
    // without following them so the adapter can inspect an allowed alias.
    pub(crate) fn editor_entry(&self) -> io::Result<File> {
        open_path(&self.file, OsStr::new("zed"), O_NOFOLLOW)
    }

    pub(crate) fn check_access(&self) -> io::Result<()> {
        let checked = open_directory(&self.file, OsStr::new("."))?;
        if checked.identity()? != self.identity()? {
            return Err(io::Error::other("Pinned directory identity changed"));
        }
        let stream = std::fs::read_dir(format!("/proc/self/fd/{}", self.file.as_raw_fd()))?;
        drop(stream);
        Ok(())
    }

    pub fn identity(&self) -> io::Result<DirectoryIdentity> {
        let metadata = self.file.metadata()?;
        Ok(DirectoryIdentity {
            device: metadata.dev(),
            inode: metadata.ino(),
        })
    }
}

impl AsFd for OpenedDirectory {
    fn as_fd(&self) -> BorrowedFd<'_> {
        self.file.as_fd()
    }
}

fn read_bounded(path: &Path, limit: u64) -> io::Result<Vec<u8>> {
    let mut bytes = Vec::new();
    File::open(path)?.take(limit + 1).read_to_end(&mut bytes)?;
    if bytes.len() as u64 > limit {
        return Err(unsupported(
            "Kernel mount metadata exceeds the approved limit",
        ));
    }
    Ok(bytes)
}

fn parse_mount_id(info: &[u8]) -> Option<&[u8]> {
    let mut lines = info
        .split(|&byte| byte == b'\n')
        .filter_map(|line| line.strip_prefix(b"mnt_id:"));
    let value = lines.next()?;
    if lines.next().is_some() {
        return None;
    }
    let mut fields = value
        .split(|byte| byte.is_ascii_whitespace())
        .filter(|field| !field.is_empty());
    let id = fields.next()?;
    (fields.next().is_none() && id.iter().all(u8::is_ascii_digit)).then_some(id)
}

fn mount_filesystem<'a>(info: &'a [u8], id: &[u8]) -> Option<&'a [u8]> {
    let mut found = None;
    for line in info.split(|&byte| byte == b'\n') {
        let mut fields = line
            .split(|byte| byte.is_ascii_whitespace())
            .filter(|field| !field.is_empty());
        if fields.next() != Some(id) {
            continue;
        }
        fields.find(|field| *field == b"-")?;
        let filesystem = fields.next()?;
        if found.replace(filesystem).is_some() {
            return None;
        }
    }
    found
}

fn verify_reference_mount(root: &File) -> io::Result<()> {
    // The existing Linux development environment already trusts the
    // kernel-provided /proc interface for VERSION descriptor resolution.
    // Inspect only mount metadata; do not log mount paths or enumerate them.
    let fdinfo = PathBuf::from(format!("/proc/self/fdinfo/{}", root.as_raw_fd()));
    let info = read_bounded(&fdinfo, 4096)?;
    let id = parse_mount_id(&info).ok_or_else(|| unsupported("Unknown root mount ID"))?;
    let mounts = read_bounded(Path::new("/proc/self/mountinfo"), 1024 * 1024)?;
    if mount_filesystem(&mounts, id) != Some(b"ext4".as_slice()) {
        return Err(unsupported(
            "M4 reference policy requires an ext4 root mount",
        ));
    }
    Ok(())
}

/// Explicit HOME trust boundary for the initial reference policy.
#[derive(Debug)]
pub struct HomeAnchor {
    home: PathBuf,
    directory: OpenedDirectory,
}

impl HomeAnchor {
    pub fn open(home: &Path) -> io::Result<Self> {
        if !valid_absolute_path(home) {
            return Err(invalid_input("Invalid HOME path"));
        }
        let root = File::open("/")?;
        verify_reference_mount(&root)?;
        let relative = OsStr::from_bytes(&home.as_os_str().as_bytes()[1..]);
        let directory = open_directory(&root, relative)?;
        Ok(Self {
            home: home.to_path_buf(),
            directory,
        })
    }

    pub(crate) fn directory(&self) -> &OpenedDirectory {
        &self.directory
    }

    /// Only the three approved initial workspace roots are accepted.
    pub fn open_workspace(&self, workspace: &WorkspaceRoot) -> io::Result<WorkspaceDirectory> {
        let relative = crate::domain::initial_workspace_relative_path(workspace.category());
        let expected = self.home.join(relative);
        if workspace.configured_path().as_os_str().as_bytes() != expected.as_os_str().as_bytes() {
            return Err(invalid_input("Workspace outside the approved M4 layout"));
        }
        let directory = open_directory(&self.directory.file, OsStr::new(relative))?;
        Ok(WorkspaceDirectory {
            id: workspace.id(),
            directory,
        })
    }
}

/// Pinned workspace directory; opening a child does not grant launch access.
#[derive(Debug)]
pub struct WorkspaceDirectory {
    id: WorkspaceRootId,
    directory: OpenedDirectory,
}

impl WorkspaceDirectory {
    pub fn id(&self) -> WorkspaceRootId {
        self.id
    }

    pub fn identity(&self) -> io::Result<DirectoryIdentity> {
        self.directory.identity()
    }

    pub fn open_project(&self, name: &OsStr) -> io::Result<OpenedDirectory> {
        if !valid_visible_name(name) {
            return Err(invalid_input("Expected a direct visible project name"));
        }
        open_directory(&self.directory.file, name)
    }
}

impl AsFd for WorkspaceDirectory {
    fn as_fd(&self) -> BorrowedFd<'_> {
        self.directory.as_fd()
    }
}

/// A names-only iterator over a pinned directory. DirEntry paths and
/// type hints are deliberately not exposed to the application layer.
pub struct DirectoryNames {
    entries: std::fs::ReadDir,
}

impl Iterator for DirectoryNames {
    type Item = io::Result<std::ffi::OsString>;

    fn next(&mut self) -> Option<Self::Item> {
        self.entries
            .next()
            .map(|entry| entry.map(|entry| entry.file_name()))
    }
}

impl WorkspaceDirectory {
    /// Acquire a names-only directory stream from the pinned descriptor.
    /// The kernel's /proc/self/fd link is intentional; project links are
    /// never followed. The relative dot lookup checks search access, and
    /// opening the stream checks read access. No recursive enumeration.
    pub fn names(&self) -> io::Result<DirectoryNames> {
        let checked = open_directory(&self.directory.file, OsStr::new("."))?;
        if checked.identity()? != self.directory.identity()? {
            return Err(io::Error::other("Pinned directory identity changed"));
        }
        let path = format!("/proc/self/fd/{}", self.directory.file.as_raw_fd());
        let entries = std::fs::read_dir(path)?;
        Ok(DirectoryNames { entries })
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn mount_id_requires_one_valid_numeric_value() {
        assert_eq!(
            parse_mount_id(b"flags:\t0100000\nmnt_id:\t42\n"),
            Some(b"42".as_slice())
        );
        assert_eq!(parse_mount_id(b"mnt_id: abc\n"), None);
        assert_eq!(parse_mount_id(b"mnt_id: 1\nmnt_id: 2\n"), None);
        assert_eq!(parse_mount_id(b"flags: 123\n"), None);
    }

    #[test]
    fn mount_type_is_selected_by_exact_id() {
        let info =
            b"42 1 259:2 / / rw - ext4 /dev/example rw\n43 42 0:7 / /tmp rw - tmpfs tmpfs rw\n";
        assert_eq!(mount_filesystem(info, b"42"), Some(b"ext4".as_slice()));
        assert_eq!(mount_filesystem(info, b"43"), Some(b"tmpfs".as_slice()));
        assert_eq!(mount_filesystem(info, b"4"), None);
        assert_eq!(mount_filesystem(b"42 1 1:1 / / rw\n", b"42"), None);
    }
}
