"""One independent pair per HB objective. Preserve both raw streams before grading."""
import csv
import json
import os
from pathlib import Path
import shutil
import signal
import sys
import tempfile

from compat_support import complete, contract, invoke, menu, objectives, require

VERSION = b"0.1.0-dev\n"
USAGE = b"Usage: projivator [--help | --version]\n"
HELP = (b"Projivator\nDevelopment Workspace Manager\n\nNavigate your development workspace.\n\n"
        + USAGE + b"\nSelect a project to open in a new Zed window.\n"
        b"Enter 0 to exit. Set NO_COLOR=1 to disable colors.\n"
        b"  --help     Show this help\n  --version  Print the application version\n")
MISSING_BASH = b"Zed not found. Make sure zed is on PATH.\n"
MISSING_NATIVE = b"Zed not found. Make sure a supported Zed installation is on PATH.\n"
INVALID = b"Missing or invalid VERSION file.\n"
BRAND = Path("assets/branding")
BANNER = (BRAND / "terminal-banner.txt").read_bytes()
FULL = b"".join(b"  " + line for line in BANNER.splitlines(keepends=True))
BASE = (b"  OpenSource\n    1   Alpha\n    2   Beta Project\n    3   Zulu\n\n"
        b"  Private\n    4   Portal\n\n  Playground\n    5   Demo")
SPECIAL = """Zürich $HOME & ; * [x] "quote" '"""
CONTROL = "zz\x1b[2J\n\r\t"


def layout(root):
    root.mkdir()
    bash = root / "bin/projivator"
    native = root / "target/release/projivator"
    for exe in (bash, native):
        exe.parent.mkdir(parents=True)
        shutil.copy2(exe.relative_to(root), exe)
    (root / "VERSION").write_bytes(VERSION)
    return bash, native


def damage(asset, n):
    if 134 <= n <= 138:
        return
    rows = BANNER.splitlines(keepends=True)
    bad = {139: b"", 140: b"".join(rows[:5]), 145: b"\x1b[2Jinjected\n",
           146: b"$(echo injected >injected)\n", 147: b"0"*5000 + b"\n",
           148: BANNER[:100] + b"\0" + BANNER[100:], 149: BANNER + b"\0",
           150: b"".join(rows[:5]) + rows[5].replace(b" ", b"X", 1),
           151: b"".join(rows[:5]) + rows[5].replace("═".encode(), "█".encode(), 1)}
    if n == 144:
        os.mkfifo(asset)
        return
    asset.write_bytes(bad.get(n, BANNER))
    if n == 141:
        asset.chmod(0)
    if n in (142, 143):
        item = asset if n == 142 else asset.parent
        saved = item.with_name("saved")
        item.rename(saved)
        item.symlink_to(saved)


def profile(n, env):
    if not (82 <= n <= 86 or 92 <= n <= 128 or 132 <= n <= 134
            or 139 <= n <= 152 or 154 <= n <= 157):
        return None
    if n in (82, 113, 115, 116, 152) or 123 <= n <= 133:
        env["COLORTERM"] = "truecolor"
    if n == 114:
        env["COLORTERM"] = "24bit"
    if n in (83, 84, 123, 124, 134) or 139 <= n <= 151:
        env["NO_COLOR"] = "1"
    if n in (125, 126):
        env["NO_COLOR"] = "0"
    if n in (85, 86, 127, 128):
        env["TERM"] = "dumb"
    if 119 <= n <= 122:
        env["TERM"] = ("xterm", "xterm", "unknown", "")[n-119]
    if 100 <= n <= 103:
        env["COLUMNS"] = ("0", "abc", "99999999999999999999999", "2+100")[n-100]
    if n == 105:
        env["COLUMNS"] = "60"
    if n == 106:
        env["COLUMNS"] = "120"
    if 108 <= n <= 112:
        env["LC_ALL"] = ("C", "POSIX", "", "C", "")[n-108]
        if n >= 111:
            env.update(LANG="C.UTF-8", LC_CTYPE="C" if n == 112 else "C.UTF-8")
    if 92 <= n <= 99:
        return (120, 120, 90, 89, 60, 45, 44, 20)[n-92]
    if 100 <= n <= 105:
        return 0
    return {106: 44, 116: 60, 154: 45, 155: 45}.get(n, 90)


