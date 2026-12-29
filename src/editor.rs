//! Initial M6 validation and descriptor-bound Zed reference launch.
//!
//! The reference installation is the native user-local ELF target with
//! a narrowly defined optional alias. HOME and the mount namespace remain
//! explicit trust boundaries. This does not authenticate Zed's publisher.

use crate::discovery::DiscoveredProject;
use crate::domain::{
    Category, ProjectAvailability, WorkspaceRoot, WorkspaceRootId, initial_workspace_relative_path,
};
use crate::linux_fs::{HomeAnchor, OpenedDirectory};
use std::ffi::{CString, OsStr, c_char, c_int};
use std::fs::{File, Metadata};
use std::io::{self, Read};
use std::os::fd::AsRawFd;
use std::os::unix::ffi::OsStrExt;
use std::os::unix::fs::MetadataExt;
use std::os::unix::process::CommandExt;
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};

unsafe extern "C" {
    fn geteuid() -> u32;
    fn readlinkat(dirfd: c_int, path: *const c_char, buffer: *mut c_char, size: usize) -> isize;
}

fn invalid(message: &'static str) -> io::Error {
    io::Error::new(io::ErrorKind::InvalidInput, message)
}

fn unsafe_installation() -> io::Error {
    io::Error::new(
        io::ErrorKind::PermissionDenied,
        "Untrusted Zed installation",
    )
}

fn changed() -> io::Error {
    io::Error::other("Selected filesystem observation changed")
}

fn effective_uid() -> u32 {
    // SAFETY: geteuid has no arguments or caller-owned memory.
    unsafe { geteuid() }
}

#[derive(Debug)]
pub struct ValidatedProject {
    path: PathBuf,
    directory: OpenedDirectory,
}

impl ValidatedProject {
    pub fn path(&self) -> &Path {
        &self.path
    }

    pub fn identity(&self) -> io::Result<crate::linux_fs::DirectoryIdentity> {
        self.directory.identity()
    }
}

