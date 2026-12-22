mod terminal;

use projivator::discovery::{DiscoveryLimits, DiscoverySession};
use projivator::presentation::{Banner, Choice, ColorMode, Menu, TerminalProfile};
use std::io::{self, IsTerminal, Write};
use std::path::PathBuf;
use std::{env, process::ExitCode};

const USAGE: &str = "Usage: projivator [--help | --version]";
const HELP: &str = "Projivator
Development Workspace Manager

Navigate your development workspace.

Usage: projivator [--help | --version]

Select a project to open in a new Zed window.
Enter 0 to exit. Set NO_COLOR=1 to disable colors.
  --help     Show this help
  --version  Print the application version";

// Initial internal safety limit, not a configurable or calibrated resource
// profile. M4 counts every entry, including rejected and filtered entries.
const ENTRY_LIMIT: usize = 10_000;

fn diagnostic(profile: Option<TerminalProfile>, text: &str) -> io::Result<()> {
    let stderr = io::stderr();
    let styled =
        stderr.is_terminal() && profile.is_some_and(|p| p.color_mode() != ColorMode::Plain);
    let mut out = stderr.lock();
    if styled {
        writeln!(out, "\x1b[1m{text}\x1b[0m")
    } else {
        writeln!(out, "{text}")
    }
}

fn run_menu() -> io::Result<ExitCode> {
    terminal::install_interrupt_handler()?;
    let Some(version) = projivator::version() else {
        diagnostic(None, "Missing or invalid VERSION file.")?;
        return Ok(ExitCode::FAILURE);
    };
    let Some(home) = env::var_os("HOME")
        .map(PathBuf::from)
        .filter(|p| p.is_absolute())
    else {
        diagnostic(None, "HOME must be an absolute path.")?;
        return Ok(ExitCode::FAILURE);
    };
    let p = terminal::profile();
    let mut session = DiscoverySession::new(u64::from(std::process::id()))
        .ok_or_else(|| io::Error::other("Invalid local session namespace"))?;
    let limits = DiscoveryLimits::new(ENTRY_LIMIT)
        .ok_or_else(|| io::Error::other("Invalid discovery limit"))?;
    let snapshot = match session.discover(&home, limits) {
        Ok(snapshot) => snapshot,
        Err(_) => {
            diagnostic(
                Some(p),
                "Unable to resolve HOME safely for project discovery.",
            )?;
            return Ok(ExitCode::FAILURE);
        }
    };

    let banner_bytes = if p.wants_banner() {
        projivator::banner_bytes()
    } else {
        None
    };
    let banner = banner_bytes.as_deref().and_then(Banner::validate);
    let menu = Menu::new(&snapshot);
    let mut output = io::stdout().lock();
    let mut input = io::stdin().lock();
    menu.render(&mut output, &version, p, banner.as_ref())?;
    loop {
        menu.prompt(&mut output, p)?;
        match menu.read_choice(&mut input)? {
            Choice::Eof => {
                writeln!(output)?;
                output.flush()?;
                return Ok(ExitCode::SUCCESS);
            }
            Choice::Exit => return Ok(ExitCode::SUCCESS),
            Choice::Invalid => {
                diagnostic(
                    Some(p),
                    &format!(
                        "Invalid selection. Enter a number between 0 and {}.",
                        menu.project_count()
                    ),
                )?;
            }
            Choice::Project(selected) => {
                let path = env::var_os("PATH").unwrap_or_default();
                return match projivator::editor::launch_zed(&home, selected, &path) {
                    Ok(()) => Ok(ExitCode::SUCCESS),
                    Err(error) => {
                        diagnostic(Some(p), error.message())?;
                        Ok(ExitCode::from(error.exit_code()))
                    }
                };
            }
        }
    }
}

fn run() -> io::Result<ExitCode> {
    let mut args = env::args_os().skip(1);
    match (args.next(), args.next()) {
        (None, None) => return run_menu(),
        (Some(arg), None) if arg == "--help" => {
            let mut out = io::stdout().lock();
            writeln!(out, "{HELP}")?;
            out.flush()?;
        }
        (Some(arg), None) if arg == "--version" => match projivator::version() {
            Some(version) => {
                let mut out = io::stdout().lock();
                writeln!(out, "{version}")?;
                out.flush()?;
            }
            None => {
                diagnostic(None, "Missing or invalid VERSION file.")?;
                return Ok(ExitCode::FAILURE);
            }
        },
        _ => {
            diagnostic(None, USAGE)?;
            return Ok(ExitCode::from(2));
        }
    }
    Ok(ExitCode::SUCCESS)
}

fn main() -> ExitCode {
    match run() {
        Ok(status) => status,
        Err(_) => {
            // Do not panic on a closed pipe or print potentially private OS paths.
            let _ = diagnostic(None, "Input/output error.");
            ExitCode::FAILURE
        }
    }
}
