"""Host-side snapshot and Bubblewrap supervisor. Trust reviewed runner code only."""
from contextlib import contextmanager, ExitStack
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import selectors
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import threading
import time

ROOT = Path(__file__).resolve().parents[1]
ENV = dict(PATH="/usr/bin:/bin", LC_ALL="C.UTF-8", GIT_OPTIONAL_LOCKS="0",
           GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL="/dev/null",
           GIT_ALLOW_PROTOCOL="", GIT_NO_LAZY_FETCH="1", GIT_NO_REPLACE_OBJECTS="1")
USAGE = "Usage: bash tests/verify.sh [--full | --benchmark | --help]"
NEW = {"tests/verify.sh", "tests/verification.py", "tests/verification_test.py",
       "docs/VERIFICATION.md"}
METADATA = frozenset({".gitattributes", ".github/workflows/qualify-linux.yml"})


FILE_BYTES = 16 << 20
SNAPSHOT_BYTES = 128 << 20
FILE_COUNT = 10_000
GIT_BYTES = 16 << 20
PREP_SECONDS = 120
STAGES = frozenset(b"""preflight versions compiler mock controls historical release mount
rust format clippy shellcheck shfmt gate selftests terminal editor edges differential
core-build core250 core1000 benchmark recovery""".split())


class Blocked(Exception):
    pass


class PreparationTimeout(Blocked):
    pass


def check(ok, reason):
    if not ok:
        raise Blocked(reason)


def profile(args):
    if not args:
        return "default"
    if args in (["--help"], ["-h"]):
        return "help"
    if args in (["--full"], ["--benchmark"]):
        return args[0][2:]
    raise ValueError(USAGE)


def output(*args):
    return bounded_output(args, GIT_BYTES, label=args[0])


@contextmanager
def deadline(seconds, error):
    # Standalone, single-threaded Linux entry point. Never borrow a caller's timer.
    check(threading.current_thread() is threading.main_thread() and threading.active_count() == 1,
          "single-threaded verification required")
    alarm = signal.SIGALRM
    check(alarm not in signal.pthread_sigmask(signal.SIG_BLOCK, set())
          and alarm not in signal.sigpending()
          and signal.getitimer(signal.ITIMER_REAL) == (0, 0),
          "unblocked SIGALRM and unused real timer required")
    end = time.monotonic() + seconds

    def expired(*_):
        raise error

    def verify():
        if time.monotonic() >= end:
            expired()

    previous = signal.getsignal(alarm)
    check(previous is not None, "unknown SIGALRM handler")
    try:
        signal.signal(alarm, expired)
        verify()
        signal.setitimer(signal.ITIMER_REAL, max(0.000001, end-time.monotonic()))
        yield verify
        verify()
    finally:
        try:
            signal.setitimer(signal.ITIMER_REAL, 0)
        finally:
            signal.signal(alarm, previous)
    verify()


def preparation():
    return deadline(PREP_SECONDS, PreparationTimeout(
        f"snapshot exceeded {PREP_SECONDS}s, check checkout size and storage"))


@contextmanager
def defer_interrupts():
    # Keep the child's inherited signal mask intact across exec.
    pending = []
    try:
        with ExitStack() as restore:
            for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGALRM):
                handler = signal.getsignal(sig)
                if callable(handler):
                    restore.callback(signal.signal, sig, handler)
                    signal.signal(sig, lambda number, frame: pending.append(number))
            yield
    finally:
        if pending:
            signal.raise_signal(pending[0])


