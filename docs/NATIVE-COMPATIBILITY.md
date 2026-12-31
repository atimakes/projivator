# Native compatibility

The native preview completed internal compatibility acceptance (M7).
Bash remains the primary launcher. For a current checkout, follow
[public verification](VERIFICATION.md). The [historical benchmarks](BENCHMARKS.md)
identify the measured inputs and summarize the results.

## Internal M7 verification

M7 was accepted internally on 2026-12-29 for 0.1.0-dev. All 23 automated
stages passed. The differential results were 153 matches and six approved
differences. The maintainer reported all 13 manual checks passed and
explicitly accepted M7, completing all 20 gates. Bash remains the entry
point. Product work and publication decisions remain separate.

For current checkouts see [Public verification](VERIFICATION.md).
The former M7 shell entry point now delegates to the full public profile.
Only the explicit benchmark profile measures performance.

The remaining sections describe historical acceptance. The original host
runner checked pinned uncommitted M7 inputs over M6 and an external
manifest. Its restrictions, evidence layout and measurements apply to
that preserved run. Public verification uses a fresh source snapshot.

## Boundaries

The host must have the reference ext4 topology, separate /tmp, an
unprivileged user, the local stable x86_64 Rust toolchain in the standard
rustup directory, GCC, Python 3, Bash, GNU utilities including /usr/bin/time, Bubblewrap, ShellCheck
and shfmt. Failure to create the namespaces or verify the mounts stops the
campaign. Do not retry with elevated privileges or relax mount checks.

The private ext4 tree is the root of a fresh Bubblewrap namespace. System
tools and the selected Rust toolchain are mounted read-only. PID, network
and mount namespaces are checked. The campaign uses a private tmpfs for
the unchanged historical suite, a separate synthetic HOME on the new
root, a fresh Cargo home and copied, hash-checked sources. Cargo uses
offline and locked operations. No host configuration or editor preferences
are imported. Only synthetic candidate PATH entries and the controlled
mock are used for dispatch. No changes to the Bash entry point are needed.

Stage children run in dedicated sessions. The runner drains stdout and
stderr concurrently, limits input to 1024 bytes, retains the session
leader until group cleanup, then reaps it. Each CLI case has a 5 or 10
second deadline and 512 KiB combined cap (64 KiB for editor probes).
Stage output is capped at 8 MiB. The historical suite also has a file
size limit and 120 second deadline. The outer 30 minute timeout and PID
namespace bound descendants that start their own sessions. A failed
safety check or infrastructure error stops the run. Review logs before
retrying. Never treat missing evidence as a pass.

## Evidence and gate index

Each execution prints a unique ignored target/m7-evidence.* directory.
Keep it private. The top-level files contain input hashes, host metadata,
integrity checks, campaign.log and status. The copied build tree remains
under root/work. Inside root/results, stages.csv contains stage states,
*.out and *.err preserve separate streams, and *.meta records commands,
exit codes and elapsed nanoseconds. A preflight failure can
precede creation of stage files. The process returns zero only for a
successful automated campaign. A nonzero result requires review. It does
not authorize acceptance or publication.

| Gate | Review input |
| --- | --- |
| NCG-01 | Baseline, document-check, historical.out and exact ordered 159 titles |
| NCG-02 | debug, release and binaries.sha256 |
| NCG-03 | host, versions, compiler metadata, format, clippy, shellcheck, shfmt |
| NCG-04 | HB-012–013, 064–066, 087–090, 135–136 and Rust CLI |
| NCG-05 | HB-014–070, 091, 137, 153–157, version-edges.csv and Rust CLI limits |
| NCG-06 | HB-001–011, 079–081 and Rust resolution/discovery tests |
| NCG-07 | Retry, EOF, selection-nul, HB-158–159 and terminal |
| NCG-08 | HB-082–086, 092–133 and terminal PTY checks |
| NCG-09 | HB-092–157, palette and corrupt asset fixtures |
| NCG-10 | HB-005, 010, 072–078, 132–133, 138, 158 and editor |
| NCG-11 | Rust security and replacement tests, separate mount, edges and editor |
| NCG-12 | tests/compatibility_objectives.csv joined to deviations.csv by HB ID |
| NCG-13 | Unfiltered stream pairs, mock logs, deviations.csv and version-edges.csv |
| NCG-14 | Namespace preflight, controls NC-01–18, ownership and cleanup |
| NCG-15 | Review main/terminal adapters, shared domain and discovery rules, presentation and Linux/editor boundaries against the pinned diff |
| NCG-16 | samples.csv, memory.csv, rss-calibration.csv, benchmark.out, core250/core1000 output and metadata |
| NCG-17 | Passed via maintainer-reported manual terminal acceptance |
| NCG-18 | Platform and residual risks below, editor and terminal contracts |
| NCG-19 | recovery, post-check and unchanged historical launcher/suite |
| NCG-20 | Explicit maintainer acceptance on 2026-12-29 |

