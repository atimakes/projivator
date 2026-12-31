# Public verification

Use an unprivileged Linux x86_64 account and a reviewed Git checkout.
From the repository root run one command at a time.

```bash
bash tests/verify.sh --help
bash tests/verify.sh
bash tests/verify.sh --full
bash tests/verify.sh --benchmark
```

From another directory use a quoted path, for example
`bash "../Projivator checkout/tests/verify.sh" --full`.
The historical entry point `bash tests/run_m7_verification.sh` now delegates
to full verification. Neither command reproduces the pinned M7 acceptance
environment, historical measurements or manual acceptance checks.

## Profiles

| Required work | Default | Full | Benchmark |
| --- | --- | --- | --- |
| Snapshot, isolation, versions, Cargo metadata | yes | yes | yes |
| Bash regression (159), release build, reference mount test, Bash recovery | yes | yes | yes |
| Rust tests, rustfmt, Clippy, ShellCheck, shfmt | yes | yes | — |
| Publication gate regression (54), runner self-tests (34) | yes | yes | — |
| C mock, negative controls (18), executable and PTY tests (67) | — | yes | yes |
| Isolated editor launches (18), edge cases, differential (159) | — | yes | — |
| Discovery scaling, latency, RSS and calibration | — | — | yes |

The authoritative benchmark inventory in `tests/m7_campaign.py` has 14 stages,
in order: `preflight`, `versions`, `compiler`, `mock`, `controls`, `historical`,
`release`, `mount`, `terminal`, `core-build`, `core250`, `core1000`, `benchmark`
and `recovery`. The accepted campaign ran 50 stages across probe (2),
default (14), full (20) and benchmark (14). The previous console filter
omitted the two events for `core-build`. Use results/stages.csv for counts.

The profiles build the release binary and compile Rust tests in the test
profile. They do not build or hash a separate debug binary. Default and full
run the publication regression with `python3 -I -B` (360 seconds).

Full requires exactly 153 matching cases and the six approved differences
in [Native compatibility](NATIVE-COMPATIBILITY.md). Benchmark checks paired
output and fixture contracts within its workloads. Neither ordinary profile
takes performance samples.

## Host requirements

- Bash, Python 3.10+, Git with switch and restore, GNU coreutils, grep,
  sed, diffutils, findutils, util-linux (findmnt and script), GCC, binutils,
  C development headers, Bubblewrap with unprivileged user, PID, network
  and mount namespace support, procfs, PTYs and a file descriptor limit above 300.
- Rust with edition 2024 support and Cargo from the standard stable
  x86_64-unknown-linux-gnu rustup toolchain or the system installation
  under /usr if the stable directory is absent. Builds, tests, metadata
  and Clippy use offline locked Cargo with a fresh Cargo home.
- Default and full also need rustdoc, rustfmt, Clippy, ShellCheck and
  shfmt with switch-case indentation support. Only benchmark requires
  GNU Time at `/usr/bin/time`.
- Use a merged-/usr host with system tools under /usr/bin and no system
  zed on the isolated PATH. The kernel must support openat2 and the
  existing native ext4 mount policy. Allow space for disposable builds.
  The private root uses ext4 under verification-output or, if that filesystem
  differs, a sticky ext4 /tmp. The checkout itself need not be on ext4.

Trust the host, shell startup, local Git configuration, reviewed runner,
source and toolchain (including anyone with write access to them). Use
a dedicated toolchain tree without private data. This workflow does not
make arbitrary unreviewed code safe to run. No installation, privilege
escalation or network access is needed. The supervisor exposes read-only
/usr and, when selected, the stable toolchain. It supplies a private root,
synthetic HOME, controlled PATH, private devices, procfs and a separate
64 MiB tmpfs at /tmp. It checks namespace IDs, tool mounts and the shared
ext4 mount for HOME, workspace, target and results. The ignored Rust
mount-transition test must reject traversal onto /tmp. Editors are mocks.

## Source selection

Use a complete, stable checkout with a HEAD. The index selects paths.
The runner reads **working files**, including unstaged edits even when
the index contains different bytes. For new source modules use reviewed
index entries, including intent-to-add. The runner never stages anything.
For initial bootstrap the four untracked paths tests/verify.sh,
tests/verification.py, tests/verification_test.py and docs/VERIFICATION.md
are also recognized. Other nonignored untracked paths block verification.

Two exact paths have special metadata rules. Root-level `.gitattributes`
and `.github/workflows/qualify-linux.yml` must each be present in HEAD
and in the normal stage-zero index with Git mode `100644` when selected.
Their working files must be regular files without any execute bits.
Neither path is a bootstrap exception. An untracked qualification workflow
blocks verification, and staging it alone does not make it eligible.
Other workflows require separate review and explicit support.

The supervisor records the Git mode and SHA-256 of each selected metadata
file in the separate `metadata` map in source.json. It compares these
fingerprints during capture and after a successful run, even when the
checkout was already dirty. Neither file enters the sandbox copy.
Inventory checks do not authorize a workflow for dispatch.

