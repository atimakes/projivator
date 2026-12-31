# Publication safety

This offline Linux gate helps catch accidental disclosure before transfer.
It cannot prove safety. Trust the local OS, Git, Python, environment, Git
configuration and independently reviewed gate files. Run only a trusted
copy. Never execute a proposed scanner or hook from an untrusted checkout.
For contributor review, invoke an absolute path to the reviewed scanner
from the repository being inspected. Use isolated Python and a clean
environment. Review any differences in the controls separately, including
deletions, executable bits and changes to these instructions.

## Commands

From the repository root with Git 2.55 (tested) and Python 3.9 or later, run

```sh
python3 -I tools/publication_gate.py --staged
python3 -I tools/publication_gate.py --current
python3 -I tools/publication_gate.py --history main
python3 -I tools/publication_gate.py --ci
python3 -I tests/publication_gate_test.py
```

- Staged reads all index entries (including unchanged paths) using NUL
  delimiters, a root pathspec even from subdirectories and Git's debug
  flags. Git selects the index, including GIT_INDEX_FILE. The gate checks
  the regular file's bytes, device, inode, size and timestamps before and
  after inspection. The same snapshot must have a complete DIRC header
  (version 2, 3 or 4) declaring exactly as many entries as parsed, even
  when Git exits successfully. This cannot authenticate a compromised
  Git executable fabricating an equal-length listing. Split indexes and sparse directory entries fail. It requires an existing normal index,
  stage zero and zero flags. Conflicts, intent-to-add, assume-unchanged,
  skip-worktree and unfamiliar debug formats stop verification.
  This mode does not know the eventual commit identity or message.
- Current reads HEAD metadata and its complete tree.
- History accepts HEAD, a local branch (short or refs/heads/ form) or a
  full lowercase commit object ID. CI checks complete HEAD history in
  a full clone. Hosted CI sees data already transferred and cannot
  replace local inspection. No workflow is installed.
- `python3 -I tools/publication_gate.py --pre-push [REMOTE URL]` reads
  Git's four space-separated fields per LF-terminated update on stdin.
  Optional hook arguments are ignored. Empty input fails closed.
  Both refs must be branches and the new ID must match the local source.
  Deletions, tags, raw revision sources, repeated destinations and malformed
  records fail. A destination ID can be zero or absent locally. No baseline
  is trusted because local object presence cannot prove previous clearance.
  Every push scans the union of complete outgoing ancestries, including
  all merge parents and force updates. No remote lookup occurs.

Git batch reads supply raw objects. The gate checks type, size and object
hash, parses commit headers and binary trees directly, and visits each
tree for every commit. Blob results are cached by ID
(and by path for paths with synthetic decisions) and combined
with path checks on every visit. Counts reflect reads and visits, so
unchanged findings can recur. Replacements and lazy fetches are disabled
and transport protocols denied. Raw parents bypass revision simplification
and grafts. History modes reject shallow repositories. No checkout,
content filters, archive extraction, image rendering or inspected code
execution is required.

## Rules and boundaries