/// Reopen the current path from HOME, check the exact workspace and
/// original bytes, compare the observation and acquire read/search access.
pub fn validate_project(home: &Path, selected: &DiscoveredProject) -> io::Result<ValidatedProject> {
    let project = &selected.project;
    if !matches!(
        project.availability(),
        ProjectAvailability::Unknown | ProjectAvailability::Available
    ) {
        return Err(invalid("Project is not a selectable observation"));
    }
    let category = project.category();
    let index = Category::ALL
        .iter()
        .position(|item| *item == category)
        .ok_or_else(|| invalid("Unknown workspace category"))?;
    let id =
        WorkspaceRootId::new(index as u64 + 1).ok_or_else(|| invalid("Invalid workspace ID"))?;
    let root = WorkspaceRoot::new(
        id,
        category,
        home.join(initial_workspace_relative_path(category)),
    )
    .map_err(|_| invalid("Invalid workspace"))?;
    if project.workspace_id() != id
        || project.path().as_os_str() != root.configured_path().join(project.name()).as_os_str()
    {
        return Err(invalid("Project does not match the approved workspace"));
    }
    let anchor = HomeAnchor::open(home)?;
    let directory = anchor.open_workspace(&root)?.open_project(project.name())?;
    if directory.identity()? != selected.identity {
        return Err(changed());
    }
    directory.check_access()?;
    Ok(ValidatedProject {
        path: project.path().to_path_buf(),
        directory,
    })
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum Source {
    Alias,
    Direct,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
struct FileIdentity {
    device: u64,
    inode: u64,
    uid: u32,
    gid: u32,
    mode: u32,
    size: u64,
    modified: (i64, i64),
    changed: (i64, i64),
}

impl FileIdentity {
    fn read(file: &File) -> io::Result<Self> {
        let m = file.metadata()?;
        Ok(Self {
            device: m.dev(),
            inode: m.ino(),
            uid: m.uid(),
            gid: m.gid(),
            mode: m.mode(),
            size: m.size(),
            modified: (m.mtime(), m.mtime_nsec()),
            changed: (m.ctime(), m.ctime_nsec()),
        })
    }
}

/// A pinned passive observation. This is not permission to execute a file.
#[derive(Debug)]
pub struct ZedInstallation {
    path: PathBuf,
    source: Source,
    file: File,
    identity: FileIdentity,
    alias: Option<(File, FileIdentity)>,
}

impl ZedInstallation {
    pub fn path(&self) -> &Path {
        &self.path
    }

    /// Re-resolve the same authorized source; a changed file or alias
    /// invalidates this operation even when the new target looks valid.
    pub fn revalidate(&self, home: &Path, path: &OsStr) -> io::Result<Self> {
        let current = resolve_zed(home, path)?;
        if self.path.as_os_str() != current.path.as_os_str()
            || self.source != current.source
            || self.identity != current.identity
            || FileIdentity::read(&self.file)? != self.identity
        {
            return Err(changed());
        }
        match (&self.alias, &current.alias) {
            (None, None) => {}
            (Some((before, identity)), Some((_, now)))
                if identity == now && FileIdentity::read(before)? == *identity => {}
            _ => return Err(changed()),
        }
        Ok(current)
    }
}

fn trusted_directory(m: &Metadata, uid: u32, private: bool) -> io::Result<()> {
    let mode = m.mode();
    if !m.is_dir()
        || m.uid() != uid
        || mode & 0o700 != 0o700
        || mode & 0o022 != 0
        || (private && mode & 0o077 != 0)
    {
        return Err(unsafe_installation());
    }
    Ok(())
}

fn read_alias(file: &File, target: &Path, uid: u32) -> io::Result<FileIdentity> {
    let m = file.metadata()?;
    if !m.file_type().is_symlink() || m.uid() != uid {
        return Err(unsafe_installation());
    }
    let before = FileIdentity::read(file)?;
    let mut buffer = [0u8; 4096];
    // SAFETY: the live descriptor pins the symlink; the empty C string
    // requests its own content and the buffer is writable for its length.
    let bytes = unsafe {
        readlinkat(
            file.as_raw_fd(),
            c"".as_ptr(),
            buffer.as_mut_ptr().cast(),
            buffer.len(),
        )
    };
    if bytes < 0 {
        return Err(io::Error::last_os_error());
    }
    let len = usize::try_from(bytes).map_err(|_| unsafe_installation())?;
    if len >= buffer.len()
        || &buffer[..len] != target.as_os_str().as_bytes()
        || FileIdentity::read(file)? != before
    {
        return Err(unsafe_installation());
    }
    Ok(before)
}

fn validate_elf(file: &File, uid: u32) -> io::Result<FileIdentity> {
    let m = file.metadata()?;
    if !m.is_file() || m.uid() != uid || m.mode() & 0o500 != 0o500 || m.mode() & 0o6022 != 0 {
        return Err(unsafe_installation());
    }
    let before = FileIdentity::read(file)?;
    // The pinned regular file, never the untrusted pathname, is reopened
    // for a bounded format check. This neither runs nor authenticates it.
    let mut readable = File::open(format!("/proc/self/fd/{}", file.as_raw_fd()))?;
    if FileIdentity::read(&readable)? != before {
        return Err(changed());
    }
    let mut header = [0u8; 64];
    readable.read_exact(&mut header)?;
    if &header[..7] != b"\x7fELF\x02\x01\x01"
        || !matches!(u16::from_le_bytes([header[16], header[17]]), 2 | 3)
        || u16::from_le_bytes([header[18], header[19]]) != 62
        || u32::from_le_bytes([header[20], header[21], header[22], header[23]]) != 1
        || u16::from_le_bytes([header[52], header[53]]) != 64
    {
        return Err(invalid("Unsupported Zed executable format"));
    }
    if FileIdentity::read(file)? != before || FileIdentity::read(&readable)? != before {
        return Err(changed());
    }
    Ok(before)
}

fn candidate(home: &Path, source: Source) -> io::Result<ZedInstallation> {
    let uid = effective_uid();
    let anchor = HomeAnchor::open(home)?;
    trusted_directory(&anchor.directory().metadata()?, uid, false)?;
    let local = anchor.directory().child_directory(".local")?;
    trusted_directory(&local.metadata()?, uid, true)?;
    let target = home.join(".local/zed.app/bin/zed");

    let alias = if source == Source::Alias {
        let bin = local.child_directory("bin")?;
        // The reference alias parent is 0775, below verified private
        // .local. Other users cannot traverse that private ancestor.
        let metadata = bin.metadata()?;
        if metadata.uid() != uid || metadata.mode() & 0o002 != 0 {
            return Err(unsafe_installation());
        }
        let link = bin.editor_entry()?;
        let identity = read_alias(&link, &target, uid)?;
        Some((link, identity))
    } else {
        None
    };

    // Once a valid alias exists, a missing target is a broken
    // installation rather than a missing PATH entry.
    let open_target = || {
        let app = local.child_directory("zed.app")?;
        trusted_directory(&app.metadata()?, uid, false)?;
        let bin = app.child_directory("bin")?;
        trusted_directory(&bin.metadata()?, uid, false)?;
        bin.editor_entry()
    };
    let file = match open_target() {
        Err(err) if alias.is_some() && err.kind() == io::ErrorKind::NotFound => {
            return Err(unsafe_installation());
        }
        result => result?,
    };
    let identity = validate_elf(&file, uid)?;
    Ok(ZedInstallation {
        path: target,
        source,
        file,
        identity,
        alias,
    })
}

/// Only the two exact reference PATH directories are eligible. Unknown
/// directories are never inspected. A missing eligible entry can be
/// skipped; a present but invalid eligible candidate stops resolution.
pub fn resolve_zed(home: &Path, path: &OsStr) -> io::Result<ZedInstallation> {
    let bytes = path.as_bytes();
    if bytes.len() > 16 * 1024
        || bytes.contains(&0)
        || bytes.split(|byte| *byte == b':').count() > 128
    {
        return Err(invalid("Invalid or oversized editor PATH"));
    }
    let alias = home.join(".local/bin");
    let direct = home.join(".local/zed.app/bin");
    for entry in std::env::split_paths(path) {
        let source = if entry.as_os_str() == alias.as_os_str() {
            Source::Alias
        } else if entry.as_os_str() == direct.as_os_str() {
            Source::Direct
        } else {
            continue;
        };
        match candidate(home, source) {
            Err(err) if err.kind() == io::ErrorKind::NotFound => continue,
            result => return result,
        }
    }
    Err(io::Error::new(
        io::ErrorKind::NotFound,
        "No supported Zed installation",
    ))
}

unsafe extern "C" {
    fn execveat(
        dirfd: c_int,
        pathname: *const c_char,
        argv: *const *const c_char,
        envp: *const *const c_char,
        flags: c_int,
    ) -> c_int;
}

const AT_EMPTY_PATH: c_int = 0x1000;
const ENV_SLOTS: usize = 64;

/// Errors expose stable, path-free diagnostics only.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum LaunchError {
    MissingEditor,
    InvalidEditor,
    InvalidProject,
    Failed,
}

impl LaunchError {
    pub fn message(self) -> &'static str {
        match self {
            Self::MissingEditor => {
                "Zed not found. Make sure a supported Zed installation is on PATH."
            }
            Self::InvalidEditor => "Zed installation is no longer available or safe to launch.",
            Self::InvalidProject => "Project is no longer available or safe to open.",
            Self::Failed => "Failed to launch Zed.",
        }
    }

    pub fn exit_code(self) -> u8 {
        match self {
            Self::MissingEditor => 127,
            _ => 1,
        }
    }
}

