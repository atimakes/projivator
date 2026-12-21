//! Initial synchronous project discovery for the approved three workspaces.
//!
//! Results are observations of a changing filesystem, not an atomic
//! filesystem snapshot or authorization for editor launch. Each scan
//! allocates fresh session-local identifiers; identity reconciliation
//! across scans and persistent preferences are intentionally deferred.

use crate::domain::{
    Category, Project, ProjectAvailability, ProjectId, WorkspaceRoot, WorkspaceRootId,
    initial_workspace_relative_path, valid_visible_name,
};
use crate::linux_fs::{DirectoryIdentity, HomeAnchor};
use std::collections::{HashMap, HashSet};
use std::io;
use std::num::{NonZeroU64, NonZeroUsize};
use std::os::unix::ffi::OsStrExt;
use std::path::Path;

const EXDEV: i32 = 18;
const ENOTDIR: i32 = 20;
const ELOOP: i32 = 40;

/// The caller supplies an explicit per-workspace entry budget.
/// The limit counts all enumerated entries, not just accepted projects.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct DiscoveryLimits {
    max_entries_per_workspace: NonZeroUsize,
}

impl DiscoveryLimits {
    pub fn new(max_entries_per_workspace: usize) -> Option<Self> {
        Some(Self {
            max_entries_per_workspace: NonZeroUsize::new(max_entries_per_workspace)?,
        })
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum WorkspaceStatus {
    Complete,
    Missing,
    Inaccessible,
    Unsafe,
    Invalid,
    Unavailable,
    Incomplete,
}

#[derive(Debug, Default, PartialEq, Eq)]
pub struct DiscoveryCounts {
    pub examined: usize,
    pub filtered: usize,
    pub security_rejected: usize,
    pub uncertain: usize,
    pub conflicts: usize,
    pub budget_exhausted: bool,
}

#[derive(Debug)]
pub struct DiscoveredProject {
    pub project: Project,
    /// Local observation only; never used as a persistent identifier.
    pub identity: DirectoryIdentity,
}

#[derive(Debug)]
pub struct WorkspaceReport {
    pub workspace: WorkspaceRoot,
    pub status: WorkspaceStatus,
    pub counts: DiscoveryCounts,
    pub projects: Vec<DiscoveredProject>,
    pub root_error: Option<io::ErrorKind>,
    pub root_errno: Option<i32>,
}

impl WorkspaceReport {
    fn new(workspace: WorkspaceRoot) -> Self {
        Self {
            workspace,
            status: WorkspaceStatus::Complete,
            counts: DiscoveryCounts::default(),
            projects: Vec::new(),
            root_error: None,
            root_errno: None,
        }
    }

    fn root_failure(&mut self, error: &io::Error) {
        self.root_error = Some(error.kind());
        self.root_errno = error.raw_os_error();
        self.status = if matches!(error.raw_os_error(), Some(EXDEV | ELOOP)) {
            WorkspaceStatus::Unsafe
        } else {
            match error.kind() {
                io::ErrorKind::NotFound => WorkspaceStatus::Missing,
                io::ErrorKind::PermissionDenied => WorkspaceStatus::Inaccessible,
                io::ErrorKind::InvalidInput | io::ErrorKind::NotADirectory => {
                    WorkspaceStatus::Invalid
                }
                _ => WorkspaceStatus::Unavailable,
            }
        };
    }

    fn uncertain_entry(&mut self) {
        self.counts.uncertain += 1;
        self.status = WorkspaceStatus::Incomplete;
    }
}

#[derive(Debug)]
pub struct DiscoverySnapshot {
    /// Historical category order, including empty and failed roots.
    pub workspaces: Vec<WorkspaceReport>,
}

impl DiscoverySnapshot {
    pub fn project_count(&self) -> usize {
        self.workspaces.iter().map(|root| root.projects.len()).sum()
    }
}

/// Application-managed session namespace and monotonic identifier allocation.
#[derive(Debug)]
pub struct DiscoverySession {
    session: NonZeroU64,
    next_serial: u64,
}

impl DiscoverySession {
    pub fn new(session: u64) -> Option<Self> {
        Some(Self {
            session: NonZeroU64::new(session)?,
            next_serial: 1,
        })
    }

    fn allocate_id(&mut self) -> io::Result<ProjectId> {
        let serial = self.next_serial;
        self.next_serial = serial
            .checked_add(1)
            .ok_or_else(|| io::Error::other("Project identifier space exhausted"))?;
        ProjectId::new(self.session.get(), serial)
            .ok_or_else(|| io::Error::other("Invalid project identifier"))
    }

    /// Discover a caller-provided HOME without consulting the process
    /// environment or executing any project files.
    pub fn discover(
        &mut self,
        home: &Path,
        limits: DiscoveryLimits,
    ) -> io::Result<DiscoverySnapshot> {
        let anchor = HomeAnchor::open(home)?;
        let mut workspaces = Vec::with_capacity(Category::ALL.len());
        for (index, category) in Category::ALL.into_iter().enumerate() {
            let id = WorkspaceRootId::new(index as u64 + 1)
                .ok_or_else(|| io::Error::other("Invalid workspace identifier"))?;
            let root = WorkspaceRoot::new(
                id,
                category,
                home.join(initial_workspace_relative_path(category)),
            )
            .map_err(|_| {
                io::Error::new(io::ErrorKind::InvalidInput, "Invalid initial workspace")
            })?;
            workspaces.push(self.discover_workspace(&anchor, root, limits)?);
        }
        mark_identity_conflicts(&mut workspaces);
        Ok(DiscoverySnapshot { workspaces })
    }

    fn discover_workspace(
        &mut self,
        anchor: &HomeAnchor,
        root: WorkspaceRoot,
        limits: DiscoveryLimits,
    ) -> io::Result<WorkspaceReport> {
        let mut report = WorkspaceReport::new(root);
        let directory = match anchor.open_workspace(&report.workspace) {
            Ok(directory) => directory,
            Err(error) => {
                report.root_failure(&error);
                return Ok(report);
            }
        };
        let names = match directory.names() {
            Ok(names) => names,
            Err(error) => {
                report.root_failure(&error);
                return Ok(report);
            }
        };
        let mut seen = HashSet::new();
        for entry in names {
            // One additional iterator result may be observed solely to
            // distinguish an exactly complete scan from a truncated one.
            if report.counts.examined == limits.max_entries_per_workspace.get() {
                report.counts.budget_exhausted = true;
                report.status = WorkspaceStatus::Incomplete;
                break;
            }
            report.counts.examined += 1;
            let name = match entry {
                Ok(name) => name,
                Err(_) => {
                    report.uncertain_entry();
                    continue;
                }
            };
            if !valid_visible_name(&name) {
                report.counts.filtered += 1;
                continue;
            }
            if !seen.insert(name.clone()) {
                report.uncertain_entry();
                continue;
            }
            let opened = match directory.open_project(&name) {
                Ok(opened) => opened,
                Err(error) => {
                    match error.raw_os_error() {
                        Some(ENOTDIR) => report.counts.filtered += 1,
                        Some(EXDEV | ELOOP) => report.counts.security_rejected += 1,
                        _ => report.uncertain_entry(),
                    }
                    continue;
                }
            };
            let identity = match opened.identity() {
                Ok(identity) => identity,
                Err(_) => {
                    report.uncertain_entry();
                    continue;
                }
            };
            // An O_PATH handle proves neither final read/search access nor
            // continued path identity. Availability therefore stays Unknown.
            let project = Project::new(self.allocate_id()?, &report.workspace, name)
                .map_err(|_| io::Error::other("Unexpected invalid discovery candidate"))?;
            report
                .projects
                .push(DiscoveredProject { project, identity });
        }
        // Identity was allocated independently of the final list position.
        report.projects.sort_by(|first, second| {
            first
                .project
                .name()
                .as_bytes()
                .cmp(second.project.name().as_bytes())
        });
        Ok(report)
    }
}

/// Equal device/inode observations alone are not sufficient proof to merge
/// distinct paths. Keep ambiguous records separate and mark their status.
fn mark_identity_conflicts(workspaces: &mut [WorkspaceReport]) {
    let mut counts = HashMap::new();
    for item in workspaces.iter().flat_map(|root| &root.projects) {
        *counts
            .entry((item.identity.device, item.identity.inode))
            .or_insert(0usize) += 1;
    }
    for root in workspaces {
        for item in &mut root.projects {
            if counts[&(item.identity.device, item.identity.inode)] > 1 {
                item.project
                    .record_availability(ProjectAvailability::Conflict);
                root.counts.conflicts += 1;
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn limits_and_session_namespaces_must_be_nonzero() {
        assert!(DiscoveryLimits::new(0).is_none());
        assert!(DiscoverySession::new(0).is_none());
        assert!(DiscoveryLimits::new(1).is_some());
        assert!(DiscoverySession::new(1).is_some());
    }

    #[test]
    fn ambiguous_observations_are_not_merged() {
        let root = WorkspaceRoot::new(
            WorkspaceRootId::new(1).unwrap(),
            Category::OpenSource,
            "/fixture/open".into(),
        )
        .unwrap();
        let mut report = WorkspaceReport::new(root);
        for (serial, name) in [(1, "A"), (2, "B")] {
            let project = Project::new(
                ProjectId::new(1, serial).unwrap(),
                &report.workspace,
                name.into(),
            )
            .unwrap();
            report.projects.push(DiscoveredProject {
                project,
                identity: DirectoryIdentity {
                    device: 1,
                    inode: 9,
                },
            });
        }
        mark_identity_conflicts(std::slice::from_mut(&mut report));
        assert_eq!(report.projects.len(), 2);
        assert_eq!(report.counts.conflicts, 2);
        assert!(
            report
                .projects
                .iter()
                .all(|item| item.project.availability() == ProjectAvailability::Conflict)
        );
    }
}