def branding(n, raw, plain, env):
    simple = n in (85, 86, 98, 99, 100, 101, 102, 103, 104, 106, 122, 127, 128)
    compact = (n in (95, 96, 97, 105, 116, 134, 154, 155)
               or 108 <= n <= 112 or 139 <= n <= 151)
    require((FULL in plain) == (not simple and not compact), "banner level")
    if simple or compact:
        require(not any(c.encode() in plain for c in "█║═╝╗╔╚"), "partial banner")
        require((b"\nProjivator\n" if simple else b"  Projivator") in plain, "title")
    for label in (b"Development Workspace Manager", b"Navigate your development workspace."):
        require((label in plain) != simple, "branding copy")
    require(b"injected" not in plain and b"\x1b" not in plain, "terminal injection")
    if "NO_COLOR" in env or env["TERM"] in ("", "unknown", "dumb"):
        require(b"\x1b" not in raw, "plain mode")
    if n >= 154:
        require(b"v1.0.0" not in plain, "overlong header")
    blue = b"\x1b[38;2;0;157;255m"
    if n in (82, 116):
        require(blue in raw, "truecolor")
    if n == 116:
        require(blue + b"Projivator\x1b[0m" in raw, "compact reset")
    if n in (113, 114, 115, 152):
        rows = [r for r in raw.splitlines() if r.startswith(b"  \x1b[38;2;121;40;255m")]
        require(len(rows) == 6 and all(blue in r and r.endswith(b"\x1b[0m")
                and b"\x1b[38;2;0;201;196m" in r for r in rows), "gradient")
    if n == 115:
        palette = json.loads((BRAND / "color-palette.json").read_text())
        for name in ("Vibrant Violet", "Electric Blue", "Turquoise", "Cyan", "Silver Gray", "Frost White"):
            rgb = bytes.fromhex(palette[name][1:])
            require(b"\x1b[38;2;" + b";".join(str(c).encode() for c in rgb) + b"m" in raw, "palette")
    if n in (117, 118, 119, 120):
        codes = ("38;5;99", "38;5;39", "38;5;44") if n < 119 else ("35", "34", "36")
        positions = [raw.index(f"\x1b[{code}m".encode()) for code in codes]
        require(positions == sorted(positions) and b"\x1b[38;2;" not in raw, "color order")


