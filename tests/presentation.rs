use projivator::discovery::{
    DiscoveredProject, DiscoveryCounts, DiscoverySnapshot, WorkspaceReport, WorkspaceStatus,
};
use projivator::domain::{Category, Project, ProjectId, WorkspaceRoot, WorkspaceRootId};
use projivator::linux_fs::DirectoryIdentity;
use projivator::presentation::{
    Banner, Choice, ColorMode, Menu, TerminalProfile, display_name, render_header,
};
use std::collections::HashSet;
use std::ffi::OsStr;
use std::io::{self, Cursor, Write};
use std::os::unix::ffi::OsStrExt;
use std::path::PathBuf;

const ASSET: &[u8] = include_bytes!("../assets/branding/terminal-banner.txt");

fn profile(width: usize, locale: &str) -> TerminalProfile {
    TerminalProfile::new(true, "xterm-256color", "", true, locale, Some(width))
}

fn header(profile: TerminalProfile, banner: Option<&Banner<'_>>, version: &str) -> String {
    let mut out = Vec::new();
    render_header(&mut out, version, profile, banner).unwrap();
    String::from_utf8(out).unwrap()
}

fn report(
    id: u64,
    category: Category,
    status: WorkspaceStatus,
    names: &[&[u8]],
) -> WorkspaceReport {
    let workspace = WorkspaceRoot::new(
        WorkspaceRootId::new(id).unwrap(),
        category,
        PathBuf::from("/fixture").join(category.label()),
    )
    .unwrap();
    let projects = names
        .iter()
        .enumerate()
        .map(|(i, name)| {
            let serial = id * 100 + i as u64 + 1;
            DiscoveredProject {
                project: Project::new(
                    ProjectId::new(1, serial).unwrap(),
                    &workspace,
                    OsStr::from_bytes(name).to_os_string(),
                )
                .unwrap(),
                identity: DirectoryIdentity {
                    device: 1,
                    inode: serial,
                },
            }
        })
        .collect();
    WorkspaceReport {
        workspace,
        status,
        projects,
        counts: DiscoveryCounts::default(),
        root_error: None,
        root_errno: None,
    }
}

#[test]
fn unsafe_name_bytes_are_distinct_and_never_execute_terminal_controls() {
    let raw = OsStr::from_bytes(b"bad\x1b[2J\n\r\t\xff\xc2\x9b");
    let shown = display_name(raw, true);
    assert_eq!(shown, r"bad\u{1b}[2J\n\r\t\xff\u{9b}");
    assert!(!shown.chars().any(char::is_control));
    assert_ne!(shown, display_name(OsStr::new(&shown), true));
    assert_eq!(
        display_name(OsStr::new("Zürich $HOME & ; * [x]"), true),
        "Zürich $HOME & ; * [x]"
    );
    assert_eq!(display_name(OsStr::new("Zürich"), false), r"Z\u{fc}rich");
    assert_eq!(
        display_name(OsStr::new(" Project "), true),
        r"\x20Project\x20"
    );
    assert_eq!(
        display_name(OsStr::new("a\u{202e}\u{200b}\u{fe0f}b"), true),
        r"a\u{202e}\u{200b}\u{fe0f}b"
    );
    assert_eq!(
        display_name(OsStr::from_bytes(b"a\xf0\x9f"), true),
        r"a\xf0\x9f"
    );
    let byte_labels = (0u8..=255)
        .map(|byte| display_name(OsStr::from_bytes(&[byte]), true))
        .collect::<HashSet<_>>();
    assert_eq!(byte_labels.len(), 256);
    assert!(
        byte_labels
            .iter()
            .all(|label| !label.chars().any(char::is_control))
    );
}