fn cstring(bytes: &[u8]) -> Result<CString, LaunchError> {
    CString::new(bytes).map_err(|_| LaunchError::Failed)
}

fn environment_entry(key: &str, value: &OsStr) -> Result<CString, LaunchError> {
    let mut bytes = key.as_bytes().to_vec();
    bytes.push(b'=');
    bytes.extend_from_slice(value.as_bytes());
    cstring(&bytes)
}

fn child_environment(home: &Path) -> Result<Vec<CString>, LaunchError> {
    let mut entries = vec![
        environment_entry("HOME", home.as_os_str())?,
        environment_entry("PATH", OsStr::new("/usr/bin:/bin"))?,
    ];
    // Explicit, local desktop/locale compatibility candidates only.
    // No blanket copy of parent, loader, shell, Git or credential variables.
    for key in [
        "USER",
        "LOGNAME",
        "LANG",
        "LANGUAGE",
        "LC_ALL",
        "LC_CTYPE",
        "LC_MESSAGES",
        "LC_COLLATE",
        "LC_NUMERIC",
        "LC_TIME",
        "LC_MONETARY",
        "LC_PAPER",
        "LC_NAME",
        "LC_ADDRESS",
        "LC_TELEPHONE",
        "LC_MEASUREMENT",
        "LC_IDENTIFICATION",
        "DISPLAY",
        "WAYLAND_DISPLAY",
        "XDG_RUNTIME_DIR",
        "DBUS_SESSION_BUS_ADDRESS",
        "XAUTHORITY",
        "XDG_SESSION_TYPE",
        "XDG_CURRENT_DESKTOP",
        "XDG_SESSION_DESKTOP",
        "DESKTOP_SESSION",
    ] {
        if let Some(value) = std::env::var_os(key) {
            if value.as_bytes().len() > 16 * 1024 {
                return Err(LaunchError::Failed);
            }
            entries.push(environment_entry(key, &value)?);
        }
    }
    if entries.len() >= ENV_SLOTS {
        return Err(LaunchError::Failed);
    }
    Ok(entries)
}

