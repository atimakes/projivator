# Changelog

All notable changes to Projivator will be documented here.

## [Unreleased]

### Added

- Added isolated default, full and explicit benchmark verification profiles
  with working-tree snapshots, runner self-tests and local evidence.
  The former M7 shell entry point now selects full verification.

### Security

- Added an offline publication gate for the index, commits, history and
  outgoing branches, with optional local hooks and synthetic tests.
  Hardened snapshot and control verification, credential detection, policy
  validation, resource limits and report privacy. Reconciled index counts and
  added commit-specific review of historical controls. Activated seven
  independently reviewed synthetic test matches.

- Reject world-writable Zed alias directories on discovery and revalidation.
  Keep the user-owned 0775 alias directory under a private 0700 .local.

### Added

- Added MIT licensing for eligible Projivator materials, including earlier
  eligible revisions, the color palette and the terminal banner.
- Documented separate graphical branding permissions and human-led,
  AI-assisted development. Declared MIT in Cargo metadata and excluded
  the seven separately governed graphics from the package.
- Added an isolated Bash/native compatibility campaign covering 159
  historical objectives, fault injection, PTY timing and calibrated
  peak RSS measurements. Internal M7 acceptance on 2026-12-29 includes
  six approved differences and 13 maintainer-reported manual checks.
  The Bash launcher remains the entry point.
- Initial local project structure.
- Git repository initialization.
- Development instructions for AI-assisted workflows.
- Initial project documentation.
- Central development version file.
- Git ignore rules.
- Imported Atillium Dev Launcher v0.1.0 and its automated tests.
- Added isolated tests for valid and invalid Semantic Versioning 2.0.0
  strings, version file errors and safe handling of untrusted input.
- Responsive Projivator V001 terminal branding with a horizontal
  violet-to-blue-to-turquoise gradient, compact and narrow headers,
  and an ASCII fallback for missing or invalid banners.
- Terminal capability detection for True Color, indexed and basic ANSI
  output, with isolated rendering and asset validation tests.

### Changed

- The launcher version test now reads the expected value from `VERSION`.
- Renamed `bin/dev` to `bin/projivator` and `tests/test-dev.sh` to
  `tests/test-projivator.sh`. No compatibility alias is installed.
- Updated the help text and menu identity to Projivator. Long versions
  remain complete in redirected output and with `--version`.

### Fixed

- The launcher accepts prerelease identifiers and build metadata.
- Version validation rejects leading zeros in major, minor, patch and
  numeric prerelease identifiers.

### Technical debt

- Review tests that check only an exit code or the absence of output.
  An early startup failure can mimic an editor failure or make checks
  for hidden project names and terminal escapes pass on empty output.
- Review early termination in terminal and menu tests. With `set -e`,
  a failed terminal command can stop the suite. A menu prompt timeout
  also exits before later checks and the final summary.

### Planned

- Define application architecture.
- Implement configurable project discovery.
- Implement editor and IDE detection.
- Separate the CLI, TUI and GUI interfaces.