#[test]
fn menu_numbers_remain_bound_to_the_original_records() {
    let snapshot = DiscoverySnapshot {
        workspaces: vec![
            report(
                1,
                Category::OpenSource,
                WorkspaceStatus::Complete,
                &[b"Alpha", b"Beta Project", b"Zulu"],
            ),
            report(2, Category::Private, WorkspaceStatus::Complete, &[b"Alpha"]),
            report(
                3,
                Category::Playground,
                WorkspaceStatus::Complete,
                &[b"raw-\xff"],
            ),
        ],
    };
    let menu = Menu::new(&snapshot);
    let redirected = TerminalProfile::new(false, "xterm", "truecolor", false, "C", Some(120));
    let mut out = Vec::new();
    menu.render(
        &mut out,
        "0.1.0-dev",
        redirected,
        Banner::validate(ASSET).as_ref(),
    )
    .unwrap();
    menu.prompt(&mut out, redirected).unwrap();
    let text = String::from_utf8(out).unwrap();
    assert_eq!(
        text,
        concat!(
            "\n  Projivator   v0.1.0-dev\n\n",
            "\n  OpenSource\n    1   Alpha\n    2   Beta Project\n    3   Zulu\n",
            "\n  Private\n    4   Alpha\n",
            "\n  Playground\n    5   raw-\\xff\n",
            "\n  0   Exit\n\n  Select a project [0-5] > "
        )
    );
    for (number, root, entry) in [(1, 0, 0), (2, 0, 1), (3, 0, 2), (4, 1, 0), (5, 2, 0)] {
        let input = format!("{number}\n");
        let Choice::Project(chosen) = menu
            .read_choice(&mut Cursor::new(input.as_bytes()))
            .unwrap()
        else {
            panic!("valid choice was not resolved");
        };
        assert!(std::ptr::eq(
            chosen,
            &snapshot.workspaces[root].projects[entry]
        ));
    }
    let Choice::Project(last) = menu.read_choice(&mut Cursor::new(b"5\n")).unwrap() else {
        panic!("missing choice");
    };
    assert_eq!(last.project.name().as_bytes(), b"raw-\xff");
    assert!(matches!(
        menu.read_choice(&mut Cursor::new(b"6\n")).unwrap(),
        Choice::Invalid
    ));
    assert!(matches!(
        menu.read_choice(&mut Cursor::new(b"0\n")).unwrap(),
        Choice::Exit
    ));
    assert!(matches!(
        menu.read_choice(&mut Cursor::new(b"5")).unwrap(),
        Choice::Eof
    ));
}

#[test]
fn empty_and_failed_workspaces_have_distinct_status() {
    let snapshot = DiscoverySnapshot {
        workspaces: vec![
            report(1, Category::OpenSource, WorkspaceStatus::Complete, &[]),
            report(2, Category::Private, WorkspaceStatus::Missing, &[]),
            report(
                3,
                Category::Playground,
                WorkspaceStatus::Incomplete,
                &[b"Candidate"],
            ),
        ],
    };
    let menu = Menu::new(&snapshot);
    let mut out = Vec::new();
    menu.render(&mut out, "1.2.3", profile(60, "C"), None)
        .unwrap();
    let text = String::from_utf8(out).unwrap();
    assert!(text.contains("OpenSource\n        No projects found."));
    assert!(text.contains("Private\n        Directory not found."));
    assert!(text.contains("Playground\n    1   Candidate\n        Project list incomplete."));
    assert_eq!(text.matches("No projects found.").count(), 1);
    let mut roots = vec![
        report(1, Category::OpenSource, WorkspaceStatus::Inaccessible, &[]),
        report(2, Category::Private, WorkspaceStatus::Unsafe, &[]),
        report(3, Category::Playground, WorkspaceStatus::Unavailable, &[]),
    ];
    roots[1].root_errno = Some(40);
    let snapshot = DiscoverySnapshot { workspaces: roots };
    let mut out = Vec::new();
    Menu::new(&snapshot)
        .render(&mut out, "1.2.3", profile(60, "C"), None)
        .unwrap();
    let text = String::from_utf8(out).unwrap();
    assert!(text.contains("Directory is not accessible."));
    assert!(text.contains("Symbolic link in directory path. Skipped."));
    assert!(text.contains("Workspace unavailable."));
    assert!(!text.contains("No projects found."));
}

