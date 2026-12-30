# Projivator - Development Instructions

## Project

Projivator is a development workspace manager.

Its purpose is to simplify project discovery, navigation,
editor selection and development workflows.

The initial target platform is Linux.

## Working Agreement

- Understand the task before making changes.
- Propose a plan for substantial changes.
- Implement only the approved scope.
- Keep changes small, focused and reviewable.
- Preserve existing functionality.
- Ask before introducing dependencies.
- Report uncertainties, limitations and failed tests.
- Do not silently change project requirements.

## Approval Requirements

Explicit user approval is required before:

- Creating Git commits or tags.
- Pushing changes to remote repositories.
- Creating pull requests or releases.
- Deleting existing project files.
- Installing system packages.
- Changing system configuration.
- Modifying licensing or trademark policies.
- Accessing files outside the project workspace.

## Security

- Never access, disclose or commit credentials.
- Do not read private SSH keys or authentication tokens.
- Never use sudo without explicit approval.
- Do not execute untrusted downloaded scripts.
- Do not use eval to execute user-controlled input.
- Validate paths and external command arguments.
- Avoid unintended filesystem modifications.
- Keep network access disabled unless explicitly required.

## Privacy

- Do not collect telemetry by default.
- Do not transmit project information without consent.
- Do not include personal paths in public documentation.
- Do not include private contact details in source files.
- Use isolated temporary directories for tests.

## Code Quality

- Use English for source code and public documentation.
- Prefer readable and maintainable implementations.
- Avoid unnecessary dependencies.
- Handle errors and edge cases explicitly.
- Keep application logic separate from presentation.
- Add tests for new functionality and bug fixes.
- Maintain compatibility with documented platforms.

## Testing

- Run relevant tests after changes.
- Use mock editors and isolated test workspaces.
- Never modify real user projects during tests.
- Report actual test results.
- Run git diff --check before completing a task.

## Documentation

- Update documentation when behavior changes.
- Keep VERSION and CHANGELOG.md consistent.
- Do not invent completed features.
- Distinguish planned and implemented functionality.

## Completion Report

After completing an implementation task, report:

1. Summary of changes.
2. Modified and created files.
3. Tests performed and results.
4. Security considerations.
5. Known limitations.
6. Suggested next steps.

Do not commit or publish changes automatically.

## Publication safety

- Follow docs/PUBLICATION-SAFETY.md before publication. Review changes to
  the scanner, policy and hooks independently before trusting them.
- Inspect the staged snapshot and explicitly scan complete outgoing history
  before transfer. Resolve blocks, mandatory reviews and scan failures first.
- Keep private evidence outside Git. Never rely on ignore rules, hooks or
  hosted CI alone. Hook activation requires separate maintainer approval.
