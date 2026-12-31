# Native Zed validation and launch

The native menu can launch Zed under the restricted installation policy
below. The initial validation phase (M6-A–C) documents how candidates
are checked. The [launch extension](#m6-de-reference-launch-extension)
adds dispatch and the later M7 section records descriptor checks.
The [Bash launcher](../bin/projivator) uses a separate PATH lookup.

## Initial Zed validation contract (M6-A–C)

This internal reference increment adds passive validation only. The M5
terminal selection behaviour remains unchanged. No editor or mock
editor is launched.

## Installation discovery

The reference policy inherits the M4 Linux x86_64, ext4-root, no-mount-
transition and explicit HOME-anchor constraints. Only these exact
absolute PATH directories are supported:

- `$HOME/.local/bin`: a user-owned symbolic link named `zed` whose
  original link contents equal the absolute target below.
- `$HOME/.local/zed.app/bin`: the native target named `zed`.

The target is `$HOME/.local/zed.app/bin/zed` in both cases. Unknown
PATH locations are not inspected, including project directories,
relative locations and empty entries. PATH is bounded at 16 KiB and
128 components. A missing eligible entry can be skipped. An invalid
eligible candidate, including a broken accepted alias, stops validation;
there is no silent fallback to another editor.

HOME must belong to the effective user and must not be group/world
writable. The `.local` ancestor must be private to that user (0700
permission bits). The alias directory can be group writable only
inside that private ancestor. World-write is rejected even there,
including on revalidation. This accommodates the verified 0775
reference layout without adopting a general writable-PATH policy.
Target directories must be user-owned and not group/world writable.
All descendant lookups use the existing descriptor-relative kernel
restrictions. The final alias is pinned without following it; its
contents are read through that descriptor, and only the fixed target
is resolved. The target must be a regular user-owned file, owner
readable and executable, with no group/world write or set-ID bits.
A bounded ELF64 little-endian x86_64 header check rejects scripts,
unsupported formats and special files. It does not authenticate Zed.

A validation result retains the target and optional alias descriptors
with device, inode, owner, mode, size and modification/change timestamps.
Revalidation compares the observed eligible source and metadata. A
legitimate update can be discovered on a subsequent operation, not
silently substituted within the current operation.

## Project validation

The selected record must belong to its original approved workspace
and have the exact expected absolute path and original name bytes.
Known unavailable or conflicting records are rejected. Reopening from
HOME uses M4 resolution, compares the recorded device/inode and checks
directory read and search access. No project files are executed or read.

## Limits and follow-up

- Native user-local reference layout only; system installers, wrappers,
  Flatpak, Snap, other editors and preference resolution are deferred.
- HOME and its ancestors are an explicit trusted starting boundary.
  The reference host's ancestor ownership and modes were inventoried;
  this is not a general-purpose safe search of untrusted HOME paths.
- Assumes a trusted mount namespace and kernel procfs, no adversarial
  same-UID/privileged process, and no previously delegated access to
  the private installation directory. Permissions and metadata checks
  are not cryptographic provenance, complete ACL inspection, or
  protection against in-place modifications by a trusted owner.
- Discovery's device/inode is an observation, not a persistent identity.
  Before revalidation an inode could be reused; after validation the
  path could change. A pinned directory is not a guarantee of how an
  external editor will later resolve the original path.
- ELF header shape is not proof of actual executability, noexec mount
  policy, architecture compatibility of dependencies, or application
  authenticity. Real execution has not been tested or authorized.
- M6-D/E must evaluate descriptor-bound execution, last-moment checks,
  controlled environment, argument construction, exit handling and
  mock launch tests before enabling the menu action. The real Zed smoke
  test remains separate and requires explicit authorization.

No new dependency, network access, persistent settings, or actual
editor invocation is introduced in M6-A–C.


## M6-D/E reference launch extension

The preceding M6-A–C text is retained as historical validation evidence.
The current native menu dispatches a selected snapshot record through the
same policy and fresh project/installation validation. The selected ELF
is held by its descriptor and executed using Linux execveat with
AT_EMPTY_PATH, with no shell or fallback. A failed launch is not retried.
The executable argument vector is exactly original absolute executable
path (argv[0]), --new, and one lossless absolute project path. The external
editor subsequently resolves this textual project path itself. An inode
may have been reused before validation; in-place writes by the same UID,
privileged mount changes and the remaining project-path race are outside
this protection. Descriptor execution is not authentication.

The child has cwd /, null standard streams, fixed PATH /usr/bin:/bin,
validated HOME, and a bounded allowlist of inherited local desktop and
locale variables. Custom XDG locations, agent credentials and arbitrary
parent environment variables are not passed. The trusted desktop-session
assumption remains; an allowlist is not a sandbox for the editor. These
initial choices require the separate real Zed compatibility check.
Internal descriptors use close-on-exec; arbitrary descriptors inherited by
Projivator from its parent are not a general isolation boundary.

Wait for the launcher result, not for confirmed GUI initialization.
Zero means the launcher returned success, not that a window or project
was confirmed. Missing eligible editor returns 127; invalid installation,
changed project, execution failure and nonzero/signal child status return 1.
No automatic restart or other editor fallback. M5 SIGINT still exits 130;
a process already dispatched is not forcibly terminated or retried.
The mock tests do not establish actual desktop/session compatibility.

## M7 descriptor and invocation evidence

The ELF fixture appends one byte per attempt before validating argv or
creating its exclusive result file. The test checks both records. It
enumerates the mock's descriptors through procfs before opening the
result, excluding the enumeration handle. The standard streams must
refer to the null device for native launches. A normal test closes
parent descriptors at spawn. A separate probe deliberately passes a
harmless descriptor numbered at least 300 and expects to observe it.
This distinguishes internal close-on-exec hygiene from parent-side
filtering. It does not impose a new rule on inherited descriptors.

The alias directory must be owned by the effective user. Modes 0755
and 0775 remain supported beneath private .local. The tests reject
0757 and 0777 on fresh lookup and on revalidation of a pinned candidate.
