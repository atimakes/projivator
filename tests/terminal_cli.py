"""M5 executable test harness; Python standard library, private fixtures only."""

import errno
import fcntl
import os
from pathlib import Path
import pty
import re
import selectors
import shutil
import signal
import struct
import subprocess
import sys
import tempfile
import termios
import time

PROMPT = b"Select a project [0-"
MISSING_EDITOR = b"Zed not found. Make sure a supported Zed installation is on PATH.\n"
VERSION_ERROR = b"Missing or invalid VERSION file.\n"
CAP = 512 * 1024
DEADLINE = 5.0
PASSED = 0


def check(label, condition):
    global PASSED
    if not condition:
        raise AssertionError(label)
    PASSED += 1
    print(f"PASS: {label}", flush=True)


def screen(raw):
    # Only allow the SGR family that the native renderer deliberately emits.
    return re.sub(rb"\x1b\[[0-9;]+m", b"", raw).replace(b"\r\n", b"\n")


def size(fd, columns):
    fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack("HHHH", 24, columns, 0, 0))


def kill_owned_group(child):
    # The unreaped session leader reserves the PID even after exit.
    try:
        os.killpg(child.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass


def invoke(exe, home, mockbin, cwd, *, args=(), data=b"0\n", columns=None,
           updates=None, action=None, tty_input=False, broken_stdout=False,
           environment=None, pass_fds=(), cap=CAP, seconds=DEADLINE, timing=None, prompt=PROMPT):
    """Bound time/output, own one child session, never run a real editor."""
    env = {
        "HOME": str(home), "PATH": str(mockbin), "TERM": "xterm-256color",
        "LC_ALL": "C.UTF-8", "NO_COLOR": "1",
    }
    if environment is not None:
        env = environment.copy()
    for key, value in (updates or {}).items():
        if value is None:
            env.pop(key, None)
        else:
            env[key] = value
    master = slave = broken_write = None
    original = None
    child = None
    out = bytearray()
    err = bytearray()
    acted = False
    sent = False
    deadline = time.monotonic() + seconds
    try:
        if columns is not None:
            if broken_stdout:
                raise ValueError("conflicting output fixture")
            master, slave = pty.openpty()
            size(slave, columns)
            original = termios.tcgetattr(slave)
        elif broken_stdout:
            read_end, broken_write = os.pipe()
            os.close(read_end)
        if tty_input and slave is None:
            raise ValueError("TTY input requires a PTY")
        started = time.monotonic_ns()
        child = subprocess.Popen(
            [str(exe), *args], cwd=cwd, env=env,
            stdin=slave if tty_input else subprocess.PIPE,
            stdout=slave if slave is not None else (
                broken_write if broken_stdout else subprocess.PIPE
            ),
            stderr=subprocess.PIPE, start_new_session=True, close_fds=True, pass_fds=pass_fds,
        )
        if broken_write is not None:
            os.close(broken_write)
            broken_write = None

        def send_input():
            nonlocal sent
            if sent:
                return
            sent = True
            if len(data) > 1024:
                raise ValueError("oversized harness input")
            if tty_input:
                if data:
                    os.write(master, data)
            else:
                try:
                    if data:
                        child.stdin.write(data)
                        child.stdin.flush()
                except BrokenPipeError:
                    pass
                finally:
                    try:
                        child.stdin.close()
                    except BrokenPipeError:
                        pass

        with selectors.DefaultSelector() as selector:
            stdout_fd = master if master is not None else (
                child.stdout.fileno() if child.stdout is not None else None
            )
            if stdout_fd is not None:
                os.set_blocking(stdout_fd, False)
                selector.register(stdout_fd, selectors.EVENT_READ, out)
            stderr_fd = child.stderr.fileno()
            os.set_blocking(stderr_fd, False)
            selector.register(stderr_fd, selectors.EVENT_READ, err)
            if action is None and not tty_input:
                send_input()
            # Keep the leader unreaped until its private group is cleaned.
            exited = None
            while selector.get_map() or exited is None:
                if exited is None and os.waitid(os.P_PID, child.pid,
                                               os.WEXITED | os.WNOHANG | os.WNOWAIT):
                    exited = time.monotonic()
                if exited and selector.get_map() and time.monotonic() - exited > 0.5:
                    raise AssertionError("descendant kept stream open")
                if time.monotonic() > deadline:
                    raise TimeoutError("native CLI exceeded deadline")
                if not acted and prompt in out and (action is not None or tty_input):
                    acted = True
                    if action is not None:
                        action(child, master)
                    if data or tty_input:
                        send_input()
                if exited is not None and slave is not None:
                    if termios.tcgetattr(slave) != original:
                        raise AssertionError("terminal mode changed")
                    os.close(slave)
                    slave = None
                if not selector.get_map():
                    if not exited:
                        time.sleep(0.0001)
                    continue
                for event, _ in selector.select(min(0.05, max(0, deadline - time.monotonic()))):
                    try:
                        chunk = os.read(event.fd, 8192)
                    except BlockingIOError:
                        continue
                    except OSError as exc:
                        if event.fd == master and exc.errno == errno.EIO:
                            chunk = b""
                        else:
                            raise
                    if not chunk:
                        selector.unregister(event.fd)
                        continue
                    event.data.extend(chunk)
                    if timing is not None and action and "prompt_ns" not in timing and prompt in out:
                        timing["prompt_ns"] = time.monotonic_ns() - started
                    if len(out) + len(err) > cap:
                        raise AssertionError("native CLI output cap exceeded")
            if (action is not None or tty_input) and not acted:
                raise AssertionError("prompt not observed before process exit")
        finished = time.monotonic_ns()
        kill_owned_group(child)
        status = child.wait(timeout=2)
        if timing is not None:
            timing["ns"] = finished - started
        if (home / "zed-invoked").exists():
            raise AssertionError("mock editor was unexpectedly executed")
        return status, bytes(out), bytes(err)
    finally:
        if child is not None:
            if child.returncode is None:
                kill_owned_group(child)
                child.wait(timeout=2)
            for stream in (child.stdin, child.stdout, child.stderr):
                if stream is not None and not stream.closed:
                    try:
                        stream.close()
                    except BrokenPipeError:
                        pass
        for fd in (master, slave, broken_write):
            if fd is not None:
                os.close(fd)


def main():
    source, banner_source, parent = map(Path, sys.argv[1:])
    if os.geteuid() == 0:
        raise SystemExit("Run M5 security tests as the unprivileged reference user")
    original_banner = banner_source.read_bytes()
    with tempfile.TemporaryDirectory(prefix="m5-cli-", dir=parent) as tmp:
        root = Path(tmp)
        exe = root / "target/release/projivator"
        exe.parent.mkdir(parents=True)
        shutil.copy2(source, exe)
        version = root / "VERSION"
        version.write_bytes(b"0.1.0-dev\n")
        asset_dir = root / "assets/branding"
        asset_dir.mkdir(parents=True)
        asset = asset_dir / "terminal-banner.txt"
        asset.write_bytes(original_banner)
        home = root / "home"
        open_root = home / "DevStudio/Projects/OpenSource"
        private = home / "DevStudio/Projects/Private"
        play = home / "DevStudio/Playground"
        for path in (open_root / "Alpha", open_root / "Beta Project",
                     open_root / "Zulu", open_root / ".hidden",
                     open_root / "Alpha/Nested", private / "Portal", play / "Demo"):
            path.mkdir(parents=True)
        (open_root / "regular").write_bytes(b"fixture")
        (open_root / "Link").symlink_to(open_root / "Alpha")
        mockbin = root / "mock-bin"
        mockbin.mkdir()
        mock = mockbin / "zed"
        mock.write_text('#!/bin/sh\n: > "$HOME/zed-invoked"\nexit 99\n')
        mock.chmod(0o700)
        cwd = root / "different-cwd"
        cwd.mkdir()
        (cwd / "VERSION").write_bytes(b"9.9.9\n")

        def run(**kwargs):
            return invoke(exe, home, mockbin, cwd, **kwargs)

        rc, out, err = run()
        check("redirected menu exact grouping, numbering and header",
              rc == 0 and not err and out == (
                  b"\n  Projivator   v0.1.0-dev\n\n"
                  b"\n  OpenSource\n    1   Alpha\n    2   Beta Project\n    3   Zulu\n"
                  b"\n  Private\n    4   Portal\n"
                  b"\n  Playground\n    5   Demo\n"
                  b"\n  0   Exit\n\n  Select a project [0-5] > "
              ))
        check("EOF exits cleanly", run(data=b"") == (0, out + b"\n", b""))
        check("unterminated selection is EOF", run(data=b"1") == (0, out + b"\n", b""))
        rc, invalid_out, err = run(data=b"\nabc\n01\n-1\n1.5\n6\n999999999999999999999999\n$(touch injected)\n0\n")
        check("eight invalid choices retry the same snapshot",
              rc == 0 and invalid_out.count(PROMPT) == 9
              and err.count(b"Invalid selection.") == 8 and not (cwd / "injected").exists())
        for choice in [b"1\n", b"5\n"]:
            rc, chosen_out, err = run(data=choice)
            check(f"selection {choice.strip().decode()} rejects unapproved editor PATH",
                  rc == 127 and chosen_out == out and err == MISSING_EDITOR)
        check("native version follows executable instead of cwd",
              run(args=("--version",), data=b"") == (0, b"0.1.0-dev\n", b""))
        check("invalid HOME is rejected",
              run(updates={"HOME": "relative"}) == (1, b"", b"HOME must be an absolute path.\n"))
        symlink_home = root / "linked-home"
        symlink_home.symlink_to(home)
        check("symlink HOME fails closed",
              run(updates={"HOME": str(symlink_home)}) == (
                  1, b"", b"Unable to resolve HOME safely for project discovery.\n"))
        version.unlink()
        check("missing VERSION prevents menu", run() == (1, b"", VERSION_ERROR))
        rc, help_out, err = run(args=("--help",))
        check("help is independent of VERSION", rc == 0 and not err and b"Usage: projivator" in help_out)
        check("argument errors precede VERSION",
              run(args=("--bad",)) == (2, b"", b"Usage: projivator [--help | --version]\n"))
        version.write_bytes(b"0.1.0-dev\n")

        alias = root / "alias"
        alias.symlink_to(exe)
        rc, alias_out, err = invoke(alias, home, mockbin, cwd, columns=90)
        check("symlink executable resolves original development assets",
              rc == 0 and not err and "██████╗".encode() in screen(alias_out))
        wrong = root / "wrong-layout"
        shutil.copy2(exe, wrong)
        check("unapproved executable layout rejected",
              invoke(wrong, home, mockbin, cwd, args=("--version",)) == (1, b"", VERSION_ERROR))

        # Root states and malicious name examples use only private fixture paths.
        status_home = root / "status-home"
        status_open = status_home / "DevStudio/Projects/OpenSource"
        status_open.mkdir(parents=True)
        (status_home / "DevStudio/Playground").symlink_to(status_open)
        rc, state_out, err = invoke(exe, status_home, mockbin, cwd)
        check("empty, missing, and unsafe roots remain distinct",
              rc == 0 and not err and b"OpenSource\n        No projects found." in state_out
              and b"Private\n        Directory not found." in state_out
              and b"Playground\n        Symbolic link in directory path. Skipped." in state_out)
        status_open.chmod(0o000)
        try:
            rc, state_out, err = invoke(exe, status_home, mockbin, cwd)
            check("permission failure is not an empty root",
                  rc == 0 and not err and b"Directory is not accessible." in state_out
                  and b"No projects found." not in state_out)
        finally:
            status_open.chmod(0o700)

        for name in (b"zz\x1b[2J\n\r\t", b"raw-\xff", "bidi-\u202e".encode(), b"$(touch injected)"):
            os.mkdir(os.fsencode(play) + b"/" + name)
        rc, safe_out, err = run()
        check("unsafe project bytes remain escaped and no command runs",
              rc == 0 and not err and b"\\u{1b}[2J\\n\\r\\t" in safe_out
              and b"raw-\\xff" in safe_out and b"bidi-\\u{202e}" in safe_out
              and b"\x1b" not in safe_out and not (cwd / "injected").exists())

        first_row = original_banner.splitlines()[0]
        for width in (20, 44, 45, 89, 90, 120):
            rc, raw, err = run(columns=width)
            plain = screen(raw)
            check(f"PTY width {width}: exact V001 header threshold",
                  rc == 0 and not err and PROMPT in plain
                  and (b"Development Workspace Manager" in plain) == (width >= 45)
                  and (first_row in plain) == (width >= 90) and b"\x1b" not in raw)
        rc, raw, err = run(columns=44, updates={"COLUMNS": "120"})
        check("real stdout width overrides COLUMNS", rc == 0 and not err and first_row not in raw
              and b"Development Workspace Manager" not in raw)
        rc, raw, err = run(columns=0, updates={"COLUMNS": "90"})
        check("zero PTY width falls back to validated COLUMNS", rc == 0 and not err and first_row in raw)
        for width in ("0", "999999999999999999999", "2+80", "01"):
            rc, raw, err = run(columns=0, updates={"COLUMNS": width})
            check(f"invalid COLUMNS {width} uses simple header",
                  rc == 0 and not err and b"Development Workspace Manager" not in raw)

        for setting in ({"LC_ALL": "C"}, {"LC_ALL": "C", "LANG": "de_DE.utf8"},
                        {"LC_ALL": None, "LC_CTYPE": "C", "LANG": "de_DE.utf8"}):
            rc, raw, err = run(columns=90, updates=setting)
            check("non-UTF8 locale precedence uses compact header",
                  rc == 0 and not err and first_row not in screen(raw)
                  and b"Development Workspace Manager" in raw)
        rc, raw, err = run(columns=90, updates={"LC_ALL": None, "LC_CTYPE": None, "LANG": "de_DE.utf8"})
        check("UTF8 LANG enables full banner", rc == 0 and not err and first_row in raw)
        for term, color, start, end in (
            ("xterm-256color", "truecolor", b"\x1b[38;2;121;40;255m", b"\x1b[38;2;0;201;196m"),
            ("xterm-direct", "", b"\x1b[38;2;121;40;255m", b"\x1b[38;2;0;201;196m"),
            ("xterm-256color", "", b"\x1b[38;5;99m", b"\x1b[38;5;44m"),
            ("xterm", "", b"\x1b[35m", b"\x1b[36m"),
        ):
            rc, raw, err = run(columns=90, updates={"TERM": term, "COLORTERM": color, "NO_COLOR": None})
            check(f"PTY palette {term}/{color or 'default'}",
                  rc == 0 and not err and start in raw and end in raw
                  and first_row in screen(raw) and b"\x1b" not in screen(raw))
        for value in ("0", "1", "anything"):
            rc, raw, err = run(columns=90, updates={"NO_COLOR": value, "COLORTERM": "truecolor"})
            check(f"nonempty NO_COLOR={value} disables ANSI", rc == 0 and not err and b"\x1b" not in raw and first_row in raw)
        rc, raw, err = run(columns=120, updates={"TERM": "dumb", "COLORTERM": "truecolor", "NO_COLOR": None})
        check("TERM=dumb overrides color and width", rc == 0 and not err and b"\x1b" not in raw
              and b"Development Workspace Manager" not in raw)
        rc, raw, err = run(columns=90, updates={"TERM": "unknown", "NO_COLOR": None})
        check("unknown TERM remains plain", rc == 0 and not err and b"\x1b" not in raw)
        rc, raw, err = run(columns=90, data=b"1\n", updates={"COLORTERM": "truecolor", "NO_COLOR": None})
        check("redirected stderr never uses ANSI when stdout is a colored PTY", rc == 127 and err == MISSING_EDITOR)

        # Missing/corrupt/symlink/non-regular assets must never partially render.
        def fallback(label):
            rc, raw, err = run(columns=90)
            check(label, rc == 0 and not err and first_row not in raw
                  and b"Development Workspace Manager" in raw and b"\x1b" not in raw
                  and b"injected" not in raw.split(b"OpenSource", 1)[0])

        asset.unlink()
        fallback("missing banner uses compact fallback")
        for label, blob in (
            ("empty banner", b""),
            ("truncated banner", original_banner[:-1]),
            ("oversized banner", original_banner + b"\0"),
            ("ANSI-injected banner", b"\x1b[2Jinjected\n"),
            ("embedded NUL", original_banner[:100] + b"\0" + original_banner[101:]),
            ("same-size V001 glyph substitution", original_banner.replace("█".encode(), "║".encode(), 1)),
            ("last-row corruption", original_banner[:-2] + b"X\n"),
        ):
            asset.write_bytes(blob)
            fallback(label)
        asset.write_bytes(original_banner)
        asset.chmod(0o000)
        try:
            fallback("unreadable valid banner")
        finally:
            asset.chmod(0o600)
        asset.unlink()
        asset.mkdir()
        fallback("directory in place of banner")
        asset.rmdir()
        os.mkfifo(asset)
        fallback("FIFO in place of banner does not block")
        asset.unlink()
        saved = root / "saved-banner"
        saved.write_bytes(original_banner)
        asset.symlink_to(saved)
        fallback("banner symlink rejected")
        asset.unlink()
        asset.write_bytes(original_banner)
        real = root / "real-branding"
        asset_dir.rename(real)
        asset_dir.symlink_to(real)
        fallback("intermediate branding symlink rejected")
        asset_dir.unlink()
        real.rename(asset_dir)
        assets = asset_dir.parent
        real_assets = root / "real-assets"
        assets.rename(real_assets)
        assets.symlink_to(real_assets)
        fallback("assets root symlink rejected")
        assets.unlink()
        real_assets.rename(assets)
        rc, raw, err = run(columns=90)
        check("original banner restored; no runtime palette file needed",
              rc == 0 and not err and first_row in raw)

        long_version = b"1.0.0+" + b"9" * 200 + b"\n"
        version.write_bytes(long_version)
        check("long version remains exact via --version", run(args=("--version",)) == (0, long_version, b""))
        for width in (45, 90):
            rc, raw, err = run(columns=width)
            check(f"overlong version omitted at {width} columns",
                  rc == 0 and not err and b"v1.0.0+" not in raw and PROMPT in raw)
        version.write_bytes(b"0.1.0-dev\n")

        rc, raw, err = run(columns=90, tty_input=True)
        check("keyboard-style canonical PTY input exits without mode changes",
              rc == 0 and not err and PROMPT in raw)
        rc, raw, err = run(columns=90, data=b"1\n",
                           action=lambda child, master: size(master, 44))
        check("resize while waiting does not change selection or redraw menu",
              rc == 127 and err == MISSING_EDITOR and raw.count(PROMPT) == 1)
        for width in (None, 90):
            rc, raw, err = run(columns=width, data=b"",
                               action=lambda child, master: os.kill(child.pid, signal.SIGINT))
            check(f"SIGINT at flushed prompt exits 130 (PTY={width is not None})",
                  rc == 130 and not err and PROMPT in raw)
        rc, raw, err = run(broken_stdout=True, data=b"")
        check("closed stdout returns controlled I/O failure", rc == 1 and not raw and err == b"Input/output error.\n")
        check("no real or mock editor launch, no project-code side effect",
              not (home / "zed-invoked").exists() and not (cwd / "injected").exists())

    print(f"RESULT: {PASSED} executable/PTY checks passed, 0 failed", flush=True)


def terminate(_signum, _frame):
    # The outer timeout sends SIGTERM to this Python process. Unwind the
    # active fixture so its owned child session is cleaned up in finally.
    raise TimeoutError("terminal test campaign interrupted")


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, terminate)
    main()