def case(n, title, root, native, dest):
    bash, rust = layout(root)
    exe = rust if native else bash
    home = root / "home"
    tools = root / "tools"
    tools.mkdir()
    for name in ("readlink", "stty"):
        if name != "stty" or n not in (104, 105):
            (tools / name).symlink_to("/usr/bin/" + name)
    editor = home / ".local/zed.app/bin/zed"
    editor.parent.mkdir(parents=True)
    (home / ".local").chmod(0o700)
    if n != 74:
        shutil.copy2("target/zed", editor)
    env = dict(HOME=str(home), PATH=f"{tools}:{editor.parent}", LC_ALL="C.UTF-8", TERM="xterm-256color")
    width = profile(n, env)
    if 129 <= n <= 131:
        env.update(COLORTERM="truecolor", COLUMNS="120")
    if n in (14, 15, 75) or width is not None:
        (tools / "projivator").symlink_to(exe)
        exe = tools / "projivator"
    asset = root / BRAND / "terminal-banner.txt"
    asset.parent.mkdir(parents=True)
    damage(asset, n)
    studio = home / "DevStudio"
    opened, private, play = studio / "Projects/OpenSource", studio / "Projects/Private", studio / "Playground"
    for folder in (opened, private, play):
        folder.mkdir(parents=True)
    if n in (3, 4):
        private.rmdir()
    if n > 4:
        for folder in (opened/"Alpha/Nested", opened/"Beta Project", opened/"Zulu",
                       opened/".hidden", private/"Portal", play/"Demo"):
            folder.mkdir(parents=True)
        (opened/"File").touch()
        (opened/"Escape").symlink_to(tools)
    version = VERSION
    if 17 <= n <= 33:
        version = title[7:].encode() + b"\n"
    if 34 <= n <= 55:
        version = title[8:-1].encode() + b"\n"
    if 56 <= n <= 66:
        version = {56: b"", 57: b"1.2.3", 58: b"1.2.3\r\n"}.get(
            n, b"1.2.3-$(echo injected >injected)\n" if n < 61 else b"1.2.3-\x1b[2J\n")
    if n in (69, 70):
        version = b"1.0.0+build.42\n"
    if 153 <= n <= 157:
        version = b"1.0.0+" + b"0"*199 + b"1\n"
    file = root / "VERSION"
    file.write_bytes(version)
    if n == 16:
        file.unlink()
    args, expected, code, error = (), None, 0, b""
    choice, project, action = b"0\n", None, None
    if n in (12, 13, 64, 65, 87, 88, 89, 90, 135, 136):
        args, expected = ("--help",), HELP
    elif n in (66, 71):
        args, expected, code, error = ("--bad",), b"", 2, USAGE
    elif 14 <= n <= 63 or n in (91, 137, 153):
        args, expected = ("--version",), version
        if n == 16 or 34 <= n <= 63:
            expected, code, error = b"", 1, INVALID
        if n == 63:
            args, choice = (), b"1\n"
    elif n in (1, 2):
        choice = b""
    elif 5 <= n <= 8:
        choice, project = b"2\n", opened/"Beta Project"
    elif n in (9, 10):
        choice, project = b"\nabc\n01\n-1\n1.5\n6\n99999999999999999999999\n$(touch injected)\n4\n", private/"Portal"
        error = b"Invalid selection. Enter a number between 0 and 5.\n"*8
    elif n in (72, 73, 132, 133):
        project = play/"Fail"
        project.mkdir()
        choice, code, error = b"6\n", 1, b"Failed to launch Zed.\n"
    elif n == 74:
        choice, code = b"1\n", 127
        error = MISSING_NATIVE if native else MISSING_BASH
    elif 75 <= n <= 78:
        project = play/SPECIAL
        project.mkdir()
        choice = b"6\n"
        if n > 75:
            project = play/CONTROL
            project.mkdir()
            choice = b"7\n"
    elif 79 <= n <= 81:
        component = (opened, opened.parent, studio)[n-79]
        component.rename(root/"saved")
        component.symlink_to(root/"saved")
    elif n == 138:
        choice, project = b"1\n", opened/"Alpha"
    elif n == 158:
        def action(*_):
            (opened/"Alpha").rename(root/"saved")
            (opened/"Alpha").symlink_to(tools)
        choice, code, error = b"1\n", 1, b"Project is no longer available or safe to open.\n"
    elif n == 159:
        choice, code = b"", 130
        action = lambda child, _: os.kill(child.pid, signal.SIGINT)
    result = invoke(exe, home, "", root, environment=env, columns=width,
                    data=choice, action=action, args=args, seconds=10)
    rc, out, err = result
    dest.mkdir()
    for name, value in (("stdout", out), ("stderr", err), ("exit", str(rc).encode())):
        (dest/name).write_bytes(value)
    for name in ("calls", "m6-launch.log"):
        if (home/name).exists():
            shutil.copyfile(home/name, dest/name)
    if n == 16 and not native:
        # Bash may also diagnose the failing redirection with a fixture path.
        require(err.startswith(os.fsencode(exe) + b": ") and
                err.endswith(b"/VERSION: No such file or directory\n" + INVALID)
                and err.count(b"\n") == 2 and b"\x1b" not in err, "missing VERSION")
        error = err
    fields = contract(result, home, code, error, project, expected)
    if fields:
        require(fields[0] == os.fsencode(editor), "argv0")
        if native:
            require(fields[-3:] == [b"", b"null", b""], "native descriptors")
    require(not (root/"injected").exists(), "command injection")
    if expected is None:
        count = 0 if n <= 4 else {72: 6, 73: 6, 75: 6, 76: 7, 77: 7, 78: 7,
                                   79: 2, 80: 1, 81: 0, 132: 6, 133: 6}.get(n, 5)
        plain = menu(out, count)
        if width is None:
            require(b"  Projivator   v" + version in out, "header")
            require(b"\x1b" not in out, "redirected escape")
        else:
            branding(n, out, plain, env)
        if n <= 2:
            require(out.count(b"No projects found.") == 3 and out.endswith(b"\n"), "empty EOF")
        elif n <= 4:
            require(b"Directory not found." in out, "missing category")
        elif 79 <= n <= 81:
            require(b"Alpha" not in out and b"Skipped." in out, "unsafe root")
        else:
            require(BASE in plain, "order and filtering")
        if 76 <= n <= 78:
            require(b"\\n\\r\\t" in out and CONTROL.encode() not in out, "control bytes")
        if n in (9, 10):
            require(out.count(b"Select a project") == 9, "retry")
    return result


