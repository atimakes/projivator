![Projivator](assets/branding/github-banner.png)

# Projivator

**Development Workspace Manager**

Navigate your development workspace.

## About

Projivator is an open-source project in early development.

The Bash launcher lists immediate, non-hidden project directories under
`~/DevStudio/Projects/OpenSource`, `~/DevStudio/Projects/Private` and
`~/DevStudio/Playground`. It skips symbolic links in these paths below
the home directory.

## Usage

Run these commands from the repository root on Linux.

```bash
./bin/projivator
./bin/projivator --help
./bin/projivator --version
```

Enter a project number to open the directory in a new Zed window.
The launcher looks for `zed` on your `PATH`. Enter `0` to exit.
No alias or system command is installed.

Run the isolated tests with `bash tests/test-projivator.sh`. They use
a temporary workspace and a mock editor.

For [public verification](docs/VERIFICATION.md), run `bash tests/verify.sh`.
Use `--full` for additional compatibility checks or `--benchmark` for
explicit performance measurements. All three profiles require Bubblewrap.

## Terminal display

| Output | Header |
|---|---|
| At least 90 columns with UTF-8 and a valid V001 asset | Full Unicode banner, description and slogan |
| 45–89 columns, or full banner unavailable on a wide terminal | Compact ASCII name, description and slogan |
| Below 45 columns, unknown width, missing or dumb terminal type | Application name only |
| Redirected output | Plain application name and full version |

Projivator checks the output terminal size with `stty size` when available,
then tries a positive `COLUMNS` value of up to five digits. The interactive
header omits the version when it would overflow. The menu and project
names can still wrap on narrow terminals.

True Color terminals display a horizontal Vibrant Violet → Electric Blue →
Turquoise gradient. The compact name uses Electric Blue. Projivator uses
indexed or basic ANSI approximations on recognized lower-color terminals
and leaves the terminal background unchanged. Set `NO_COLOR=1` to disable
colors. Any non-empty value works. A dumb terminal or redirected output
also disables styling.

The launcher resolves the banner relative to the real script path. It
checks the asset path, file type, byte limit, characters and layout before
printing the banner. The V001 colors are embedded and tested against the
approved palette. Keep the installation in a trusted directory. Bash
checks paths and opens files in separate steps, so concurrent replacements
can race these checks. The same limitation applies to project validation
before starting Zed.

## Planned Features

- Configurable workspace directories
- Independent CLI, TUI and GUI interfaces
- Editor and IDE auto-detection
- Multiple editor selection
- Further Zed integration targeted for v0.2.0
- A native Zed extension, subject to API feasibility
- Project search
- Git integration
- Customizable appearance

## Versioning

Projivator uses [Semantic Versioning 2.0.0](https://semver.org/spec/v2.0.0.html).
Store the project version in `VERSION` on a single line ending with LF.
Run `./bin/projivator --version` to print the complete version without a leading `v`.

The launcher accepts releases, prerelease identifiers and optional build
metadata. Examples include `0.1.0`, `0.1.0-dev`, `1.0.0-rc.1`,
`1.0.0+build.42` and `1.0.0-beta.2+build.42`.

## Platform

Linux is the initial target platform.

## Development Status

Pre-alpha. Not yet ready for public use.

## Author, Developer & Maintainer

Atilla Uygur-Bicil (Atillium)

[GitHub](https://github.com/Atillium)

## Human-led, AI-assisted development

Projivator is an independent open-source project created and maintained
by Atilla Uygur-Bicil (Atillium).

The maintainer works iteratively with AI tools, including ChatGPT and
Codex. Human ideas, requirements and architectural decisions guide
implementation, practical experimentation, testing and continuous review.
AI tools assist with software development, architectural analysis,
problem-solving, documentation and quality assurance.

The maintainer directs the project, evaluates technical proposals,
participates in development and retains responsibility for project
decisions, acceptance criteria and publication approval. AI-assisted
contributions remain subject to review for correctness, security and
applicable third-party rights.

## Software license

The [MIT License](LICENSE) covers eligible Projivator materials in this
repository, including earlier eligible Git revisions. These include Rust
and Bash source code, automated tests and fixtures, public documentation,
examples, project configuration and manifests, and operational resources
such as the color palette and terminal banner.

This grant applies to eligible launcher material incorporated into
Projivator. It does not change the licensing of the separate original
Atillium Dev Launcher repository. Independent third-party rights remain
in effect.

## Graphical branding

The seven logo, banner, social preview and icon files listed in
[BRANDING.md](BRANDING.md) have separate permissions. You may retain them
in ordinary forks and historical copies. See the policy for reference
uses, redistribution and the distinction between retaining artwork and
using it to identify a modified product. The [asset guide](assets/README.md)
also describes the typography and MIT-covered resources.
