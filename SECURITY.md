# Security policy

Projivator is a pre-alpha development preview (`0.1.0-dev`). The current
development code is the focus of security review. There is no stable
release maintenance or backport schedule.

## Reporting a vulnerability

**Keep sensitive details out of public issues, discussions and pull
requests.** GitHub private vulnerability reporting is the intended
channel. Activation and verification are pending. No verified private
reporting endpoint is available here yet.

Until the channel is confirmed, keep the report private. Before publishing the
repository, the maintainer must enable GitHub private vulnerability
reporting, verify the reporting route and replace this pending notice
with final instructions.

Prepare a minimal report using synthetic data. Include the affected
revision, Bash or native implementation, relevant platform details,
expected and observed behavior, possible impact and safe reproduction
steps. Remove credentials, private paths, real project names and personal
data. Keep raw verification evidence private.

## Security boundaries

- Run reviewed sources and trust the local toolchain, workspace and
  editor. The Bash launcher relies on `PATH` and separate path checks
  that can race concurrent changes.
- Native discovery restricts traversal. Native launch revalidates the
  project and editor, but the editor resolves the project path again.
  Executable checks cannot authenticate Zed. See the
  [editor validation contract](docs/EDITOR-VALIDATION.md).
- [Isolated verification](docs/VERIFICATION.md) uses synthetic workspaces
  and mock editors. Review source before running it. Isolation does not
  establish that arbitrary code is safe.
- [Publication checks](docs/PUBLICATION-SAFETY.md) help detect accidental
  disclosures. Human review remains necessary.