| Rule | Level | Detection |
| --- | --- | --- |
| PSG-01 | BLOCK | PEM private key markers, GitHub, sk-, Slack and AWS-style prefixes with length and alphabet checks |
| PSG-02 | BLOCK | Password, passwd, pwd, secret, token, API or access key suffix assignments with colon or equals, and scheme URLs with userinfo |
| PSG-03 | BLOCK | ASCII dotted-domain email except current noreply addresses and exact historical spans, Unix home, Users and root paths and Windows drive Users paths |
| PSG-04 | REVIEW | RFC1918-like dotted strings, lan, local and internal host suffixes, hostname or machine ID assignments |
| PSG-05 | BLOCK | Path patterns PRIVATE and ARCHIVE in the scanner cover local configuration, key files, internal and private names, backups, AI exports and archives |
| PSG-06 | BLOCK | Invalid UTF-8, selected control bytes, ZIP, gzip, RAR, 7z and tar signatures or listed archive suffixes |
| PSG-07 | REVIEW | Blob size strictly above 1,048,576 bytes within the processing limit |
| PSG-08 | BLOCK | Either raw identity fails the exact current or commit-specific historical check |
| PSG-09 | BLOCK | Nonprintable or undecodable names, backslashes, dot, dot-dot or Git components, symlinks, gitlinks and modes outside regular files and trees |
| PSG-10 | REVIEW | Base64-like runs of 40+ bytes, sampled in consecutive chunks up to 64 bytes with at least 40 bytes, 29 symbols and 4.7 bits per byte of Shannon entropy |
| PSG-11 | BLOCK | Invocation, integrity, object, policy, index, history or processing failure |
| PSG-12 | BLOCK | Unsupported or unverifiable push records |
| PSG-13 | BLOCK | PNG signature, SVG opening tag or either suffix without an exact reviewed path and SHA-256 match |
| PSG-14 | WARN | Opening or closing conflict markers or four consecutive Cyrillic or CJK characters in Markdown or txt files |

The seven graphics are pinned byte for byte, including PNG software
metadata. Any change including metadata, links or active content requires
review. Inspect chunks, text, provenance, SVG scripts, event handlers,
entities, CSS and external resources offline before changing a pin.
Branding permissions remain separate. The terminal banner and palette
receive ordinary text checks.

Patterns run on text blobs, paths, destination refs and UTF-8 commit
headers and messages. Each detector works on the whole bounded input.
Only an exact approved address at an email boundary skips that email
match. All detectors see original bytes. ASCII matching ignores case
except for approval comparisons and entropy alphabet handling.

- Assignments include shell exports and quoted keys ending in the listed
  names, with optional hyphen or underscore in API and access key names.
  Whitespace may surround the separator. Double equals is excluded.
  Values start with a nonempty unquoted token or single or double quoted
  text, including spaces, up to the matching quote or line end. No escape
  decoding or shell parsing occurs. URL schemes begin at a word boundary
  with a letter and use up to 128 ASCII word, plus, dot or hyphen bytes
  total. A colon and two slashes precede nonempty userinfo ending at
  the first at-sign with no slash or whitespace inside.
- Unix home and Users directories require an account component. The
  root account directory requires a trailing slash. A preceding word
  byte, dot, slash or hyphen excludes relative substrings. Standard
  file URIs with empty or simple host authorities are supported. Drive
  letters followed by a colon, Users and an account with slash or
  backslash separators are detected anywhere, including in file URIs.
  Percent encoding and UNC shares are outside this check.

Examples, signatures, generated data, version numbers and
multilingual prose can trigger findings. Split or encoded secrets,
unrecognized formats, nonstandard paths, Unicode disguises, embedded
payloads, hidden image data and short tokens can escape detection.
Binary rejection is heuristic. Language checks cannot verify English.
This is not a full Git fsck, identity authentication or a scan of unrelated
refs, reflogs, untracked data, external storage or server state.

## Limits and integrity

The scanner permits 16 MiB per object, 512 MiB combined object reads
and visited path bytes, 64 MiB each for index bytes and listing, 256 KiB
per local control, 64 KiB per other short Git response and 1 MiB or
1024 records per push. Limits include 4096 path bytes, depth 128,
200000 object reads, 200000 pending commits, 200000 LF bytes per commit,
500000 path visits, 128 current identities, 128 historical identity records
and 4096 historical identity associations. A Linux address-space ceiling of
768 MiB per process (or a lower inherited soft limit) and a 300-second
whole-scan alarm apply. Pipe reads share that deadline. Git exit waits
use ten seconds. Cleanup kills and reaps outstanding direct Git children.
No guarantee covers uninterruptible OS waits, forced kills or descendants
of compromised tools. Treat interruption, truncation without a summary,
missing verdict or any abnormal exit as incomplete.

