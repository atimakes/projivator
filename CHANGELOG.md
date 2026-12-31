# Changelog

## [Unreleased]

Development preview `0.1.0-dev`. The [development history](docs/DEVELOPMENT-HISTORY.md)
records the dates and commits behind these changes.

### Added

- Initialized the repository, development instructions, documentation,
  ignore rules and central `VERSION` file.
- Imported Atillium Dev Launcher v0.1.0 and its tests. Added responsive
  V001 terminal branding with Unicode, compact ASCII and narrow headers,
  True Color, indexed and basic ANSI output, plus asset validation tests.
- Established the Rust/Cargo foundation, native help and version handling,
  project discovery, numerical menu and restricted Zed reference launch.
- Added isolated Bash/native compatibility checks, fault injection, PTY
  timing and calibrated maximum RSS measurements. Internal acceptance
  covered 159 objectives with six approved differences and 13
  maintainer-reported manual checks. Bash remains the primary entry point.
- Established MIT licensing for eligible materials, including earlier
  eligible revisions, the palette and terminal banner. Documented separate
  permissions for seven graphical assets and excluded them from the Cargo
  package. Declared MIT in Cargo metadata.
- Added isolated default, full and explicit benchmark profiles with
  working-tree snapshots, runner self-tests and local evidence.
- Documented the architecture, historical measurements, contribution and
  security guidance, roadmap and human-led, AI-assisted development.

### Changed

- Renamed `bin/dev` to `bin/projivator` and `tests/test-dev.sh` to
  `tests/test-projivator.sh`. No compatibility alias is installed.
- Updated menu and help identity. Version tests read `VERSION`. Long
  versions remain complete in redirected output and with `--version`.
- Redirected the former M7 shell entry point to full public verification.

### Fixed

- Added support for SemVer prerelease identifiers and build metadata. The launcher
  rejects leading zeros in major, minor, patch and numeric prerelease identifiers.
  Added isolated coverage of malformed files and untrusted input.

### Security

- Added bounded native version reads, descriptor-relative discovery and
  revalidation of project and editor identities before native dispatch.
- Reject world-writable Zed alias directories during discovery and
  revalidation while allowing the user-owned 0775 alias directory under
  a private 0700 `.local`.
- Added the offline publication gate for the index, commits, history and
  outgoing branches, with optional hooks and synthetic tests. Hardened
  snapshot and control verification, credential detection, policy checks,
  resource limits and report privacy. Reconciled index counts and added
  commit-specific historical control review and seven independently
  reviewed synthetic test matches.

### Open technical debt

- Review tests that check only exit status or missing output. An early
  startup failure can mimic editor failure or make checks for hidden
  names and terminal escapes pass on empty output.
- Review early termination in terminal and menu tests. With `set -e` a
  failed terminal command can stop the suite. A menu prompt timeout can
  prevent later checks and the final summary.
