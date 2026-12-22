//! Historical V001 rendering rules, independent of OS terminal discovery.

use std::io::{self, Write};

const DESCRIPTION: &str = "Development Workspace Manager";
const SLOGAN: &str = "Navigate your development workspace.";

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum ColorMode {
    Plain,
    Rgb,
    Indexed,
    Basic,
}

#[derive(Debug, Clone, Copy)]
pub struct TerminalProfile {
    tty: bool,
    width: usize,
    unicode: bool,
    mode: ColorMode,
}

impl TerminalProfile {
    /// Inputs are already captured from the output terminal and environment.
    /// No environment string is ever copied to terminal output.
    pub fn new(
        tty: bool,
        term: &str,
        colorterm: &str,
        no_color: bool,
        locale: &str,
        width: Option<usize>,
    ) -> Self {
        let dumb = term.is_empty() || term == "dumb";
        let mode = if !tty || dumb || no_color {
            ColorMode::Plain
        } else if matches!(colorterm, "truecolor" | "24bit") || term.ends_with("-direct") {
            ColorMode::Rgb
        } else if term.ends_with("-256color") {
            ColorMode::Indexed
        } else if matches!(
            term,
            "xterm" | "screen" | "tmux" | "linux" | "ansi" | "rxvt"
        ) {
            ColorMode::Basic
        } else {
            ColorMode::Plain
        };
        let locale = locale.to_ascii_lowercase();
        let unicode = locale.ends_with(".utf8")
            || locale.ends_with(".utf-8")
            || locale.contains(".utf8@")
            || locale.contains(".utf-8@");
        Self {
            tty,
            width: if tty && !dumb {
                width.filter(|w| (1..=99_999).contains(w)).unwrap_or(0)
            } else {
                0
            },
            unicode,
            mode,
        }
    }

    pub fn color_mode(self) -> ColorMode {
        self.mode
    }

    /// Only read the runtime banner when the chosen profile can display it.
    pub fn wants_banner(self) -> bool {
        self.tty && self.width >= 90 && self.unicode
    }

    pub(super) fn unicode_names(self) -> bool {
        !self.tty || self.unicode
    }

    pub(super) fn palette(self) -> Palette {
        self.mode.palette()
    }
}

#[derive(Clone, Copy)]
pub(super) struct Palette {
    pub brand: &'static str,
    pub heading: &'static str,
    pub number: &'static str,
    pub muted: &'static str,
    pub reset: &'static str,
}

impl ColorMode {
    fn palette(self) -> Palette {
        let (brand, heading, number, muted, reset) = match self {
            Self::Plain => ("", "", "", "", ""),
            Self::Rgb => (
                "\x1b[38;2;0;157;255m",
                "\x1b[38;2;0;217;245m",
                "\x1b[38;2;0;201;196m",
                "\x1b[38;2;169;175;188m",
                "\x1b[0m",
            ),
            Self::Indexed => (
                "\x1b[38;5;39m",
                "\x1b[38;5;45m",
                "\x1b[38;5;44m",
                "\x1b[38;5;145m",
                "\x1b[0m",
            ),
            Self::Basic => ("\x1b[34m", "\x1b[36m", "\x1b[36m", "", "\x1b[0m"),
        };
        Palette {
            brand,
            heading,
            number,
            muted,
            reset,
        }
    }
}

/// Fully validated V001 asset. No row may render before validation succeeds.
#[derive(Debug)]
pub struct Banner<'a> {
    rows: [&'a str; 6],
}

