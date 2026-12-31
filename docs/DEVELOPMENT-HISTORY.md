# Development history

This curated account follows the [changelog](../CHANGELOG.md) through
the first eleven Projivator commits. The complete Git history contains
the individual changes. These dates mark development milestones, not
product releases.

## Origins and initialization

Atilla Uygur-Bicil (Atillium) developed the private Atillium Dev Launcher
v0.1.0 before bringing its Bash workflow into Projivator. The version
belongs to that predecessor. Projivator remains at `0.1.0-dev`.
The maintainer directed the work with substantial assistance from
ChatGPT and Codex across design, implementation, testing and review.
See the [development disclosure](../README.md#human-led-ai-assisted-development).

| Date | Commit | Milestone |
| --- | --- | --- |
| 2026-12-20 | `98ec0ab` | Initialized the Projivator project structure. |
| 2026-12-20 | `b84c898` | Imported the Bash launcher and tests, adapting the identity and responsive terminal display. |

## Native development

The existing Bash behavior supplied the baseline. Toolchain preparation
and the first native executable preceded the incremental migration of
each user-facing operation.

| Date | Commit | Milestone |
| --- | --- | --- |
| 2026-12-21 | `be98892` | Established Rust and Cargo as the native foundation. |
| 2026-12-21 | `649d731` | Added native CLI help and secure version validation. |
| 2026-12-21 | `cc871b6` | Implemented secure native project discovery. |
| 2026-12-22 | `97ac452` | Enabled the numerical terminal menu and branding. |
| 2026-12-22 | `94f0645` | Integrated validation and launch for the reference Zed installation. |
| 2026-12-29 | `084b7dc` | Completed internal compatibility acceptance and hardened Zed alias checks. |

The compatibility milestone, M7, passed all 23 automated stages. Of 159
historical objectives, 153 matched and six had approved differences.
The maintainer reported 13 successful manual checks and accepted all 20
gates. Bash remained the entry point. The [compatibility record](NATIVE-COMPATIBILITY.md)
explains the differences and [benchmarks](BENCHMARKS.md) identify the
pre-commit inputs used for timing.

## Publication preparation

| Date | Commit | Milestone |
| --- | --- | --- |
| 2026-12-30 | `b106bce` | Established MIT licensing and separate graphical branding permissions. |
| 2026-12-30 | `cf5dc70` | Introduced the offline publication safety gate. |
| 2026-12-30 | `4469a16` | Added isolated public verification and benchmark profiles. |

The next development phase, M8, focuses on configuration, setup and
editor choice. The [roadmap](../ROADMAP.md) describes the remaining
standalone product work.
