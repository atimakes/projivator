//! LF-terminated, bounded-memory ASCII decimal input.

use std::io::{self, BufRead};

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub(super) enum Number {
    Eof,
    Invalid,
    Value(usize),
}

pub(super) fn read_number(input: &mut impl BufRead, max: usize) -> io::Result<Number> {
    let mut value = 0usize;
    let mut seen = false;
    let mut leading_zero = false;
    let mut invalid = false;

    loop {
        let bytes = input.fill_buf()?;
        if bytes.is_empty() {
            // Like the historical shell read: an unfinished line is not a choice.
            return Ok(Number::Eof);
        }
        let end = bytes.iter().position(|&b| b == b'\n');
        let count = end.unwrap_or(bytes.len());
        if !invalid {
            for &byte in &bytes[..count] {
                if !byte.is_ascii_digit() || (seen && leading_zero) {
                    invalid = true;
                    break;
                }
                if !seen {
                    leading_zero = byte == b'0';
                    seen = true;
                }
                let next = value
                    .checked_mul(10)
                    .and_then(|n| n.checked_add(usize::from(byte - b'0')));
                match next {
                    Some(n) if n <= max => value = n,
                    _ => {
                        invalid = true;
                        break;
                    }
                }
            }
        }
        // Drain even a very large invalid line, without retaining its bytes.
        input.consume(count + if end.is_some() { 1 } else { 0 });
        if end.is_some() {
            return Ok(if invalid || !seen {
                Number::Invalid
            } else {
                Number::Value(value)
            });
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::io::{BufReader, Cursor, Read};

    #[test]
    fn exact_decimal_and_eof_contract() {
        let mut input = Cursor::new(b"\nabc\n01\n-1\n1.5\n6\n 1\n1\r\n1\0\n0\n5\n1");
        for _ in 0..9 {
            assert_eq!(read_number(&mut input, 5).unwrap(), Number::Invalid);
        }
        assert_eq!(read_number(&mut input, 5).unwrap(), Number::Value(0));
        assert_eq!(read_number(&mut input, 5).unwrap(), Number::Value(5));
        assert_eq!(read_number(&mut input, 5).unwrap(), Number::Eof);
    }

    #[test]
    fn very_long_line_is_drained_and_arithmetic_cannot_overflow() {
        let digits = std::io::repeat(b'9').take(2 * 1024 * 1024);
        let mut stream = BufReader::with_capacity(7, digits.chain(Cursor::new(b"\n2\n")));
        assert_eq!(
            read_number(&mut stream, usize::MAX).unwrap(),
            Number::Invalid
        );
        assert_eq!(read_number(&mut stream, 2).unwrap(), Number::Value(2));
        let txt = format!("{}\n", usize::MAX);
        assert_eq!(
            read_number(&mut Cursor::new(txt.as_bytes()), usize::MAX).unwrap(),
            Number::Value(usize::MAX)
        );
    }

    #[test]
    fn tiny_buffers_do_not_change_selection() {
        let mut input = BufReader::with_capacity(1, Cursor::new(b"00\n12\n0\n\xff\n"));
        assert_eq!(read_number(&mut input, 12).unwrap(), Number::Invalid);
        assert_eq!(read_number(&mut input, 12).unwrap(), Number::Value(12));
        assert_eq!(read_number(&mut input, 12).unwrap(), Number::Value(0));
        assert_eq!(read_number(&mut input, 12).unwrap(), Number::Invalid);
    }
}
