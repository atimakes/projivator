# Benchmarks

## Historical comparison on 2026-12-29

Performance Baseline 003 compared Projivator's Bash launcher with its
native Rust release build during internal compatibility work (M7).
The measured source was `94f0645` plus reviewed pre-commit M7 changes.
The [acceptance commit](DEVELOPMENT-HISTORY.md) was `084b7dc`.
These figures describe the earlier measured inputs. They do not measure
the acceptance commit, the later verification infrastructure at `4469a16`
or a reader's current checkout.

## Reference environment

| Component | Recorded configuration |
| --- | --- |
| System | Ubuntu 26.10, Linux 7.3.0-15-generic, x86_64 |
| Processor | AMD Ryzen 3 PRO 4350G, 8 logical CPUs available |
| Memory and storage | Approximately 30.7 GiB RAM, ext4 with a separate temporary tmpfs |
| Power | Performance governor and performance energy preference |
| Build tools | Rust and Cargo 1.100.1, LLVM 23.1.5, GCC 15.3.0, GNU ld 2.47 |
| Runtime and measurement | Bash 5.3.9, Python 3.14.8, GNU Time 1.10 |

## End-to-end latency

Each workload used isolated synthetic directories, five warmups per
implementation and 30 measured pairs with alternating candidate order.
Across six workloads, 420 observations included 360 measured runs.
The monotonic timer excluded fixture creation.

- `help` approximates startup. `version` requests the version.
- `empty` opens an empty menu. `menu250` and `menu1000` use pipes
  with 250 and 1,000 projects respectively.
- `prompt250` ends when the full plain prompt arrives on a 90-column
  pseudoterminal (PTY), before input. All other timings end at observed
  process completion.

Times are in milliseconds. IQR is the difference between inclusive
quartiles. P95 uses the empirical nearest rank.

| Workload | Implementation | Median | IQR | P95 | Min | Max |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| help | Bash | 2.2352 | 0.0479 | 2.2981 | 2.1904 | 2.3025 |
| help | Rust | 1.1192 | 0.0415 | 1.1559 | 0.9128 | 1.1601 |
| version | Bash | 6.9791 | 0.2233 | 7.3884 | 6.7903 | 7.4307 |
| version | Rust | 1.2553 | 0.1117 | 1.3679 | 1.1500 | 1.4760 |
| empty | Bash | 7.5449 | 0.2084 | 8.0973 | 7.3819 | 8.2003 |
| empty | Rust | 1.4535 | 0.0769 | 1.6851 | 1.3661 | 1.6869 |
| menu250 | Bash | 14.9978 | 0.2588 | 15.3818 | 14.7834 | 15.3853 |
| menu250 | Rust | 3.4467 | 0.1969 | 3.6784 | 3.2151 | 3.7007 |
| prompt250 | Bash | 33.6140 | 0.5723 | 34.6926 | 31.8715 | 37.5305 |
| prompt250 | Rust | 4.2321 | 0.4100 | 4.4569 | 3.2881 | 4.4600 |
| menu1000 | Bash | 36.7939 | 0.4810 | 37.3748 | 36.2157 | 37.4603 |
| menu1000 | Rust | 9.1244 | 0.1826 | 9.4853 | 8.7907 | 9.5545 |

For example, the median wait for the 250-project prompt was 33.6140 ms
with Bash and 4.2321 ms with Rust. This endpoint excludes editor startup.

## Native discovery in isolation

The native core example timed discovery internally after five warmups,
with 50 measured iterations per size. The timer excludes process startup
and fixture creation. Separate memory runs include the entire benchmark
process, including setup. Timing columns use milliseconds.

| Projects | Median | IQR | P95 | Min | Max | Median peak RSS (KiB) | Max peak RSS (KiB) |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 250 | 1.5698 | 0.0053 | 1.5804 | 1.5615 | 1.5870 | 2620 | 2628 |
| 1000 | 6.2946 | 0.4582 | 6.5608 | 5.9565 | 6.5767 | 2860 | 2900 |

The larger fixture took about four times as long at the median.
Two fixture sizes cannot establish a general scaling law.

## Maximum resident set size

Separate memory runs used five fresh processes per implementation and
workload, plus five per native core size (60 CLI and 10 core observations).
GNU Time measured command maximum resident set size (RSS) in KiB.
Each column summarizes individual peaks.

| Workload | Bash median | Rust median | Bash maximum | Rust maximum |
| --- | ---: | ---: | ---: | ---: |
| help | 4016 | 2340 | 4108 | 2448 |
| version | 10540 | 2496 | 10600 | 2612 |
| empty | 10484 | 2596 | 10636 | 2620 |
| menu250 | 10420 | 2608 | 10552 | 2652 |
| prompt250 | 10496 | 2616 | 10552 | 2632 |
| menu1000 | 10548 | 2876 | 10568 | 3036 |

A waited-for child such as a Bash helper can determine the peak. The
metric does not sum simultaneous memory use across the process tree.
Five observations give limited information about rare peaks.

Calibration touched and checked pages in fresh processes with 2 and
18 MiB allocations under 0 and 32 MiB of added parent pressure. Peak
differences were 16,368 and 16,384 KiB respectively, inside the expected
12–20 MiB range. Parent pressure shifted the peaks by 24 and 8 KiB,
below the 4 MiB limit. Earlier invalid flat readings and stage-level
memory values are excluded.

## Interpretation and new measurements

These warm-cache observations came from one host with no global cache
flush. Scheduling, background load, energy settings, process creation,
stream handling and polling sleeps of up to 100 microseconds can affect
the results. Clock resolution does not establish accuracy. These figures
cannot predict GUI readiness, performance on other systems or memory
savings for arbitrary workloads. External product comparisons remain a
future research idea.

For a separate local campaign, review the [verification requirements](VERIFICATION.md)
and run the explicit profile from the repository root.

```bash
bash tests/verify.sh --benchmark
```

Record the source state and environment with new results. Keep raw
evidence private and separate each campaign from this historical baseline.
