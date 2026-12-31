# Architecture

Projivator has two entry paths in this development preview. The primary
[Bash launcher](../bin/projivator) discovers projects, renders a menu and
runs the `zed` executable found on `PATH` with `--new` and the selected
path. The native executable implements the same workflow independently.
It uses stricter filesystem and editor policies.

## Native execution flow

1. [CLI orchestration](../src/main.rs) handles help, version and menu
   selection. [Library exports](../src/lib.rs) expose the native components
   and enforce the Linux x86_64 build boundary.
2. [Version and banner loading](../src/version.rs) locates resources from
   the development executable. The version comes from [VERSION](../VERSION).
3. [Discovery](../src/discovery.rs) resolves the fixed workspace categories
   and builds a snapshot using [domain types](../src/domain.rs).
   [Linux filesystem operations](../src/linux_fs.rs) restrict descriptor-relative
   lookups with `openat2`. The reference policy requires an ext4 root and
   rejects symbolic links and mount transitions during project traversal.
4. [Presentation](../src/presentation/) formats the banner, project labels
   and menu choices. [Terminal handling](../src/terminal.rs) supplies
   terminal-specific behavior. A number identifies a position in the
   displayed snapshot. Escaped labels are never used as launch paths.
5. The [editor adapter](../src/editor.rs) validates the reference Zed
   installation and rechecks the selection before dispatch. It executes
   the validated file descriptor with `execveat` and passes the original
   absolute project path as one argument.

A successful launcher exit cannot confirm GUI readiness. Zed resolves
the project path itself, leaving a final opportunity for replacement.
The Bash launcher has separate check/open races. Neither path authenticates
editor provenance. See the [editor contract](EDITOR-VALIDATION.md) and
[terminal contract](TERMINAL-CONTRACT.md) for precise behavior.

## Verification boundaries

[Tests](../tests/) compare the implementations using synthetic directories,
mock editors and terminal fixtures. The [compatibility record](NATIVE-COMPATIBILITY.md)
documents accepted differences. [Public verification](VERIFICATION.md)
works from a fresh snapshot. Maintainers separately review the
[publication controls](PUBLICATION-SAFETY.md) in [tools](../tools/) and
[local hooks](../.githooks/).

## Planned architecture

The [roadmap](../ROADMAP.md) adds validated local configuration, safe
persistence and recovery, configurable discovery and separate editor
detection and activation. Future CLI, terminal UI and graphical interfaces
should share core behavior while keeping rendering independent. Git and
other service integrations remain future adapters. Component choices
still require evaluation before implementation.
