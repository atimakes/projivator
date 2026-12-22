//! Safe, one-line labels derived from OS bytes, never used as paths.

use std::ffi::OsStr;
use std::fmt::Write as _;
use std::os::unix::ffi::OsStrExt;

fn invisible(c: char) -> bool {
    matches!(
        c,
        '\u{00ad}' | '\u{034f}' | '\u{061c}' | '\u{115f}'..='\u{1160}'
            | '\u{17b4}'..='\u{17b5}' | '\u{180b}'..='\u{180f}'
            | '\u{200b}'..='\u{200f}' | '\u{202a}'..='\u{202e}'
            | '\u{2060}'..='\u{206f}' | '\u{3164}' | '\u{fe00}'..='\u{fe0f}'
            | '\u{feff}' | '\u{ffa0}' | '\u{fff0}'..='\u{fff8}'
            | '\u{1bca0}'..='\u{1bca3}' | '\u{1d173}'..='\u{1d17a}'
            | '\u{e0000}'..='\u{e0fff}'
    )
}

fn append_valid(out: &mut String, text: &str, unicode: bool, escape_spaces: bool) {
    for c in text.chars() {
        match c {
            '\\' => out.push_str("\\\\"),
            '\n' => out.push_str("\\n"),
            '\r' => out.push_str("\\r"),
            '\t' => out.push_str("\\t"),
            ' ' if escape_spaces => out.push_str("\\x20"),
            ' ' | '\'' | '"' => out.push(c),
            _ if c.is_control()
                || c.is_whitespace()
                || invisible(c)
                || (!unicode && !c.is_ascii())
                || c.escape_debug().next() == Some('\\') =>
            {
                write!(out, "\\u{{{:x}}}", u32::from(c)).expect("String writes cannot fail");
            }
            _ => out.push(c),
        }
    }
}

/// Display bytes without lossy replacement or terminal control sequences.
/// Escape literal backslashes too, so a textual escape cannot impersonate
/// an actual nonprinting byte. Printable Unicode can still contain visual
/// lookalikes; the label is not an identity or an authorization.
pub fn display_name(name: &OsStr, unicode: bool) -> String {
    let mut remaining = name.as_bytes();
    let escape_spaces = remaining.first() == Some(&b' ') || remaining.last() == Some(&b' ');
    let mut out = String::new();
    loop {
        match std::str::from_utf8(remaining) {
            Ok(valid) => {
                append_valid(&mut out, valid, unicode, escape_spaces);
                return out;
            }
            Err(error) => {
                let (valid, invalid) = remaining.split_at(error.valid_up_to());
                append_valid(
                    &mut out,
                    std::str::from_utf8(valid).expect("validated UTF-8 prefix"),
                    unicode,
                    escape_spaces,
                );
                let count = error.error_len().unwrap_or(invalid.len());
                for byte in &invalid[..count] {
                    write!(&mut out, "\\x{byte:02x}").expect("String writes cannot fail");
                }
                remaining = &invalid[count..];
            }
        }
    }
}