def compare(n, bash, rust, *, launches):
    if n == 74:
        if (bash[0] == rust[0] == 127 and bash[1] and bash[1] == rust[1]
                and bash[2] == MISSING_BASH and rust[2] == MISSING_NATIVE
                and launches == (False, False)):
            return "APPROVED_DEVIATION", "HB-074 maintainer approval PRJ-08.10.4"
        return "FAIL", "HB-074 contract"
    if bash == rust:
        return "PASS", ""
    if n == 159 and bash[1] == rust[1] + b"\n":
        return "APPROVED_DEVIATION", "M5 SIGINT without newline"
    if n == 16 and bash[1] == rust[1]:
        return "APPROVED_DEVIATION", "M3-06 path-free diagnostic"
    if n in (76, 77, 78):
        lines = [v[1].splitlines(keepends=True) for v in (bash, rust)]
        changed = [(a, b) for a, b in zip(*lines) if a != b]
        if (len(lines[0]) == len(lines[1]) and len(changed) == 1
                and changed[0][0].startswith(b"    7   $'zz")
                and changed[0][1] == b"    7   zz\\u{1b}[2J\\n\\r\\t\n"):
            return "APPROVED_DEVIATION", "M5 escaped control label, exact argument"
    return "FAIL", "unapproved raw difference"


def main(evidence):
    rows = objectives()
    results = {r["id"]: ("NOT_RUN", "") for r in rows}
    with tempfile.TemporaryDirectory(dir=Path.cwd()/"target") as tmp:
        root = Path(tmp)/"candidate"
        try:
            for n, row in enumerate(rows, 1):
                key = row["id"]
                pair = []
                launches = []
                for native in (False, True):
                    dest = evidence / (key + ("-native" if native else "-bash"))
                    try:
                        pair.append(case(n, row["objective"], root, native, dest))
                        launches.append((dest/"calls").exists() or (dest/"m6-launch.log").exists())
                    except AssertionError as exc:
                        results[key] = "FAIL", f"{dest.name}: {exc}"
                        if str(exc) not in ("stdout", "stderr", "exit status", "header", "banner level"):
                            raise
                    except Exception as exc:
                        results[key] = "ERROR", str(exc)
                        raise
                    finally:
                        if root.exists():
                            shutil.rmtree(root)
                if len(pair) == 2:
                    results[key] = compare(n, *pair, launches=tuple(launches))
                print(key, *results[key], flush=True)
            complete((k for k, v in results.items() if v[0] != "NOT_RUN"), results)
        finally:
            with (evidence/"deviations.csv").open("w") as stream:
                writer = csv.writer(stream)
                writer.writerow(("id", "status", "reason"))
                for key, result in results.items():
                    writer.writerow((key, *result))
    if any(v[0] == "FAIL" for v in results.values()):
        return 1
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(Path(sys.argv[1])))
    except Exception:
        import traceback
        traceback.print_exc()
        sys.exit(2)
