use std::fs;
use std::io::Read;
use std::os::unix::fs::{DirBuilderExt, symlink};
use std::path::Path;
use std::process::{Command, Stdio};

fn capture(stream: impl Read, expected: &str) -> Vec<u8> {
    // One extra byte detects unexpected trailing output.
    let mut bytes = Vec::new();
    stream
        .take(expected.len() as u64 + 1)
        .read_to_end(&mut bytes)
        .unwrap();
    bytes
}

fn check(exe: &Path, args: &[&str], code: i32, stdout: &str, stderr: &str) {
    let mut child = Command::new("/usr/bin/timeout")
        .args(["-k", "1", "3"])
        .arg(exe)
        .args(args)
        .env_clear()
        .current_dir("/")
        .stdin(Stdio::null())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .unwrap();
    let output = child.stdout.take().unwrap();
    let (out, err) = std::thread::scope(|scope| {
        let reader = scope.spawn(move || capture(output, stdout));
        let err = capture(child.stderr.take().unwrap(), stderr);
        (reader.join().unwrap(), err)
    });
    assert_eq!(child.wait().unwrap().code(), Some(code));
    assert!(out == stdout.as_bytes(), "stdout mismatch for {args:?}");
    assert_eq!(err, stderr.as_bytes());
}

#[test]
fn cli_contract_in_private_layout() {
    let root = Path::new(env!("CARGO_TARGET_TMPDIR")).join(format!("cli-{}", std::process::id()));
    fs::DirBuilder::new().mode(0o700).create(&root).unwrap();
    struct Cleanup<'a>(&'a Path);
    impl Drop for Cleanup<'_> {
        fn drop(&mut self) {
            if let Err(error) = fs::remove_dir_all(self.0) {
                eprintln!("CLI fixture cleanup failed: {error}");
            }
        }
    }
    let cleanup = Cleanup(&root);
    let bin = root.join("target/debug");
    fs::create_dir_all(&bin).unwrap();
    let exe = bin.join("projivator");
    fs::copy(env!("CARGO_BIN_EXE_projivator"), &exe).unwrap();
    let file = root.join("VERSION");
    let usage = "Usage: projivator [--help | --version]\n";
    let error = "Missing or invalid VERSION file.\n";
    let help = "Projivator
Development Workspace Manager

Navigate your development workspace.

Usage: projivator [--help | --version]

Select a project to open in a new Zed window.
Enter 0 to exit. Set NO_COLOR=1 to disable colors.
  --help     Show this help
  --version  Print the application version\n";

    check(&exe, &[], 1, "", error);
    check(&exe, &["--help"], 0, help, "");
    check(&exe, &["-h"], 2, "", usage);
    check(&exe, &["--help", "--version"], 2, "", usage);
    check(&exe, &["--version"], 1, "", error);
    let invalid: &[&[u8]] = &[
        b"",
        b"1.2.3",
        b"1.2.3\r\n",
        b"1.2.3\nextra\n",
        b"1.2.3\0\n",
        b"1.2.3-\xff\n",
        b"1.2.3-\x1b[2J\n",
        b"01.2.3\n",
    ];
    for bad in invalid {
        fs::write(&file, bad).unwrap();
        check(&exe, &["--version"], 1, "", error);
    }

    // The limit includes the final LF. All three inputs are valid SemVer.
    const LIMIT: usize = 1024 * 1024;
    for size in [LIMIT - 1, LIMIT, LIMIT + 1] {
        let data = format!("{}.2.3\n", "9".repeat(size - 5));
        assert_eq!(data.len(), size);
        fs::write(&file, &data).unwrap();
        if size <= LIMIT {
            check(&exe, &["--version"], 0, &data, "");
        } else {
            check(&exe, &["--version"], 1, "", error);
        }
    }
    let good = "1.2.3-dev+001\n";
    fs::write(&file, good).unwrap();
    check(&exe, &["--version"], 0, good, "");
    check(&exe, &[], 1, "", "HOME must be an absolute path.\n");
    fs::rename(&file, root.join("original")).unwrap();
    symlink("original", &file).unwrap();
    check(&exe, &["--version"], 1, "", error);
    fs::remove_file(&file).unwrap();
    fs::create_dir(&file).unwrap();
    check(&exe, &["--version"], 1, "", error);
    fs::remove_dir(&file).unwrap();
    assert!(
        Command::new("/usr/bin/mkfifo")
            .arg(&file)
            .status()
            .unwrap()
            .success()
    );
    check(&exe, &["--version"], 1, "", error);
    check(&exe, &["--help"], 0, help, "");
    drop(cleanup);
    assert!(!root.exists());
}
