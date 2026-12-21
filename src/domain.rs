//! Initial M4 domain model.
//!
//! These types describe project candidates and observations.
//! They do not authorize filesystem access or editor launches.

use std::ffi::{OsStr, OsString};
use std::num::NonZeroU64;
use std::os::unix::ffi::OsStrExt;
use std::path::{Path, PathBuf};

/// An application-managed, session-scoped project identifier.
///
/// Uniqueness is managed by the application, not by the filename,
/// filesystem metadata or position in a displayed list.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
pub struct ProjectId {
    session: NonZeroU64,
    serial: NonZeroU64,
}

impl ProjectId {
    pub fn new(session: u64, serial: u64) -> Option<Self> {
        Some(Self {
            session: NonZeroU64::new(session)?,
            serial: NonZeroU64::new(serial)?,
        })
    }
}

/// Identifies a workspace independently of its category or path.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
pub struct WorkspaceRootId(NonZeroU64);

impl WorkspaceRootId {
    pub fn new(value: u64) -> Option<Self> {
        NonZeroU64::new(value).map(Self)
    }
}

/// Initial categories in historical presentation order.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
pub enum Category {
    OpenSource,
    Private,
    Playground,
}

impl Category {
    pub const ALL: [Self; 3] = [Self::OpenSource, Self::Private, Self::Playground];

    pub fn label(self) -> &'static str {
        match self {
            Self::OpenSource => "OpenSource",
            Self::Private => "Private",
            Self::Playground => "Playground",
        }
    }
}

/// Initial M4 workspace policy, independent of user-facing labels.
pub(crate) fn initial_workspace_relative_path(category: Category) -> &'static str {
    match category {
        Category::OpenSource => "DevStudio/Projects/OpenSource",
        Category::Private => "DevStudio/Projects/Private",
        Category::Playground => "DevStudio/Playground",
    }
}

/// Last observed availability, not current authorization.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum ProjectAvailability {
    Unknown,
    Available,
    Unavailable,
    Missing,
    Inaccessible,
    Unsafe,
    Conflict,
}

/// Invalid domain input.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum DomainError {
    InvalidWorkspacePath,
    InvalidProjectName,
}

/// Configured workspace information.
///
/// A structurally valid path is not a trusted or verified path.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct WorkspaceRoot {
    id: WorkspaceRootId,
    category: Category,
    configured_path: PathBuf,
}

impl WorkspaceRoot {
    pub fn new(
        id: WorkspaceRootId,
        category: Category,
        configured_path: PathBuf,
    ) -> Result<Self, DomainError> {
        if !valid_absolute_path(&configured_path) {
            return Err(DomainError::InvalidWorkspacePath);
        }

        Ok(Self {
            id,
            category,
            configured_path,
        })
    }

    pub fn id(&self) -> WorkspaceRootId {
        self.id
    }

    pub fn category(&self) -> Category {
        self.category
    }

    pub fn configured_path(&self) -> &Path {
        &self.configured_path
    }
}

/// A project candidate with a lossless original name and path.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Project {
    id: ProjectId,
    workspace_id: WorkspaceRootId,
    category: Category,
    name: OsString,
    path: PathBuf,
    availability: ProjectAvailability,
}

impl Project {
    pub fn new(
        id: ProjectId,
        workspace: &WorkspaceRoot,
        name: OsString,
    ) -> Result<Self, DomainError> {
        if !valid_visible_name(&name) {
            return Err(DomainError::InvalidProjectName);
        }

        let path = workspace.configured_path().join(&name);

        Ok(Self {
            id,
            workspace_id: workspace.id(),
            category: workspace.category(),
            name,
            path,
            availability: ProjectAvailability::Unknown,
        })
    }

    pub fn id(&self) -> ProjectId {
        self.id
    }

    pub fn workspace_id(&self) -> WorkspaceRootId {
        self.workspace_id
    }

    pub fn category(&self) -> Category {
        self.category
    }

    pub fn name(&self) -> &OsStr {
        &self.name
    }

    pub fn path(&self) -> &Path {
        &self.path
    }

    pub fn availability(&self) -> ProjectAvailability {
        self.availability
    }

    /// Records an observation without granting access.
    pub fn record_availability(&mut self, availability: ProjectAvailability) {
        self.availability = availability;
    }
}

