"""M6 native reference dispatch: owned fixtures and a compiled ELF mock only."""
import os
from pathlib import Path
import selectors
import shutil
import signal
import subprocess
import sys
import tempfile
import time

PASSED = 0
PROMPT = b"Select a project [0-"
MISSING = b"Zed not found. Make sure a supported Zed installation is on PATH.\n"
UNSAFE = b"Zed installation is no longer available or safe to launch.\n"
PROJECT = b"Project is no longer available or safe to open.\n"
FAILED = b"Failed to launch Zed.\n"


def check(label, condition):
    global PASSED
    if not condition:
        raise AssertionError(label)
    PASSED += 1
    print(f"PASS: {label}", flush=True)


def invoke(exe, home, path, cwd, choice=b"1\n", action=None):
    env = {
        "HOME": str(home), "PATH": path, "NO_COLOR": "1", "LC_ALL": "C.UTF-8",
        "DISPLAY": ":77", "WAYLAND_DISPLAY": "mock-wayland", "XDG_RUNTIME_DIR": str(home),
        "DBUS_SESSION_BUS_ADDRESS": "unix:path=/nonexistent-m6-bus",
        "LD_LIBRARY_PATH": str(home / "nonexistent-libs"), "SSH_AUTH_SOCK": "mock-agent",
        "PROJIVATOR_TEST_SECRET": "synthetic-not-a-secret", "GIT_CONFIG_COUNT": "0",
    }
    child = subprocess.Popen([exe], cwd=cwd, env=env, stdin=subprocess.PIPE,
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                             close_fds=True, start_new_session=True)
    prefix = bytearray()
    try:
        if action is not None:
            deadline = time.monotonic() + 5
            with selectors.DefaultSelector() as selector:
                selector.register(child.stdout, selectors.EVENT_READ)
                while PROMPT not in prefix:
                    remaining = deadline - time.monotonic()
                    if remaining <= 0 or not selector.select(remaining):
                        raise TimeoutError("prompt not observed")
                    chunk = os.read(child.stdout.fileno(), 8192)
                    if not chunk:
                        raise AssertionError("child exited before prompt")
                    prefix.extend(chunk)
                    if len(prefix) > 65536:
                        raise AssertionError("fixture output too large")
            action()
        out, err = child.communicate(input=choice, timeout=5)
        if len(prefix) + len(out) + len(err) > 65536:
            raise AssertionError("fixture output too large")
        return child.returncode, bytes(prefix) + out, err
    finally:
        if child.poll() is None:
            os.killpg(child.pid, signal.SIGKILL)
            child.wait(timeout=2)
        for stream in (child.stdin, child.stdout, child.stderr):
            if stream is not None and not stream.closed:
                stream.close()


