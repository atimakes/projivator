# Contributing to Projivator

Projivator `0.1.0-dev` is a Linux-first pre-alpha preview. Useful
contributions include reproducible bugs, documentation corrections,
accessibility feedback, test cases and focused changes to the Bash
launcher or native preview. Check the [roadmap](ROADMAP.md) before
proposing a new workflow.

## Prepare a change

1. Describe the problem, expected behavior and smallest useful change.
   Identify the implementation and relevant platform. Discuss substantial
   changes before implementation.
2. Start from reviewed sources. Follow the [build instructions](README.md)
   and [architecture overview](docs/ARCHITECTURE.md). Keep changes small
   and preserve existing behavior unless a change is agreed.
3. Discuss new dependencies before adding them. Explain the need,
   alternatives, license, security impact and maintenance cost.
4. Add regression tests for fixes and coverage for new functionality.
   Use isolated workspaces, synthetic data and mock editors. Never test
   against real user projects.
5. Update affected English documentation and the unreleased
   [changelog](CHANGELOG.md). Distinguish planned features from working
   commands. Check links, examples and whitespace for documentation edits.

## Verify the change

Read the [verification guide](docs/VERIFICATION.md) for host requirements,
source selection and isolation limits. Review code before running it.
For implementation changes, run the relevant tests and the default
profile from the checkout root on a supported host.

```bash
bash tests/verify.sh
```

Use `bash tests/verify.sh --full` for changes affecting compatibility,
terminal behavior or editor launch. Reserve `bash tests/verify.sh --benchmark`
for explicit measurements. For documentation-only changes, check the
edited documents directly. The build snapshot excludes documentation
and ordinary untracked files can block verification.

## Submit for review

Provide a concise change summary, reproduction steps with synthetic
examples, test commands, actual results and remaining limitations.
Report failures and checks you could not run. Explain any compatibility
differences or changes to security boundaries. Keep raw logs, local
paths, credentials and private project data out of submissions. Follow
the [security policy](SECURITY.md) for sensitive findings.

If you use AI assistance, review the output yourself. Explain material
assistance and verify correctness, security and third-party rights.
You remain responsible for the changes you submit.

The [MIT License](LICENSE) covers eligible software and documentation.
Review the [separate graphical permissions](BRANDING.md) before proposing
artwork changes.

The maintainer reviews scope, behavior, tests, security and documentation
before acceptance. Publication is a separate decision under the
[publication safety process](docs/PUBLICATION-SAFETY.md). Verification
alone cannot authorize a transfer.