/// The selected record comes from the immutable CLI snapshot. Revalidate
/// both observations immediately before dispatch; never search for another
/// editor on failure. The external editor still resolves the path itself.
pub fn launch_zed(
    home: &Path,
    selected: &DiscoveredProject,
    path: &OsStr,
) -> Result<(), LaunchError> {
    let installation = resolve_zed(home, path).map_err(|error| {
        if error.kind() == io::ErrorKind::NotFound {
            LaunchError::MissingEditor
        } else {
            LaunchError::InvalidEditor
        }
    })?;
    let observed = validate_project(home, selected).map_err(|_| LaunchError::InvalidProject)?;
    let environment = child_environment(home)?;
    let current = installation
        .revalidate(home, path)
        .map_err(|_| LaunchError::InvalidEditor)?;
    let project = validate_project(home, selected).map_err(|_| LaunchError::InvalidProject)?;
    if observed
        .identity()
        .map_err(|_| LaunchError::InvalidProject)?
        != project
            .identity()
            .map_err(|_| LaunchError::InvalidProject)?
    {
        return Err(LaunchError::InvalidProject);
    }
    let arg0 = cstring(current.path().as_os_str().as_bytes())?;
    let argument = cstring(project.path().as_os_str().as_bytes())?;
    if FileIdentity::read(&current.file).map_err(|_| LaunchError::InvalidEditor)?
        != current.identity
    {
        return Err(LaunchError::InvalidEditor);
    }

    // Command prepares stdio/cwd and owns the child/error reporting. The
    // pre-exec hook always either executes the pinned ELF or returns Err.
    // In particular, it never falls through to execvp's ENOEXEC shell fallback.
    let mut command = Command::new(current.path());
    command
        .current_dir("/")
        .env_clear()
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(Stdio::null());
    let file = current.file;
    let invoke = move || {
        let argv = [
            arg0.as_ptr(),
            c"--new".as_ptr(),
            argument.as_ptr(),
            std::ptr::null(),
        ];
        let mut envp = [std::ptr::null(); ENV_SLOTS];
        for (slot, entry) in envp.iter_mut().zip(environment.iter()) {
            *slot = entry.as_ptr();
        }
        // SAFETY: all C strings are allocated in the parent and retained by
        // this closure, both arrays are null-terminated, and file is a live
        // O_PATH|O_CLOEXEC descriptor. This direct Linux call never invokes a
        // shell. No allocation, locks, logging, or unwinding in the child.
        unsafe {
            execveat(
                file.as_raw_fd(),
                c"".as_ptr(),
                argv.as_ptr(),
                envp.as_ptr(),
                AT_EMPTY_PATH,
            );
        }
        Err(io::Error::last_os_error())
    };
    // SAFETY: invoke uses only stack pointer arrays, existing owned buffers,
    // the live descriptor, execveat and errno. It has no success-return path.
    unsafe {
        command.pre_exec(invoke);
    }
    let status = command.status().map_err(|_| LaunchError::Failed)?;
    if status.success() {
        Ok(())
    } else {
        Err(LaunchError::Failed)
    }
}