@contextmanager
def owned_process(args, stderr):
    check(signal.getsignal(signal.SIGCHLD) == signal.SIG_DFL, "default SIGCHLD required")
    child = None
    try:
        with defer_interrupts():
            child = subprocess.Popen(args, env=ENV, stdin=subprocess.DEVNULL,
                                     stdout=subprocess.PIPE, stderr=stderr, start_new_session=True)
        yield child
    finally:
        if child is not None:
            with defer_interrupts(), child.stdout:
                # WNOWAIT keeps the session leader's PID reserved until group cleanup.
                try:
                    os.waitid(os.P_PID, child.pid, os.WEXITED | os.WNOHANG | os.WNOWAIT)
                except ChildProcessError:
                    raise Blocked("lost child ownership") from None
                try:
                    os.killpg(child.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                finally:
                    try:
                        child.wait(timeout=2)
                    except subprocess.TimeoutExpired:
                        raise Blocked("child cleanup timed out") from None


def bounded_output(args, limit, seconds=15, label="Git inventory"):
    end = time.monotonic() + seconds
    data = bytearray()

    def remaining():
        left = end - time.monotonic()
        check(left > 0, f"{label} timed out, check checkout and storage")
        return left

    with owned_process(args, subprocess.DEVNULL) as child:
        with selectors.DefaultSelector() as selector:
            selector.register(child.stdout, selectors.EVENT_READ)
            while True:
                if not selector.select(remaining()):
                    continue
                chunk = os.read(child.stdout.fileno(), min(65536, limit-len(data)+1))
                if not chunk:
                    remaining()
                    break
                data.extend(chunk)
                check(len(data) <= limit, f"{label} exceeds 16 MiB byte limit, reduce checkout")
        while not os.waitid(os.P_PID, child.pid, os.WEXITED | os.WNOHANG | os.WNOWAIT):
            time.sleep(min(0.005, remaining()))
        remaining()
    remaining()
    check(child.returncode == 0, f"{label} failed, check prerequisites and checkout")
    result = bytes(data)
    remaining()
    return result


def git(*args, limit=None):
    return bounded_output(["git", "-c", "core.fsmonitor=false", *args],
                          GIT_BYTES if limit is None else limit)


def entries(data):
    start = 0
    while start < len(data):
        end = data.find(b"\0", start)
        check(end >= 0, "truncated Git inventory")
        yield data[start:end].decode()
        start = end + 1


def mount(fd):
    for line in Path(f"/proc/self/fdinfo/{fd}").read_text().splitlines():
        if line.startswith("mnt_id:"):
            return int(line.split()[1])
    raise Blocked("Linux mount IDs required")


def read_source(name, remaining=None):
    parts = name.split("/")
    check(all(p not in ("", ".", "..", ".git", ".cargo") and p.isprintable()
              for p in parts), "unsafe source path")
    directory = os.O_DIRECTORY | os.O_NOFOLLOW
    fd = os.open(".", directory)
    try:
        base = mount(fd)
        for i, part in enumerate(parts):
            last = i == len(parts)-1
            child = os.open(part, os.O_PATH | os.O_NOFOLLOW if last else directory, dir_fd=fd)
            os.close(fd)
            fd = child
            check(mount(fd) == base, "source crosses a mount")
        info = os.fstat(fd)
        check(stat.S_ISREG(info.st_mode) and info.st_nlink == 1,
              "expected regular source without links")
        if name in METADATA:
            check(not info.st_mode & 0o111, "executable repository metadata")
        check(info.st_size <= FILE_BYTES, "source file too large, reduce to 16 MiB")
        check(remaining is None or info.st_size <= remaining,
              "snapshot too large, reduce source to 128 MiB")
        with open(f"/proc/self/fd/{fd}", "rb") as stream:
            data = stream.read(info.st_size+1)
        check(len(data) == info.st_size, "source changed size")
        return data, "100755" if info.st_mode & stat.S_IXUSR else "100644"
    finally:
        os.close(fd)


def check_mounts():
    # Keep Git untracked-file discovery away from nested mounts too.
    prefix = os.fsencode(Path.cwd()) + b"/"
    for line in Path("/proc/self/mountinfo").read_bytes().splitlines():
        target = re.sub(rb"\\([0-7]{3})", lambda m: bytes([int(m[1], 8)]), line.split()[4])
        if target.startswith(prefix):
            check(target[len(prefix):].split(b"/")[0] in {b".git", b".agents", b".codex", b".aws"},
                  "nested checkout mount unsupported")


def inventory(dest=None):
    check_mounts()
    budget = GIT_BYTES

    def collect(*args):
        nonlocal budget
        data = git(*args, limit=budget)
        budget -= len(data)
        return data

    revision = collect("rev-parse", "--verify", "HEAD").decode().strip()
    tree = {}
    for entry in entries(collect("ls-tree", "-rz", "HEAD")):
        meta, name = entry.split("\t", 1)
        mode, _, oid = meta.split()
        tree[name] = mode, oid
        check(len(tree) <= FILE_COUNT, "reduce checkout to 10000 files")
    index = collect("ls-files", "-vz", "--stage")
    names = set()
    for entry in entries(index):
        meta, name = entry.split("\t", 1)
        flag, mode, _, stage = meta.split()
        check(flag == "H" and stage == "0" and mode in ("100644", "100755"),
              "unsupported index flags, conflict or file type")
        if name in METADATA:
            check(name in tree and tree[name][0] == mode == "100644",
                  "repository metadata requires HEAD and index mode 100644")
        names.add(name)
        check(len(names) <= FILE_COUNT, "reduce selection to 10000 files")
    check(tree.keys() <= names, "staged deletions or renames unsupported")
    # ls-files can report intent-to-add as a normal stage-zero empty blob.
    if METADATA & names:
        check(not collect("diff-index", "--cached", "--ita-invisible-in-index",
                          "--no-renames", "--diff-filter=D", "--name-only", "-z",
                          "HEAD", "--", *sorted(METADATA)),
              "intent-to-add repository metadata unsupported")
    extras = set()
    for name in entries(collect("ls-files", "--others", "--exclude-standard", "-z",
                                "--exclude=/.agents/", "--exclude=/.codex/", "--exclude=/.aws/")):
        check(name in NEW, "unexpected untracked files, review selection in docs/VERIFICATION.md")
        extras.add(name)
        check(len(names)+len(extras) <= FILE_COUNT, "reduce selection to 10000 files")
    dirty = bool(extras or collect("diff-index", "--cached", "--name-only", "-z", "HEAD"))
    remaining = SNAPSHOT_BYTES
    files = {}
    metadata = {}
    for name in sorted(names | extras):
        allowed = (name in {"Cargo.lock", "Cargo.toml", "VERSION", "bin/projivator",
                            ".githooks/pre-commit", ".githooks/pre-push",
                            "tools/publication_policy.json", "tools/publication_gate.py"}
                   or (name.startswith(("src/", "examples/", "tests/"))
                       and Path(name).suffix in {".rs", ".sh", ".py", ".c", ".csv"})
                   or (name.startswith(("assets/icons/", "assets/branding/"))
                       and Path(name).suffix in {".png", ".svg", ".txt", ".json"}))
        if name not in METADATA:
            check(not any(p.startswith(".") or p.lower().startswith(("private", "backup"))
                          for p in name.split("/") if p not in (".githooks", ".gitignore")),
                  "hidden or private path unsupported")
            check(name in tree or name in NEW or allowed, "unsupported new index path")
            check(allowed or name.endswith(".md") or name in {".gitignore", "LICENSE"},
                  "unexpected tracked input")
        data, mode = read_source(name, remaining)
        remaining -= len(data)
        blob = hashlib.new("sha1" if len(revision) == 40 else "sha256",
                           f"blob {len(data)}\0".encode()+data).hexdigest()
        dirty |= tree.get(name) != (mode, blob)
        if name in METADATA:
            metadata[name] = [mode, hashlib.sha256(data).hexdigest()]
        elif allowed:
            files[name] = [mode, hashlib.sha256(data).hexdigest()]
            if dest:
                path = dest/name
                path.parent.mkdir(parents=True, exist_ok=True)
                with path.open("xb") as stream:
                    stream.write(data)
                path.chmod(0o755 if mode == "100755" else 0o644)
                with path.open("rb") as copy:
                    check(copy.read(len(data)+1) == data, "snapshot copy failed")
    return dict(revision=revision, dirty=dirty, files=files, metadata=metadata,
                index_sha256=hashlib.sha256(index).hexdigest())


def snapshot(dest):
    first = inventory(dest)
    check(first == inventory(), "source or index changed during capture")
    return first


def tools():
    check(platform.system() == "Linux" and platform.machine() == "x86_64" and os.geteuid(),
          "unprivileged Linux x86_64 required")
    for tool in ("git", "findmnt", "bwrap"):
        check(shutil.which(tool, path=ENV["PATH"]), f"missing {tool}")
    # Fail before toolchain discovery on hosts denying unprivileged namespaces.
    try:
        output("bwrap", "--unshare-all", "--die-with-parent", "--ro-bind", "/usr", "/usr",
               "--symlink", "usr/lib", "/lib", "--symlink", "usr/lib64", "/lib64",
               "/usr/bin/true")
    except PreparationTimeout:
        raise
    except Blocked:
        raise Blocked("Bubblewrap cannot create unprivileged namespaces or mount system tools")
    rust = Path.home()/".rustup/toolchains/stable-x86_64-unknown-linux-gnu"
    if rust.is_dir():
        check(rust.resolve() == rust and rust.stat().st_uid == os.getuid()
              and not rust.stat().st_mode & 0o002, "unsafe stable toolchain directory")
        for tool in ("cargo", "rustc"):
            path = rust/"bin"/tool
            check(path.is_file() and path.resolve() == path and path.stat().st_uid == os.getuid()
                  and os.access(path, os.X_OK), f"missing or unsafe stable {tool}")
        return rust
    check(Path("/usr/bin/rustc").is_file(), "stable rustup or system Rust required")
    return None


def sandbox(root, rust, selected):
    for name in ("usr", "rust", "proc", "dev", "tmp", "fixture/test", "work/target", "results"):
        (root/name).mkdir(parents=True)
    args = ["bwrap", "--unshare-all", "--die-with-parent", "--new-session", "--cap-drop", "ALL",
            "--bind", root, "/", "--ro-bind", "/usr", "/usr"]
    if rust:
        args += ["--ro-bind", rust, "/rust"]
    args += ["--symlink", "usr/bin", "/bin", "--symlink", "usr/lib", "/lib",
             "--symlink", "usr/lib64", "/lib64", "--dir", "/etc", "--dir", "/etc/alternatives",
             "--symlink", "/usr/bin/gcc", "/etc/alternatives/cc", "--proc", "/proc",
             "--dev", "/dev", "--size", "67108864", "--tmpfs", "/tmp", "--chdir", "/work",
             "--clearenv"]
    env = dict(HOME="/fixture/test", PATH=("/rust/bin:" if rust else "")+ENV["PATH"],
               LC_ALL="C.UTF-8", SHELL="/bin/bash", TMPDIR="/tmp",
               CARGO_HOME="/fixture/test/cargo", CARGO_NET_OFFLINE="true",
               PYTHONDONTWRITEBYTECODE="1", PYTHONUNBUFFERED="1")
    for ns in ("pid", "net", "mnt"):
        env[f"M7_HOST_{ns.upper()}_NS"] = os.readlink(f"/proc/self/ns/{ns}")
    for key, value in env.items():
        args += ["--setenv", key, value]
    return args + ["/usr/bin/python3", "-Bs", "tests/m7_campaign.py", selected]


def supervise(args, log, seconds=1800):
    with deadline(seconds, TimeoutError("campaign deadline")) as verify:
        with owned_process(args, subprocess.STDOUT) as child:
            for line in child.stdout:
                log.write(line)
                log.flush()
                event = re.fullmatch(rb"STAGE ([a-z0-9-]+) (START|PASS|FAIL|BLOCKED)\n", line)
                if event and event[1] in STAGES:
                    print(line.decode().strip(), flush=True)
            verify()
            os.waitid(os.P_PID, child.pid, os.WEXITED | os.WNOWAIT)
            verify()
    verify()
    return child.returncode


@contextmanager
def workspace(base):
    temporary = None
    try:
        with defer_interrupts():
            temporary = tempfile.TemporaryDirectory(dir=base)
        yield Path(temporary.name)
    finally:
        if temporary is not None:
            with defer_interrupts():
                temporary.cleanup()


def execute(selected, out, timer):
    rust = tools()
    base = out
    if output("findmnt", "-no", "FSTYPE", "-T", base).strip() != b"ext4":
        base = Path("/tmp")
        check(output("findmnt", "-no", "FSTYPE", "-T", base).strip() == b"ext4"
              and base.stat().st_mode & stat.S_ISVTX, "ext4 workspace or sticky ext4 /tmp required")
    with workspace(base) as root:
        args = sandbox(root, rust, selected)
        source = snapshot(root/"work")
        (out/"source.json").write_text(json.dumps(source, indent=2))
        with (out/"host").open("wb") as stream:
            stream.write(time.strftime("%Y-%m-%dT%H:%M:%SZ\n", time.gmtime()).encode())
            for command in (("git", "--version"), ("bwrap", "--version"), ("uname", "-srm"),
                            ("findmnt", "-no", "ID,FSTYPE", "-T", root), ("nproc",)):
                stream.write(output(*command))
            for file, prefix in (("cpuinfo", "model name"), ("meminfo", "MemTotal"),
                                 ("self/status", "Cpus_allowed_list"), ("loadavg", "")):
                stream.write(next((s for s in Path("/proc", file).read_bytes().splitlines(True)
                                   if s.startswith(prefix.encode())), b"unavailable\n"))
        timer.close()
        try:
            with (out/"campaign.log").open("wb") as log:
                rc = supervise(args, log)
        finally:
            results = root/"results"
            check(stat.S_ISDIR(results.lstat().st_mode), "invalid results directory")
            shutil.move(results, out/"results")
        (out/"campaign.exit").write_text(str(rc)+"\n")
        check((out/"results/stages.csv").is_file(), "namespace startup failed, inspect campaign.log")
        check(rc != 2, "isolated prerequisite failed, inspect campaign.log")
        if rc or not (out/"results/complete").is_file():
            raise RuntimeError("required stage failed")
        with preparation():
            check(source == inventory(), "source changed during run")


def main(args, probe=False):
    os.umask(0o077)
    try:
        selected = "probe" if probe else profile(args)
    except ValueError:
        print(USAGE, file=sys.stderr)
        return 1
    if selected == "help":
        print(USAGE)
        return 0
    start = time.monotonic()
    out = None
    try:
        with ExitStack() as timer:
            timer.enter_context(preparation())
            os.chdir(ROOT)
            check(os.geteuid(), "run as an unprivileged user")
            check(Path(git("rev-parse", "--show-toplevel").decode().rstrip("\n")) == ROOT,
                  "expected Git checkout")
            check_mounts()
            base = ROOT/"verification-output"
            base.mkdir(mode=0o700, exist_ok=True)
            info = base.lstat()
            check(stat.S_ISDIR(info.st_mode) and info.st_uid == os.getuid()
                  and not info.st_mode & 0o077, "private verification-output directory required")
            check(git("check-ignore", "verification-output/probe")
                  and not git("ls-files", "--", "verification-output"), "ignored evidence required")
            out = Path(tempfile.mkdtemp(prefix=selected+"-", dir=base))
            print(selected, "local evidence", out.relative_to(ROOT), flush=True)
            execute(selected, out, timer)
        rc, reason = 0, "required checks complete"
    except Blocked as error:
        rc, reason = 2, str(error)
    except TimeoutError:
        rc, reason = 1, "campaign deadline exceeded"
    except RuntimeError as error:
        rc, reason = 1, str(error)
    except OSError as error:
        rc, reason = 2, error.strerror or "filesystem or execution error"
    except KeyboardInterrupt:
        rc, reason = 1, "interrupted"
    except Exception as error:
        rc, reason = 1, type(error).__name__
    status = ("PASS", "FAIL", "BLOCKED")[rc]
    if out:
        try:
            (out/"summary.json").write_text(json.dumps(dict(profile=selected, status=status,
                exit=rc, reason=reason, seconds=time.monotonic()-start), indent=2))
        except OSError:
            print("BLOCKED: cannot write summary")
            return 2
    print(status, reason)
    return rc


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    sys.exit(main(sys.argv[1:]))
