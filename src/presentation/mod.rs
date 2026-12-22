//! Line-oriented presentation of an immutable discovery snapshot.
//! No filesystem mutation, executable lookup or editor launch occurs here.

mod branding;
mod names;
mod selection;

pub use branding::{Banner, ColorMode, TerminalProfile, render_header};
pub use names::display_name;

use crate::discovery::{DiscoveredProject, DiscoverySnapshot, WorkspaceStatus};
use std::io::{self, BufRead, Write};

#[derive(Debug)]
pub enum Choice<'a> {
    Eof,
    Exit,
    Invalid,
    Project(&'a DiscoveredProject),
}

pub struct Menu<'a> {
    snapshot: &'a DiscoverySnapshot,
}

impl<'a> Menu<'a> {
    pub fn new(snapshot: &'a DiscoverySnapshot) -> Self {
        Self { snapshot }
    }

    pub fn project_count(&self) -> usize {
        self.snapshot.project_count()
    }

    /// The selection is resolved in precisely the same order used to draw
    /// the menu; no path reconstruction, persistent ID or launch permission.
    pub fn read_choice(&self, input: &mut impl BufRead) -> io::Result<Choice<'a>> {
        match selection::read_number(input, self.project_count())? {
            selection::Number::Eof => Ok(Choice::Eof),
            selection::Number::Invalid => Ok(Choice::Invalid),
            selection::Number::Value(0) => Ok(Choice::Exit),
            selection::Number::Value(n) => Ok(self
                .snapshot
                .workspaces
                .iter()
                .flat_map(|root| &root.projects)
                .nth(n - 1)
                .map_or(Choice::Invalid, Choice::Project)),
        }
    }

    pub fn render(
        &self,
        output: &mut impl Write,
        version: &str,
        profile: TerminalProfile,
        banner: Option<&Banner<'_>>,
    ) -> io::Result<()> {
        render_header(output, version, profile, banner)?;
        let p = profile.palette();
        let mut number = 0;
        for root in &self.snapshot.workspaces {
            writeln!(
                output,
                "\n  {}{}{}",
                p.heading,
                root.workspace.category().label(),
                p.reset
            )?;
            for item in &root.projects {
                number += 1;
                let label = display_name(item.project.name(), profile.unicode_names());
                writeln!(
                    output,
                    "  {}{number:3}{}   {label}{}",
                    p.number, p.reset, p.reset
                )?;
            }
            let message = match root.status {
                WorkspaceStatus::Complete if root.projects.is_empty() => Some("No projects found."),
                WorkspaceStatus::Complete => None,
                WorkspaceStatus::Missing => Some("Directory not found."),
                WorkspaceStatus::Inaccessible => Some("Directory is not accessible."),
                WorkspaceStatus::Unsafe if root.root_errno == Some(40) => {
                    Some("Symbolic link in directory path. Skipped.")
                }
                WorkspaceStatus::Unsafe => {
                    Some("Unsafe directory path or mount boundary. Skipped.")
                }
                WorkspaceStatus::Invalid => Some("Invalid directory path. Skipped."),
                WorkspaceStatus::Unavailable => Some("Workspace unavailable."),
                WorkspaceStatus::Incomplete => Some("Project list incomplete."),
            };
            if let Some(text) = message {
                writeln!(output, "        {}{text}{}", p.muted, p.reset)?;
            }
            if root.counts.conflicts > 0 {
                writeln!(
                    output,
                    "        {}Project identity conflicts detected.{}",
                    p.muted, p.reset
                )?;
            }
        }
        writeln!(output, "\n  {}0{}   Exit", p.number, p.reset)
    }

    pub fn prompt(&self, output: &mut impl Write, profile: TerminalProfile) -> io::Result<()> {
        let p = profile.palette();
        write!(
            output,
            "\n  {}Select a project [0-{}] > {}",
            p.number,
            self.project_count(),
            p.reset
        )?;
        output.flush()
    }
}