#[test]
fn whole_asset_validation_and_fallback() {
    let banner = Banner::validate(ASSET).expect("original V001 asset must validate");
    assert!(header(profile(90, "C.UTF-8"), Some(&banner), "1.2.3").contains("██████╗"));
    assert!(Banner::validate(&[]).is_none());
    assert!(Banner::validate(&ASSET[..ASSET.len() - 1]).is_none());
    let mut oversized = ASSET.to_vec();
    oversized.push(0);
    assert!(Banner::validate(&oversized).is_none());
    let mut invalid = ASSET.to_vec();
    invalid[100] = 27;
    assert!(Banner::validate(&invalid).is_none());
    invalid[100] = 0;
    assert!(Banner::validate(&invalid).is_none());
    let substitution = std::str::from_utf8(ASSET).unwrap().replacen('█', "║", 1);
    assert!(Banner::validate(substitution.as_bytes()).is_none());
    let mut last = ASSET.to_vec();
    *last.last_mut().unwrap() = b' ';
    assert!(Banner::validate(&last).is_none());
    let fallback = header(profile(120, "C.UTF-8"), None, "1.2.3");
    assert!(fallback.contains("  Projivator"));
    assert!(!fallback.contains('█'));
}

#[test]
fn exact_width_locale_and_version_switches() {
    let banner = Banner::validate(ASSET).unwrap();
    for width in [44, 45, 89, 90, 120] {
        let text = header(profile(width, "C.UTF-8"), Some(&banner), "1.2.3");
        assert_eq!(text.contains("Development Workspace Manager"), width >= 45);
        assert_eq!(text.contains('█'), width >= 90);
        assert!(!text.contains('\x1b'));
    }
    assert_eq!(
        header(profile(0, "C.UTF-8"), Some(&banner), "1.2.3"),
        "\nProjivator\n\n"
    );
    assert!(!header(profile(120, "C"), Some(&banner), "1.2.3").contains('█'));
    assert!(header(profile(90, "de_DE.utf8"), Some(&banner), "1.2.3").contains('█'));
    let version = "9".repeat(65536) + ".0.0";
    for width in [45, 90, 120] {
        assert!(!header(profile(width, "C.UTF-8"), Some(&banner), &version).contains("v999"));
    }
    let redirected =
        TerminalProfile::new(false, "xterm-direct", "truecolor", false, "C", Some(120));
    assert_eq!(
        header(redirected, Some(&banner), &version),
        format!("\n  Projivator   v{version}\n\n")
    );
    assert!(!header(redirected, None, "bad\x1b[2J").contains('\x1b'));
}

#[test]
fn color_modes_use_only_the_v001_palette_and_supported_styles() {
    let banner = Banner::validate(ASSET).unwrap();
    for (term, colorterm, mode, start, end) in [
        (
            "xterm-256color",
            "truecolor",
            ColorMode::Rgb,
            "\x1b[38;2;121;40;255m",
            "\x1b[38;2;0;201;196m",
        ),
        (
            "xterm-direct",
            "",
            ColorMode::Rgb,
            "\x1b[38;2;121;40;255m",
            "\x1b[38;2;0;201;196m",
        ),
        (
            "xterm-256color",
            "",
            ColorMode::Indexed,
            "\x1b[38;5;99m",
            "\x1b[38;5;44m",
        ),
        ("xterm", "", ColorMode::Basic, "\x1b[35m", "\x1b[36m"),
    ] {
        let p = TerminalProfile::new(true, term, colorterm, false, "C.UTF-8", Some(90));
        assert_eq!(p.color_mode(), mode);
        let text = header(p, Some(&banner), "1.2.3");
        assert!(text.contains(start) && text.contains(end));
        assert!(text.contains("\x1b[0m\n"));
    }
    for (term, no_color) in [
        ("dumb", false),
        ("unknown", false),
        ("xterm-256color", true),
    ] {
        let p = TerminalProfile::new(true, term, "", no_color, "C.UTF-8", Some(90));
        assert_eq!(p.color_mode(), ColorMode::Plain);
        assert!(!header(p, Some(&banner), "1.2.3").contains('\x1b'));
    }
    let p = TerminalProfile::new(true, "dumb", "truecolor", false, "C.UTF-8", Some(120));
    assert_eq!(header(p, Some(&banner), "1.2.3"), "\nProjivator\n\n");
}

#[test]
fn prompt_surfaces_flush_failure() {
    struct FailsFlush;
    impl Write for FailsFlush {
        fn write(&mut self, data: &[u8]) -> io::Result<usize> {
            Ok(data.len())
        }
        fn flush(&mut self) -> io::Result<()> {
            Err(io::Error::other("fixture flush failure"))
        }
    }
    let empty = DiscoverySnapshot { workspaces: vec![] };
    assert!(
        Menu::new(&empty)
            .prompt(&mut FailsFlush, profile(60, "C"))
            .is_err()
    );
}
