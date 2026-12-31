# Native terminal interaction

The native menu lists projects and dispatches a selection through the
[Zed adapter](EDITOR-VALIDATION.md). The initial menu milestone (M5)
preceded launch support. Its selection restrictions describe that phase.
The M6 update at the end records the current launch behavior.

## Initial native terminal contract (M5)

Status: internal implementation contract; not a new public CLI or release promise.

Sources: historical Bash reference, PRJ-07.7 v1.1 and Review 003,
PRJ-07.9 / PRJ-07.10, ARCH-DEC-014–016 and ARCH-DEC-022.

## Boundaries

- Retain the three M4 discovery categories, original bytes and deterministic
  list order. Rendering is read-only and uses typed snapshot results.
- Menunumbers are positions in one immutably borrowed snapshot, not durable
  identifiers. A selected record is an observation, never launch authorization.
- Through M5 no native editor is launched; M6 owns fresh validation and the
  controlled editor adapter. Historical Bash entry point remains unchanged.
- Distinguish complete empty roots from missing, inaccessible, unsafe, invalid,
  unavailable and incomplete roots. Report observed identity conflicts.
- No new commands, persistent state, network, dependencies or setup behavior.

## Terminal presentation

- Redirected stdout: plain stable version header, categories and prompt.
- Interactive stdout: simple below 45 columns or unknown width; compact from
  45 to 89; full V001 from 90 with UTF-8 locale and a valid V001 banner.
- TERM=dumb always yields a simple plain interactive header. Inspect stdout,
  not stdin, for width/capability. TERM or COLORTERM is advisory, never rendered.
- Nonempty NO_COLOR disables all styling; unrecognized TERM defaults to plain
  unless a recognized explicit COLORTERM capability applies. Preserve the
  reference RGB gradient, indexed and basic ANSI palette.
- Omit overlong version in interactive compact/full headers. The version
  command and redirected header retain the validated complete version.
- Banner must pass the historical byte length, LF, six row widths, fixed
  glyph alphabet and row checks. Validate the entire asset before rendering.
  Missing/invalid asset falls back to compact; no partial banner. Resource
  resolution and safe bounded descriptor I/O are implemented in M5-E.
- Render names from lossless OS bytes; never use the rendered label to recover
  a path. Escape control, invalid UTF-8, format/invisible characters, backslash
  and ambiguous edge spaces. Printable names remain readable. ASCII-interactive
  mode represents non-ASCII explicitly; redirected names use safe UTF-8.
  Exact unsafe-name quoting need not match Bash printf %q: deterministic
  unambiguous escaping and no injected terminal action take precedence.
- No raw mode, alternate screen or cursor manipulation in this line menu.
  On resize keep the snapshot/choice mapping; header width is sampled once.

## Input and integration

- One LF-terminated input line per attempt. Exact ASCII zero exits; positive
  decimal without leading zero selects 1..N. Empty, whitespace, CR, NUL,
  signs, non-ASCII digits, overflow and out-of-range values are invalid.
- Drain invalid lines with constant parser memory; do not evaluate input.
  EOF (including an unterminated final line) exits without selecting.
- Interactive and pipe input use the same rules. Flush the prompt before
  waiting. Report invalid input on stderr, retry the same snapshot.
- During M5 an explicit test integration may observe the selected record.
  Until M6 the production selection path must fail clearly without launching.
- SIGINT uses an async-signal-safe immediate exit with status 130; EOF/0
  exit 0. Unlike the shell trap, no interrupt newline is written because
  output could be blocked. No terminal modes are changed; a blocked or
  externally masked signal is outside the tested contract.
- Fixed initial discovery budget: 10,000 enumerated entries per root,
  including rejected/filtered entries. This is a conservative implementation
  decision, not a public performance requirement or calibrated profile.
- VERSION and the banner use the same development executable layout, bounded
  regular-file reading through pinned components, and reject filesystem
  symlinks. No arbitrary cwd/ancestor search or runtime palette-file read.
  This relies on trusted Linux /proc; in-place writes may still change bytes.
- Output errors fail with status 1; valid redirected help and version remain
  unchanged. A valid project selection fails clearly with status 1 while the
  editor adapter is disabled in M5. No real editor process is started.

## Evidence

M5-A–D provide pure name encoding, bounded selection, snapshot menu and
V001 rendering. M5-E adds native no-argument integration; M5-F supplies
bounded isolated executable and PTY tests. A successful local test run is
required before transferring the changes. Editor integration, historical
Bash differential regression and publication remain later milestones.


## M6 reference extension

The earlier M5-only launch restrictions above describe the historical
increment. The current nonzero selection calls the controlled Zed reference
adapter (see EDITOR-VALIDATION.md). The menu and snapshot remain unchanged.
A missing eligible editor returns 127, successful launcher exit returns 0,
and validation or launch failure returns 1. Real Zed compatibility and the
full Bash differential regression are separate acceptance steps.