def main():
    exe, mock, parent = map(Path, sys.argv[1:])
    if os.geteuid() == 0:
        raise SystemExit("Run as the unprivileged reference user")
    with tempfile.TemporaryDirectory(prefix="m6-launch-", dir=parent) as tmp:
        root = Path(tmp)
        home = root / "home"
        home.mkdir(mode=0o700)
        local = home / ".local"
        local.mkdir(mode=0o700)
        alias_dir = local / "bin"
        alias_dir.mkdir(mode=0o700)
        native_dir = local / "zed.app/bin"
        native_dir.mkdir(parents=True, mode=0o700)
        target = native_dir / "zed"
        alias = alias_dir / "zed"
        shutil.copyfile(mock, target)
        target.chmod(0o700)
        alias.symlink_to(target)
        workspace = home / "DevStudio/Projects/OpenSource"
        workspace.mkdir(parents=True)
        project = workspace / os.fsdecode(b"-raw project;$(touch injected)-\xff\n")
        project.mkdir()
        (workspace / "Fail").mkdir()
        (workspace / "Signal").mkdir()
        cwd = root / "cwd"
        cwd.mkdir()
        hostile = root / "hostile"
        hostile.mkdir()
        fake = hostile / "zed"
        fake.write_text('#!/bin/sh\n: > "$HOME/hostile-invoked"\nexit 99\n')
        fake.chmod(0o700)
        marker = home / "m6-launch.log"
        allowed = os.pathsep.join(map(str, (hostile, alias_dir, native_dir)))

        def run(choice=b"1\n", path=allowed, action=None):
            marker.unlink(missing_ok=True)
            return invoke(exe, home, path, cwd, choice, action)

        def record(expected):
            fields = marker.read_bytes().split(b"\0")
            return fields == [os.fsencode(target), b"--new", os.fsencode(expected), b"/",
                              os.fsencode(home), b"/usr/bin:/bin", b":77", b"mock-wayland",
                              os.fsencode(home), b"unix:path=/nonexistent-m6-bus",
                              b"<unset>", b"<unset>", b"<unset>", b"<unset>", b""]

        rc, _, err = run()
        check("ELF mock exact lossless argv, cwd, filtered environment and fd contract",
              rc == 0 and not err and record(project))
        rc, _, err = run(path=str(native_dir))
        check("direct supported installation works", rc == 0 and not err and record(project))
        rc, _, err = run(b"2\n")
        check("nonzero launcher exit is failure, no retry", rc == 1 and err == FAILED and record(workspace / "Fail"))
        rc, _, err = run(b"3\n")
        check("signaled launcher is failure, no retry", rc == 1 and err == FAILED and record(workspace / "Signal"))
        rc, _, err = run(b"0\n")
        check("exit performs no launch", rc == 0 and not err and not marker.exists())
        rc, _, err = run(b"")
        check("EOF performs no launch", rc == 0 and not err and not marker.exists())
        rc, _, err = run(path=str(hostile))
        check("unknown PATH never executed", rc == 127 and err == MISSING and not marker.exists())
        alias.unlink()
        rc, _, err = run()
        check("missing eligible alias can use direct reference target", rc == 0 and not err and record(project))
        alias.symlink_to(hostile / "zed")
        rc, _, err = run()
        check("invalid alias never falls through", rc == 1 and err == UNSAFE and not marker.exists())
        alias.unlink()
        alias.symlink_to(target)
        target.chmod(0o777)
        rc, _, err = run()
        check("writable executable rejected", rc == 1 and err == UNSAFE and not marker.exists())
        target.chmod(0o700)
        saved = workspace / ".saved"
        def replace_project():
            project.rename(saved)
            project.mkdir()
        rc, _, err = run(action=replace_project)
        check("project replacement after prompt rejected", rc == 1 and err == PROJECT and not marker.exists())
        project.rmdir()
        saved.rename(project)
        def link_project():
            project.rename(saved)
            project.symlink_to(workspace / "Fail")
        rc, _, err = run(action=link_project)
        check("project symlink replacement after prompt rejected", rc == 1 and err == PROJECT and not marker.exists())
        project.unlink()
        saved.rename(project)
        rc, _, err = run(action=lambda: project.chmod(0o000))
        check("revoked project access after prompt rejected", rc == 1 and err == PROJECT and not marker.exists())
        project.chmod(0o700)
        # Shape passes the passive header check but kernel execution must fail.
        header = bytearray(64)
        header[:7] = b"\x7fELF\x02\x01\x01"
        header[16:18] = (2).to_bytes(2, "little")
        header[18:20] = (62).to_bytes(2, "little")
        header[20:24] = (1).to_bytes(4, "little")
        header[52:54] = (64).to_bytes(2, "little")
        target.write_bytes(header)
        rc, _, err = run()
        check("kernel execution failure is controlled", rc == 1 and err == FAILED and not marker.exists())
        check("no hostile editor or shell side effect", not (home / "hostile-invoked").exists()
              and not (cwd / "injected").exists() and not (root / "injected").exists())
    print(f"RESULT: {PASSED} isolated M6 launch checks passed, 0 failed", flush=True)


if __name__ == "__main__":
    main()