/// Lexical validation only. The infrastructure layer must enforce trust,
/// symlink, mount and actual filesystem access policies separately.
pub(crate) fn valid_absolute_path(path: &Path) -> bool {
    let bytes = path.as_os_str().as_bytes();

    bytes.len() > 1
        && bytes[0] == b'/'
        && bytes[1..]
            .split(|&byte| byte == b'/')
            .all(|part| !part.is_empty() && part != b"." && part != b".." && !part.contains(&0))
}

/// Initial discovery accepts direct, visible names only.
pub(crate) fn valid_visible_name(name: &OsStr) -> bool {
    let bytes = name.as_bytes();

    !bytes.is_empty() && bytes[0] != b'.' && !bytes.contains(&b'/') && !bytes.contains(&0)
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::os::unix::ffi::OsStringExt;

    fn workspace(id: u64, category: Category, path: &str) -> WorkspaceRoot {
        WorkspaceRoot::new(
            WorkspaceRootId::new(id).unwrap(),
            category,
            PathBuf::from(path),
        )
        .unwrap()
    }

    #[test]
    fn historical_category_order() {
        assert_eq!(
            Category::ALL.map(Category::label),
            ["OpenSource", "Private", "Playground"]
        );
    }

    #[test]
    fn project_identifiers_are_session_scoped() {
        assert!(ProjectId::new(0, 1).is_none());
        assert!(ProjectId::new(1, 0).is_none());
        assert!(WorkspaceRootId::new(0).is_none());

        assert_ne!(ProjectId::new(1, 1), ProjectId::new(2, 1));

        assert_ne!(ProjectId::new(1, 1), ProjectId::new(1, 2));
    }

    #[test]
    fn invalid_workspace_paths_are_rejected() {
        for path in [
            "",
            "/",
            "relative/path",
            "/workspace/../outside",
            "/workspace/./project",
            "/workspace//project",
            "/workspace/",
            "/workspace/\0project",
        ] {
            assert_eq!(
                WorkspaceRoot::new(
                    WorkspaceRootId::new(1).unwrap(),
                    Category::OpenSource,
                    PathBuf::from(path),
                ),
                Err(DomainError::InvalidWorkspacePath)
            );
        }
    }

    #[test]
    fn invalid_and_hidden_project_names_are_rejected() {
        let root = workspace(1, Category::OpenSource, "/fixture/open");

        for name in ["", ".", "..", ".hidden", "a/b", "/absolute", "a\0b"] {
            assert_eq!(
                Project::new(ProjectId::new(1, 1).unwrap(), &root, OsString::from(name),),
                Err(DomainError::InvalidProjectName)
            );
        }
    }

    #[test]
    fn original_path_bytes_are_preserved() {
        let root = workspace(1, Category::OpenSource, "/fixture/open");

        let name = OsString::from_vec(b"project-\xff\n\x1b".to_vec());

        let project = Project::new(ProjectId::new(1, 1).unwrap(), &root, name.clone()).unwrap();

        assert_eq!(project.name().as_bytes(), name.as_bytes());

        assert_eq!(
            project.path().as_os_str().as_bytes(),
            b"/fixture/open/project-\xff\n\x1b"
        );
    }

    #[test]
    fn equal_names_in_different_workspaces_remain_distinct() {
        let open = workspace(1, Category::OpenSource, "/fixture/open");

        let private = workspace(2, Category::Private, "/fixture/private");

        let first = Project::new(ProjectId::new(1, 1).unwrap(), &open, "Same".into()).unwrap();

        let second = Project::new(ProjectId::new(1, 2).unwrap(), &private, "Same".into()).unwrap();

        assert_eq!(first.name(), second.name());
        assert_ne!(first.id(), second.id());
        assert_ne!(first.workspace_id(), second.workspace_id());
        assert_ne!(first.category(), second.category());
        assert_ne!(first.path(), second.path());
    }

    #[test]
    fn availability_does_not_change_identity_or_path() {
        let root = workspace(1, Category::Playground, "/fixture/playground");

        let id = ProjectId::new(1, 1).unwrap();

        let mut project = Project::new(id, &root, "Example".into()).unwrap();

        assert_eq!(project.availability(), ProjectAvailability::Unknown);

        for status in [
            ProjectAvailability::Available,
            ProjectAvailability::Unavailable,
            ProjectAvailability::Missing,
            ProjectAvailability::Inaccessible,
            ProjectAvailability::Unsafe,
            ProjectAvailability::Conflict,
        ] {
            project.record_availability(status);

            assert_eq!(project.availability(), status);
            assert_eq!(project.id(), id);
            assert_eq!(project.path(), Path::new("/fixture/playground/Example"));
        }
    }
}
