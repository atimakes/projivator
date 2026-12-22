//! Linux x86_64 terminal boundary. This line menu never changes terminal
//! modes, foreground control, or descriptor flags.

use projivator::presentation::TerminalProfile;
use std::env;
use std::ffi::{c_int, c_ulong};
use std::io::{self, IsTerminal};

const TIOCGWINSZ: c_ulong = 0x5413;
const SIGINT: c_int = 2;

#[repr(C)]
#[derive(Default)]
struct WinSize {
    rows: u16,
    columns: u16,
    x_pixels: u16,
    y_pixels: u16,
}

const _: () = assert!(std::mem::size_of::<WinSize>() == 8);

unsafe extern "C" {
    fn ioctl(fd: c_int, request: c_ulong, ...) -> c_int;
    // On the checked Linux x86_64 ABI, a signal handler pointer and usize
    // use the same return register. Use an integer for SIG_ERR, not an
    // invalid Rust function pointer.
    fn signal(sig: c_int, handler: extern "C" fn(c_int)) -> usize;
    fn _exit(status: c_int) -> !;
}

extern "C" fn interrupted(_: c_int) {
    // SAFETY: _exit is async-signal-safe. No allocation, locks, I/O or
    // destructor runs; the menu has not changed terminal modes.
    // Avoid even a newline write, which could block on a stopped terminal.
    unsafe { _exit(130) }
}

pub fn install_interrupt_handler() -> io::Result<()> {
    // SAFETY: The signal number and ABI are checked against local headers;
    // the handler has static lifetime and performs only _exit.
    if unsafe { signal(SIGINT, interrupted) } == usize::MAX {
        Err(io::Error::last_os_error())
    } else {
        Ok(())
    }
}

fn parse_columns(value: &str) -> Option<usize> {
    if value.is_empty()
        || value.len() > 5
        || value.starts_with('0')
        || !value.bytes().all(|b| b.is_ascii_digit())
    {
        return None;
    }
    value.parse().ok()
}

fn width() -> Option<usize> {
    let mut size = WinSize::default();
    // SAFETY: fd 1 is stdout. The local C probe verifies ioctl and winsize;
    // size is writable for exactly the duration of this synchronous call.
    if unsafe { ioctl(1, TIOCGWINSZ, &mut size as *mut WinSize) } == 0 && size.columns > 0 {
        return Some(usize::from(size.columns));
    }
    parse_columns(&env::var("COLUMNS").ok()?)
}

pub fn profile() -> TerminalProfile {
    let tty = io::stdout().is_terminal();
    let term = env::var("TERM").unwrap_or_default();
    let colorterm = env::var("COLORTERM").unwrap_or_default();
    let no_color = env::var_os("NO_COLOR").is_some_and(|s| !s.is_empty());
    let locale = ["LC_ALL", "LC_CTYPE", "LANG"]
        .into_iter()
        .filter_map(env::var_os)
        .find(|s| !s.is_empty())
        .and_then(|s| s.into_string().ok())
        .unwrap_or_default();
    let columns = if tty && !term.is_empty() && term != "dumb" {
        width()
    } else {
        None
    };
    TerminalProfile::new(tty, &term, &colorterm, no_color, &locale, columns)
}

#[cfg(test)]
mod tests {
    use super::parse_columns;

    #[test]
    fn columns_are_strictly_bounded_ascii() {
        for (text, width) in [("1", 1), ("44", 44), ("90", 90), ("99999", 99999)] {
            assert_eq!(parse_columns(text), Some(width));
        }
        for text in [
            "", "0", "01", " 80", "80 ", "-1", "999999", "2+80", "９０", "90\n",
        ] {
            assert_eq!(parse_columns(text), None);
        }
    }
}