The trusted distribution includes tools/publication_gate.py and
tools/publication_policy.json as regular 100644 blobs and both
.githooks/pre-commit and .githooks/pre-push as regular 100755 blobs.
Local copies must have matching executability and remain stable across
the scan. The index, current snapshot and all outgoing or requested tips
must match the current distribution. Ancestors default to that same
requirement. Only the nine immutable pre-introduction IDs in LEGACY may
lack controls as non-tip ancestors. Never extend LEGACY.

For a control upgrade, authenticate all four previously accepted files
against independently retained evidence. Establish every exact historical
commit association by reviewing the complete graph, including merges.
Prepare the new scanner and policy. The
`historical_controls` array takes one record per older distribution with
a unique `id`, a nonempty `commits` list of unique full lowercase commit
IDs, a substantive printable `justification`, an independent `review`
reference and a `controls` map keyed by the four exact paths above.
Each value contains the required string `mode` and full lowercase
`sha256`. Preserve reviewed older associations. Never pin the new
distribution inside itself. Historical bytes are inspected as data only.
All identity and content checks still apply.

Pin the completed policy in the new scanner. Independently review and
authenticate the entire new distribution, validate the prospective index
and complete introduction or upgrade history in isolation, then obtain
separate maintainer authorization before adoption.

Compare all four files with independently authenticated copies before
execution, including the scanner itself. In-process comparisons cannot
authenticate running code or protect against an attacker controlling
the execution environment. Freeze writers throughout review and transfer.
Endpoint comparisons cannot exclude all transient substitutions or
changes after inspection and before Git commits or sends data.

## Decisions and recovery

Exit 0 means PASS including warnings or approved reviews. Exit 1 means
BLOCK including outstanding mandatory reviews. Exit 2 means INCOMPLETE,
including invalid input. Only exit 0 permits proceeding to manual review.
Routine output includes
scope, fixed guidance, rule, severity and totals. After 500 detail lines
only the omission notice, fatal diagnostic if any and totals follow.
Investigate privately with reviewed local tooling against the same
snapshot. Keep evidence outside Git. Deterministic hashes permit guessing
and correlation and offer no confidentiality. Never publish private
investigative data or fingerprints of suspected secrets.

1. Stop transfer. Inspect the matching object privately in a safe viewer.
   Rotate exposed credentials. Fix the source and index. Removal in a later
   commit leaves history exposed. Obtain separate authorization for any
   history repair. For incomplete scans restore complete trusted local
   objects, verify tool versions and policy integrity, then retry.
2. Only PSG-04, PSG-07 and PSG-10 support REVIEW exceptions. After independent
   inspection add one object to the policy exceptions array with string
   fields `rule`, `location`, `fingerprint` computed privately
   and a substantive public-safe `justification`. One decision covers that
   rule on that exact path and content. Fingerprints hash rule, location
   and content digest separated by colons using lowercase SHA-256 hex.
   Location hashes raw path bytes, or ASCII `commit:` plus ID or `ref:`
   plus destination bytes. Content uses the complete blob or commit SHA-256,
   tree ID or new ref target ID.
   Changed bytes or paths require fresh review. Never exempt whole fixtures.
3. Independently review policy edits and update POLICY_HASH in the scanner
   using `sha256sum tools/publication_policy.json`. Missing or changed policy
   bytes fail. Follow the full inventory checks above. A party able to
   replace trusted code and pins can defeat these checks. Keep private
   evidence and maintainer settings outside the checkout. Ignored local
   files provide no overrides and ignore rules never clear tracked history.
4. Contributors should verify both identities before committing. Obtain
   consent and independently verify account ownership before adding a
   public display name and numeric GitHub noreply pair through policy review.
   Before committing, check both effective Git identities. After an
   upgrade validate a prospective commit in isolation with the new controls.
   The prior HEAD cannot serve as a current tip under the new distribution.