The HB matrix lists each expanded historical check, source line, related
native suite and differential case number. The same number selects the
fixture and oracle in compatibility.py. Each candidate gets a freshly
created tree at the same path. Compare the raw stdout, stderr, status,
invocation count and exact project argument. Only the display oracle
strips expected SGR/PTY framing. The raw comparison remains mandatory.
The native child environment, descriptors and null streams have separate
expectations. No generic policy for arbitrary inherited FDs is implied.

### Deviation register

- M3-01 through M3-06 govern strict VERSION reads, special files, byte
  limits and path-free errors. The FIFO reference timeout is recorded
  separately from a native timeout, which fails the check.
- M5 governs byte-safe labels, ASCII selection and immediate SIGINT exit
  without an extra newline. Check the original argument before accepting
  the escaped control label.
- M6 restricts editor installation, environment and dispatch. The
  maintainer approved the HB-074 wording difference in PRJ-08.10.4.
  Only this case permits the following exact stderr lines, each terminated
  by one LF. Bash emits `Zed not found. Make sure zed is on PATH.`
  Rust emits `Zed not found. Make sure a supported Zed installation is on PATH.`
  Both must exit 127 with identical validated menu bytes and no launch
  attempt or log. NC-11–18 reject changes to either diagnostic, status,
  stdout, invocation evidence or objective. The expected split is 153
  PASS and six APPROVED_DEVIATION (016, 074, 076–078, 159). The earlier
  campaign retains its original HB-074 failure and exit 1.
- NB-01 remains deferred. NB-02 documents the observed inherited
  descriptor boundary. NB-03 rejects world-writable alias directories
  during discovery and revalidation. See EDITOR-VALIDATION.md.

PASS and documented APPROVED_DEVIATION are distinct. FAIL, ERROR, BLOCKED,
SKIP and NOT_RUN do not satisfy a mandatory gate. No optional omissions are
scheduled. The separate mount test must actually execute after the ordinary
Rust run. Safety failures can leave later cases NOT_RUN.

### Measurements and limitations

Latency runs use the release binary, five warmups (negative indices)
and 30 alternating pairs per workload. The 420 rows in samples.csv
include all warmups. Help approximates startup. Version, empty menu
and 250/1000-project pipe workloads measure launch through observed
completion. PTY timing ends on receipt of the full plain
`Select a project [0-250] > ` prompt before sending input. Fixture
creation is outside the timer. Python process creation, scheduling,
stream draining and exit observation (including a possible 100 µs
polling sleep) affect end-to-end times. The monotonic clock resolution
does not establish measurement accuracy. Interpret median, inclusive
IQR, empirical nearest-rank P95, extremes and paired differences as a
warm-cache observation on this host. No global cache flush is used.
The native core example separately reports 50 warm samples after five
warmups per size, excluding process startup from its internal timing.

Memory runs are independent of latency. GNU Time starts the measured
child after the measuring executable has replaced the Python image.
The outer Python wait no longer supplies RSS. Linux GNU Time %M is
the maximum resident set in KiB reported for the command, potentially
including a larger individual peak from descendants it waited for.
It does not sum simultaneous process-tree residency. In particular,
Bash helper processes may dominate. Each run checks successful command
and wrapper status, output and stderr separately. memory.csv contains
five fresh observations per candidate per workload and five per native
core size (70 rows). Core RSS includes fixture setup and the complete
benchmark process. The previous 17,808 KiB plateau and old stage RSS
are retained as invalid candidate measurements.

rss-calibration.csv records 2 and 18 MiB allocations in a fresh probe
interpreter with zero and 32 MiB additional parent allocation. The probe
writes and checks every page and measures the RssAnon increase (within
1 MiB). Require a 12–20 MiB peak difference for the 16 MiB increment
and at most 4 MiB shift from parent pressure. Missing, duplicate,
misordered, nonpositive or uniformly flat CLI RSS data fail validation.
There is no candidate ranking requirement.

The private host log records the revision, operating system, CPU and
affinity, RAM, limits, visible cgroup v2 hierarchy, load snapshots,
governors, available energy settings, filesystem and block properties.
Unavailable or unreadable optional values are marked unavailable.
A saved power profile may differ from live settings. See versions.out,
campaign.log, benchmark.out and the checksum files for toolchain, clock,
namespace and input details. Background load and energy conditions can
change during a run.

M7-RV-04 remains a limitation. An exception can interrupt capture before
partial streams are stored, including the intentional Bash FIFO timeout.
For M7-RV-05, NC-10 covers retained streams. The PID namespace bounds
escaped sessions at teardown without proving individual cleanup of every
possible descendant. M7-RV-06 limits this runner to the pinned M6 checkout
and exact uncommitted M7 inputs. It is specific to internal acceptance.

Manually verify narrow and wide layouts, resize, plain mode, retry, EOF,
zero, actual controlling-terminal Ctrl+C, safe unusual labels, mock return
and Bash recovery. These checks used an isolated mock. Separate HOME
mounts, nonstandard installations, same-inode changes, inode reuse,
the final editor path race, Unicode lookalikes and GUI readiness remain
outside the automated guarantee. Do not open a real editor for this run.
