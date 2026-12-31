# Roadmap

The current public development snapshot is **`0.1.0-dev` (pre-alpha)**.
The [Bash launcher and native Rust preview](README.md) support fixed
workspace discovery, numerical selection and Zed launch. Native
[compatibility acceptance](docs/NATIVE-COMPATIBILITY.md) established a
baseline for product work.

Future versions below are provisional planning targets with no promised
dates. The [changelog](CHANGELOG.md) covers implemented changes.

## 0.1.0 — Standalone workspace manager

The first product milestone retains the following objectives. Existing
discovery and navigation provide a starting point.

| Area | Product and quality objectives |
| --- | --- |
| Navigation | Automatic project discovery, interactive terminal menu, configurable project directories, custom categories and project search |
| Project actions | Open a project in the chosen editor, a terminal or a file manager |
| Editors and IDEs | Automatic detection, manual addition, repeat detection, installation type identification and distinction between multiple installations |
| Editor selection | Multiple selection, select all, deselect all, alphabetical sorting, search, filters and a default editor |
| Installation and setup | Installation assistant, first-run setup assistant and configuration preview before saving |
| Quality | Automated detection tests, simulated editor installations, coverage of different installation types, GitHub Actions, a compatibility overview and cross-distribution testing |

The setup decision (DEC-017) keeps the assistant in this milestone.
Offer it on first run and allow users to run it again or configure
manually. Respect existing settings, detect editors, let users choose
editors and a default, configure categories and directories, then show
discovered projects and a summary. Save only after confirmation. Users
must be able to cancel without changes. Do not install software automatically.

### Remaining product work (M8)

The [architecture](docs/ARCHITECTURE.md) calls for small increments in
this order, with component review before implementation.

1. Validate local configuration.
2. Implement safe persistence, conflict handling and recovery.
3. Make workspaces and categories configurable.
4. Detect editors and their installations without launching them.
5. Support editor activation and default selection.
6. Add the setup assistant with a preview.
7. Implement project search and the remaining product objectives above.
8. Test installation and compatibility for release.

Keep processing local by default, avoid telemetry and unnecessary
privileges, preserve configuration compatibility and give users control
over changes and transmission of project data.

## 0.2.0 — Smart workspace and early Zed integration

Extend the current Zed launch workflow. A native Zed extension depends
on API feasibility. Other objectives include Git status and branch
display, recent projects, favorites, customizable colors, a project
dashboard, project-specific editor selection, language detection, smart
editor selection, privacy mode and configuration import and export.

## 0.3.0 — Broader editor and IDE integration

Build on basic editor selection with deeper integrations, project
templates and creation, GitHub integration, custom actions, extended
project information and individual project profiles.

## 0.4.0 — Graphical experience

Explore a graphical interface, desktop integration, graphical editor
detection, checkboxes and selection controls, a graphical project overview
and drag-and-drop. System tray integration is optional. GPUI remains a
candidate pending evaluation.

## 1.0 — Stable product

Aim for dependable installation, predictable behavior, documented
compatibility, maintainable configuration and a security maintenance
process. Formal release criteria remain open.

## Longer-term direction

Platform goals include macOS and Windows support. Community compatibility
reports could extend the test matrix. A plugin system, remote development
environments, SSH projects and container integration remain ideas.