The copy includes Cargo.toml, Cargo.lock, VERSION, bin/projivator,
the four publication controls, source and fixtures under src, examples
and tests (.rs, .py, .sh, .c, .csv), and branding and icon inputs
(.png, .svg, .txt, .json). Documentation and repository metadata are
excluded from the build. Ignored, unindexed files are excluded, including
new source and tests. Check a missing path with `git check-ignore -v -- path`.
For a deliberately included public source file, review its contents and
resolve any unintended ignore rule first. With index changes authorized,
use `git add --intent-to-add -- path` and check source.json on the next run.
Do not
force private or ignored material into the index. Unsupported layouts,
conflicts, deletions, sparse entries, symlinks, hard links, mount crossings
and files over 16 MiB block capture. Keep files still during verification.
The runner compares two inventories, checks copied bytes, preserves the
owner execute bit and checks the inventory again after successful execution.
This detects ordinary changes without providing a transactional filesystem
snapshot or defending against a malicious concurrent writer.

Each inventory permits at most 10,000 selected paths, 16 MiB per file,
128 MiB of file contents in total and 16 MiB of cumulative Git stdout.
These limits include metadata files read for change detection even when
excluded from the build. Each Git call also has a 15-second deadline.
A single 120-second preparation deadline covers checkout checks, host
probes, both inventories, copying, comparison and host evidence collection.
Namespace execution has its own 1,800-second deadline. The final inventory
after successful execution has a separate 120-second allowance and the same
size and count limits. Preparation and inventory limits yield BLOCKED (2).
Check storage performance and reduce the checkout size before retrying.
The three allowances total 2,040 seconds. Cleanup and evidence handling
can add time. Namespace and required stage timeouts, including versions,
yield FAIL (1). Late completion counts as timeout even after a zero exit.

Use the standalone single-threaded entry point with default SIGCHLD,
unblocked SIGALRM, no pending alarm and no active real-time timer.
Incompatible alarm ownership yields BLOCKED before timer replacement.
The runner restores handlers and leaves the signal mask unchanged.
Deferred signals replay after handler restoration even if registration or
cleanup raises an exception. The original error remains in the exception chain.
A delivered SIGINT handled as KeyboardInterrupt during verification or
a handled SIGTERM yields FAIL (1). An inherited ignored or blocked SIGINT
may prevent delivery. Interruptions outside the guarded run can terminate
Python without a summary.

## Results and troubleshooting

- **PASS (0)** means every required stage passed. Help also returns 0
  without running tests.
- **FAIL (1)** means a required check failed or timed out, or the invocation
  was invalid. Inspect the first failing stage. Later stages may be NOT_RUN.
- **BLOCKED (2)** means a prerequisite, isolation, source or evidence
  requirement could not be met. Inspect the reported condition, campaign.log
  and versions.err when present. Use a compatible host if namespace creation
  is denied. Do not bypass isolation or run as root.

Each run prints its private ignored `verification-output/<profile>-*/`
directory. summary.json records profile, outcome, exit and elapsed seconds.
source.json records HEAD, dirty state, index fingerprint, file modes and
SHA-256 digests. host and campaign.log contain local environment and
isolation diagnostics. results/stages.csv lists stage states. Stage .meta,
.out and .err files contain commands, timing, exit codes and raw output
when available. Early failures can leave partial evidence. Treat all
diagnostics as host-specific and private. Never publish them automatically.
Stage deadlines are 120 seconds, 240 for Rust tests and measurements,
360 for scanner regression and differential, with an overall 1800-second
namespace deadline. Stage process groups and namespace teardown contain
descendants. The host defers handled interrupts during child registration
and group cleanup, signals the owned group before reaping its leader and
allows two seconds for the reap. It attempts to remove its disposable
workspace on exit. Uninterruptible kernel operations can delay deadlines
and cleanup. SIGKILL or host failure can leave processes, temporary files
or incomplete evidence. The completion marker requires exactly one START followed
by PASS for each stage in profile order, matching CSV records and stage
evidence files.

For a focused namespace and tool check only, run from the checkout root.

```bash
python3 -IB -c 'import sys; sys.path.insert(0,"tests"); import verification; sys.exit(verification.main([], probe=True))'
```

This checks standard tools and mounts without compiling or testing the
product. A successful probe does not establish profile acceptance.

## Measurements and publication

See [Benchmarks](BENCHMARKS.md) for the historical M7 comparison and
its measurement limits. The profile below collects a separate dataset.

Benchmark retains five warmups and thirty timed samples for each Bash
and native pair across help, version, empty, menu250, prompt250 and
menu1000 (420 rows in samples.csv). Only prompt250 measures time to
the prompt. Other timings include process completion. Separate GNU Time
child measurements produce 60 CLI and 10 discovery RSS rows in memory.csv.
rss-calibration.csv records four parent/fixture size combinations.
Process maximum RSS does not measure simultaneous process-tree memory.
core250.out and core1000.out retain 50 discovery timings each, excluding
fixture setup. Both commands must exit successfully with empty stderr.
The CSV header must be `projects,iteration,elapsed_ns`. Each row must match
the requested project count, with iterations 1 through 50 in order and
positive integer nanoseconds. Compare results only with suitable environment controls.
New measurements cannot establish equivalence to the M7 reference host.

Gate regression uses synthetic repositories. It does not scan this checkout
for publication. A committed snapshot scan covers only that commit.
Review dirty changes separately, inspect and scan the actual staged snapshot,
and explicitly scan complete outgoing history before transfer. Follow
[Publication safety](PUBLICATION-SAFETY.md) for final validation. No
verification profile authorizes publication.
