//! Development-only M4 benchmark. Creates its own synthetic HOME under the
//! package's target directory; it cannot be pointed at the user's HOME.
//! Measures discovery itself, excluding fixture creation and validation.

use projivator::discovery::{DiscoveryLimits, DiscoverySession, WorkspaceStatus};
use std::fs::{self, DirBuilder};
use std::io;
use std::os::unix::fs::DirBuilderExt;
use std::path::{Path, PathBuf};
use std::time::Instant;

const WARMUPS: usize = 5;
const SAMPLES: usize = 50;

struct Fixture(PathBuf);
impl Fixture {
    fn create(count: usize) -> io::Result<Self> {
        let target = Path::new(env!("CARGO_MANIFEST_DIR")).join("target");
        let metadata = fs::symlink_metadata(&target)?;
        if !metadata.is_dir() || metadata.file_type().is_symlink() {
            return Err(io::Error::other("Invalid local benchmark target directory"));
        }
        let root = target.join(format!("m4-discovery-benchmark-{}", std::process::id()));
        DirBuilder::new().mode(0o700).create(&root)?;
        let fixture = Self(root);
        let roots = [
            fixture.0.join("DevStudio/Projects/OpenSource"),
            fixture.0.join("DevStudio/Projects/Private"),
            fixture.0.join("DevStudio/Playground"),
        ];
        for directory in &roots {
            fs::create_dir_all(directory)?;
        }
        for i in 0..count {
            fs::create_dir(roots[i % roots.len()].join(format!("project-{i:06}")))?;
        }
        Ok(fixture)
    }
}
impl Drop for Fixture {
    fn drop(&mut self) {
        match fs::remove_dir_all(&self.0) {
            Err(error) if error.kind() != io::ErrorKind::NotFound => {
                eprintln!("Benchmark fixture cleanup failed: {error}");
            }
            _ => {}
        }
    }
}

fn main() -> io::Result<()> {
    let mut args = std::env::args_os().skip(1);
    let count = match (args.next(), args.next()) {
        (Some(value), None) if value == "250" => 250,
        (Some(value), None) if value == "1000" => 1000,
        _ => {
            return Err(io::Error::new(
                io::ErrorKind::InvalidInput,
                "Expected 250 or 1000 synthetic projects",
            ));
        }
    };
    let fixture = Fixture::create(count)?;
    let limits = DiscoveryLimits::new(count + 1).unwrap();
    let mut session = DiscoverySession::new(1).unwrap();
    println!("projects,iteration,elapsed_ns");
    for i in 0..(WARMUPS + SAMPLES) {
        let start = Instant::now();
        let snapshot = session.discover(&fixture.0, limits)?;
        let elapsed = start.elapsed().as_nanos();
        if snapshot.project_count() != count
            || snapshot
                .workspaces
                .iter()
                .any(|root| root.status != WorkspaceStatus::Complete || root.counts.conflicts != 0)
        {
            return Err(io::Error::other(
                "Incomplete or unexpected benchmark discovery",
            ));
        }
        let _ = std::hint::black_box(&snapshot);
        if i >= WARMUPS {
            println!("{count},{},{elapsed}", i - WARMUPS + 1);
        }
    }
    fs::remove_dir_all(&fixture.0)?;
    Ok(())
}