### Retired identities

Policy version 2 separates current pairs in `identities` from
`historical_identities`. Each retired record has a unique `id`, a
`review` reference, a substantive `justification`, exact full lowercase
`commits`, a zero-based `policy_email_offset` in bytes and a unique
`identity_sha256`. Hash the raw UTF-8 bytes of `Name <email>` without
field prefix, date, time zone or newline. Require that digest for both
author and committer of each listed object. Every other commit requires
current pairs. Dates, branch names and ancestry confer no identity rights.

PUB-05.3.5.1 covers the former pair on 12 existing commits. Independently,
the last three retain the original four PUB-01 controls as ancestors.
The nine earlier commits remain in LEGACY. Never extend either inventory
automatically. Review any change against separately retained evidence.

Only matching header email spans are exempt from the email detector.
The old policy email at byte 61 also requires both validated headers,
an approved non-tip control association and the exact policy path, mode,
digest and email bytes. Cached blob detections are filtered anew on each
visit. Messages, copies, paths and ref names receive no retired-address
exemption. All other detectors still apply.

At introduction the credential detector flags a synthetic environment
assignment in tests/editor_launch.py. The path detector flags sandbox
home literals in tests/m7_campaign.py and tests/run_m7_verification.sh.
The `synthetic` array contains seven authorized occurrences across four
blob versions, including the earlier environment fixture. Only independently verified,
public-safe PSG-02 or PSG-03 test fixtures can be proposed. Require
maintainer authorization and independent inspection of the entire blob,
including the exact span consumed by each non-overlapping detector match.
Include every consumed punctuation byte and delimiter. Reject ambiguous
compound spans, including joined unquoted assignments. Independent
detectors can overlap and each match requires separate scrutiny.
Each record has string fields `rule`, canonical ASCII `path` under tests/,
`blob` (complete SHA-256), `fingerprint`, specific `justification` (at
least 12 printable characters), `review` (independent reference) and a
zero-based integer byte `offset`. Compute the fingerprint with the
scanner's literal function, SHA-256 of the UTF-8 header
`PSG-literal-v1:{rule}:{path}:{blob}:{offset}:` followed by the exact
matched bytes. Only one decision per path, blob and offset is allowed.
No match on paths, refs or metadata can use this mechanism. Other
matches and all integrity checks remain in force. Recheck changed bytes
and moved files independently. Never insert sensitive examples in policy.

## Controlled hook installation and final check

Hooks are local, bypassable and not activated by cloning. Only after
independent review and separate activation approval, record the previous
local setting and inspect effective settings and existing hooks. Resolve
conflicts before proceeding. The following commands are for that later step.

```sh
test -x .githooks/pre-commit &&
test -x .githooks/pre-push &&
python3 -I tests/publication_gate_test.py &&
python3 -I tools/publication_gate.py --staged &&
python3 -I tools/publication_gate.py --current &&
python3 -I tools/publication_gate.py --history main &&
git config --local core.hooksPath .githooks &&
test "$(git config --get core.hooksPath)" = .githooks &&
git hook run pre-commit
```

Git may skip missing or non-executable hooks. Check effective settings
with `git config --show-origin --get-all core.hooksPath` before and after.
Exercise failing synthetic updates in isolation using Git hook discovery.
The wrappers resolve the root and propagate gate status. Pre-push passes
arguments and stdin unchanged. Stop on any failure, including post-install
checks. With approval restore the recorded local value or use
`git config --local --unset core.hooksPath` if previously absent.
Verify effective settings and discovery again.
Do not use bypass as clearance.

Immediately before any authorized transfer freeze the reviewed refs,
run staged and current checks, then explicitly run history for every
outgoing branch and verify each tip ID and destination against the intended
updates. Replay the exact update records through pre-push locally. Require
complete passing results and independent clearance. Repeat after any
change. A real push hook runs after initial remote contact.