impl<'a> Banner<'a> {
    pub fn validate(bytes: &'a [u8]) -> Option<Self> {
        const WIDTHS: [usize; 6] = [78, 79, 79, 79, 79, 79];
        const CHECKS: [u64; 6] = [
            233814092, 759466452, 465993946, 1234823384, 303020812, 890166500,
        ];
        if bytes.len() != 1211 {
            return None;
        }
        let text = std::str::from_utf8(bytes).ok()?.strip_suffix('\n')?;
        let rows: [&str; 6] = text.split('\n').collect::<Vec<_>>().try_into().ok()?;
        for (i, row) in rows.iter().enumerate() {
            let mut checksum = 0;
            let mut width = 0;
            for c in row.chars() {
                if !matches!(c, ' ' | '█' | '║' | '═' | '╝' | '╗' | '╔' | '╚') {
                    return None;
                }
                checksum = (31 * checksum + u64::from(u32::from(c))) % 2147483647;
                width += 1;
            }
            if width != WIDTHS[i] || checksum != CHECKS[i] {
                return None;
            }
        }
        Some(Self { rows })
    }

    fn render(&self, out: &mut impl Write, mode: ColorMode) -> io::Result<()> {
        const INDICES: [u8; 9] = [99, 63, 69, 33, 39, 38, 44, 44, 44];
        for row in self.rows {
            if mode == ColorMode::Plain {
                writeln!(out, "  {row}")?;
                continue;
            }
            write!(out, "  ")?;
            let last = row.chars().count() - 1;
            for (x, c) in row.chars().enumerate() {
                match mode {
                    ColorMode::Rgb => {
                        let (r, g, b) = if x <= 39 {
                            (121 - 121 * x / 39, 40 + 117 * x / 39, 255)
                        } else {
                            let offset = x - 39;
                            (
                                0,
                                157 + 44 * offset / (last - 39),
                                255 - 59 * offset / (last - 39),
                            )
                        };
                        write!(out, "\x1b[38;2;{r};{g};{b}m")?;
                    }
                    ColorMode::Indexed => {
                        write!(out, "\x1b[38;5;{}m", INDICES[x * 9 / (last + 1)])?
                    }
                    ColorMode::Basic => {
                        let code = [35, 34, 36][x * 3 / (last + 1)];
                        write!(out, "\x1b[{code}m")?;
                    }
                    ColorMode::Plain => {}
                }
                write!(out, "{c}")?;
            }
            writeln!(out, "\x1b[0m")?;
        }
        Ok(())
    }
}

/// Header input comes from the existing VERSION validator. Defensively
/// omit unexpected characters instead of emitting caller-controlled escapes.
pub fn render_header(
    out: &mut impl Write,
    version: &str,
    profile: TerminalProfile,
    banner: Option<&Banner<'_>>,
) -> io::Result<()> {
    let safe_version = !version.is_empty()
        && version
            .bytes()
            .all(|b| b.is_ascii_alphanumeric() || matches!(b, b'.' | b'-' | b'+'));
    let release = if safe_version {
        format!("   v{version}")
    } else {
        String::new()
    };
    let p = profile.palette();
    writeln!(out)?;
    if !profile.tty {
        return writeln!(out, "  Projivator{release}\n");
    }
    if profile.width < 45 {
        return writeln!(out, "{}Projivator{}\n", p.brand, p.reset);
    }
    if let Some(full) = banner.filter(|_| profile.width >= 90 && profile.unicode) {
        full.render(out, profile.mode)?;
        let release = if 2 + DESCRIPTION.len() + release.len() <= profile.width {
            release.as_str()
        } else {
            ""
        };
        let description_color = if profile.mode == ColorMode::Rgb {
            "\x1b[38;2;245;247;250m"
        } else {
            ""
        };
        writeln!(
            out,
            "  {description_color}{DESCRIPTION}{}{}{release}{}",
            p.reset, p.muted, p.reset
        )?;
    } else {
        let release = if 2 + "Projivator".len() + release.len() <= profile.width {
            release.as_str()
        } else {
            ""
        };
        writeln!(
            out,
            "  {}Projivator{}{}{release}{}\n  {DESCRIPTION}",
            p.brand, p.reset, p.muted, p.reset
        )?;
    }
    writeln!(out, "  {}{SLOGAN}{}\n", p.muted, p.reset)
}
