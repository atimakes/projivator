"""Public profiles inside the verified Bubblewrap namespace."""
import csv
import hashlib
import os
import subprocess
from pathlib import Path
import pty
import shutil
import sys
import time
from collections import Counter

from compat_support import complete, invoke, objectives, require

ROOT = Path("/work")
OUT = Path("/results")


def stages(profile):
    require(profile in ("probe", "default", "full", "benchmark"), "profile")
    names = "preflight versions".split()
    if profile == "probe":
        return names
    names += ["compiler"]
    if profile != "default":
        names += ["mock", "controls"]
    names += ["historical", "release", "mount"]
    if profile != "benchmark":
        names += "rust format clippy shellcheck shfmt gate selftests".split()
    if profile != "default":
        names += ["terminal"]
    if profile == "full":
        names += ["editor", "edges", "differential"]
    if profile == "benchmark":
        names += ["core-build", "core250", "core1000", "benchmark"]
    return names + ["recovery"]


states = {}
observed = []


def record(name, state):
    observed.append((name, state))
    print("STAGE", name, state, flush=True)
    if state == "START":
        return
    states[name] = state
    with (OUT/"stages.csv").open("w") as stream:
        writer = csv.writer(stream)
        writer.writerow(("stage", "status"))
        writer.writerows(states.items())


def prerequisites(profile):
    require(os.geteuid() != 0 and Path.cwd() == ROOT, "unprivileged isolated cwd")
    require(os.environ["HOME"] == "/fixture/test", "private HOME")
    require(os.readlink("/proc/self/ns/pid") != os.environ["M7_HOST_PID_NS"], "PID namespace")
    require(os.readlink("/proc/self/ns/net") != os.environ["M7_HOST_NET_NS"], "network namespace")
    require(os.readlink("/proc/self/ns/mnt") != os.environ["M7_HOST_MNT_NS"], "mount namespace")
    mounts = {}
    for line in Path("/proc/self/mountinfo").read_text().splitlines():
        fields = line.split()
        mounts[fields[4]] = (fields[0], fields[fields.index("-")+1], fields[5])
    tools = ["/usr"]
    if os.environ["PATH"].startswith("/rust/bin:"):
        tools.append("/rust")
    for name in ("/", "/tmp", "/proc", "/dev", *tools):
        print(name, mounts[name])
    require(mounts["/"][1] == "ext4" and mounts["/tmp"][1] == "tmpfs"
            and mounts["/proc"][1] == "proc", "isolated mounts")
    for name in tools:
        require("ro" in mounts[name][2].split(","), "read-only tools")
    for path in (ROOT, ROOT/"target", OUT, Path("/fixture/test")):
        fd = os.open(path, os.O_DIRECTORY)
        try:
            meta = Path(f"/proc/self/fdinfo/{fd}").read_text().splitlines()
            require(f"mnt_id:\t{mounts['/'][0]}" in meta, "workspace mount transition")
        finally:
            os.close(fd)
    for ns in ("mnt", "pid", "net"):
        print(ns, "host", os.environ[f"M7_HOST_{ns.upper()}_NS"], "private",
              os.readlink(f"/proc/self/ns/{ns}"))
    if profile == "benchmark":
        require(os.access("/usr/bin/time", os.X_OK), "GNU Time required")
    for fd in pty.openpty():
        os.close(fd)
    required = "git sort diff find wc uname date sha256sum cut dirname basename cargo rustc".split()
    if profile != "benchmark":
        required += "shfmt shellcheck cargo-clippy clippy-driver rustfmt rustdoc".split()
    for tool in required + ("bash cat chmod cmp cp env grep head ln mkdir mkfifo mktemp mv readlink rm "
                 "rmdir script sed sleep stty tail timeout touch tr unlink gcc cc ld as python3 "
                 "id stat").split():
        path = shutil.which(tool)
        require(path and path.startswith(("/usr/bin/", "/rust/bin/")), f"tool {tool}")
    require(not shutil.which("zed"), "real editor in PATH")
    require(os.sysconf("SC_OPEN_MAX") > 300, "high FD probe")
    require(not list(ROOT.rglob(".cargo")) and not (ROOT/"build.rs").exists(), "build configuration")
    require(Path("Cargo.lock").read_text().count("[[package]]") == 1, "unexpected dependency")


def run(name, cmd, seconds=120, validate=None):
    """Stop the namespace on infrastructure errors or mandatory safety failures."""
    if name not in states:
        require(name in stages("full") or name in stages("benchmark"), "unknown stage")
        return
    record(name, "START")
    started = time.monotonic()
    try:
        timing = {}
        rc, out, err = invoke(shutil.which(cmd[0]), Path("/fixture/test"), "", ROOT,
                              environment=dict(os.environ), args=cmd[1:], seconds=seconds,
                              data=b"", cap=8*1024*1024, timing=timing)
        (OUT/f"{name}.out").write_bytes(out)
        (OUT/f"{name}.err").write_bytes(err)
        (OUT/f"{name}.meta").write_text(f"{cmd!r}\nexit={rc}\n{timing}\n")
        if time.monotonic() >= started + seconds:
            raise TimeoutError(f"{name} deadline exceeded")
        require(rc == 0, f"{name} exited {rc}")
        if validate:
            validate(out, err)
            if time.monotonic() >= started + seconds:
                raise TimeoutError(f"{name} validation deadline exceeded")
        record(name, "PASS")
    except BaseException as error:
        with (OUT/f"{name}.meta").open("a") as stream:
            stream.write(f"aborted after {time.monotonic()-started}s (limit {seconds}s)\n")
        timed_out = isinstance(error, (TimeoutError, subprocess.TimeoutExpired))
        record(name, "BLOCKED" if not timed_out and name == "versions" else "FAIL")
        raise


def historical(out, err):
    lines = out.decode().splitlines()
    require(not err and lines[-1] == "159 passed, 0 failed, 0 skipped", "historical summary")
    complete(lines[:-1], ["PASS  " + row["objective"] for row in objectives()])


def core(out, err, projects):
    rows = csv.reader(out.decode().splitlines(), strict=True)
    require(not err and next(rows, None) == ["projects", "iteration", "elapsed_ns"],
            "core stderr or schema")
    for iteration in range(1, 51):
        row = next(rows, [])
        require(len(row) == 3 and row[:2] == [str(projects), str(iteration)],
                "core project count or iteration")
        # The benchmark emits positive integer nanoseconds.
        require(row[2].isascii() and row[2].isdecimal() and int(row[2]) > 0,
                "core elapsed_ns")
    require(next(rows, None) is None, "extra core samples")


def differential(_out, err):
    with (OUT/"deviations.csv").open() as stream:
        rows = list(csv.DictReader(stream))
    complete([row["id"] for row in rows], [r["id"] for r in objectives()])
    deviations = {row["id"] for row in rows if row["status"] == "APPROVED_DEVIATION"}
    require(not err and deviations == {"HB-016", "HB-074", "HB-076", "HB-077", "HB-078", "HB-159"}
            and Counter(r["status"] for r in rows) == {"PASS": 153, "APPROVED_DEVIATION": 6},
            "unexpected differential accounting")


def measurements(_out, err):
    from compatibility_benchmark import check_calibration

    require(not err, "unexpected benchmark diagnostic")
    with (OUT/"rss-calibration.csv").open() as stream:
        check_calibration(list(csv.DictReader(stream)))
    workloads = ("help", "version", "empty", "menu250", "prompt250", "menu1000")
    for filename, metric, samples in (("samples.csv", "elapsed_ns", range(-5, 30)),
                                       ("memory.csv", "peak_kib", range(5))):
        with (OUT/filename).open() as stream:
            reader = csv.DictReader(stream)
            complete(reader.fieldnames, ("workload", "candidate", "sample", "order", metric))
            rows = list(reader)
        expected = [(workload, i, candidate, order)
                    for workload in workloads for i in samples
                    for order, candidate in enumerate(("rust", "bash") if i % 2 else ("bash", "rust"))]
        if metric == "peak_kib":
            expected.extend((name, i, "rust", 0) for name in ("core250", "core1000") for i in range(5))
            require(len({int(r[metric]) for r in rows if r["workload"] in workloads}) > 1,
                    "flat RSS across all CLI workloads")
        complete([(r["workload"], int(r["sample"]), r["candidate"], int(r["order"]))
                  for r in rows], expected)
        require(all(len(r) == 5 and int(r[metric]) > 0 for r in rows), "invalid "+metric)


def campaign(profile):
    os.umask(0o077)
    observed.clear()
    states.clear()
    states.update(dict.fromkeys(stages(profile), "NOT_RUN"))
    started = time.monotonic()
    record("preflight", "START")
    try:
        prerequisites(profile)
    except Exception:
        record("preflight", "BLOCKED")
        raise
    finally:
        (OUT/"preflight.meta").write_text(f"exit={2 if states['preflight'] == 'BLOCKED' else 0} seconds={time.monotonic()-started}\n")
    record("preflight", "PASS")
    versions = ("rustc -vV; cargo -V; gcc --version; ld --version; git --version; "
                "python3 -V; bash --version; env --version; script --version; ")
    if profile == "benchmark":
        versions += "/usr/bin/time --version | grep 'GNU Time'"
    else:
        versions += ("rustfmt -V; clippy-driver -V; cargo-clippy -V; rustdoc -V; "
                     "shfmt --version; shellcheck --version; printf 'true\\n' | shfmt -i 4 -ci")
    run("versions", ["bash", "-e", "-o", "pipefail", "-c", versions])
    if profile == "probe":
        return 0
    require(len(objectives()) == 159, "coverage")
    cargo = ["--offline", "--locked"]
    run("compiler", ["cargo", "metadata", *cargo, "--format-version", "1"])
    run("mock", ["gcc", "-Wall", "-Wextra", "-Werror", "tests/fixtures/zed_mock.c", "-o", "target/zed"])
    parent = str(ROOT/"target")
    mock = parent+"/zed"
    exe = parent+"/release/projivator"
    python = ["python3", "-B", "-s"]
    run("controls", python+["tests/compatibility_harness_test.py", parent, mock],
        validate=lambda out, _: complete([line.split()[1] for line in out.decode().splitlines()],
                                         [f"NC-{i:02}" for i in range(1, 19)]))
    run("historical", ["bash", "-c", "ulimit -f 2048 && exec tests/test-projivator.sh"], validate=historical)
    run("release", ["cargo", "build", *cargo, "--release"])
    with (OUT/"binaries.sha256").open("w") as hashes:
        for path in ([exe, mock] if "mock" in states else [exe]):
            hashes.write(f"{hashlib.sha256(Path(path).read_bytes()).hexdigest()}  {path}\n")
    run("mount", ["cargo", "test", *cargo, "--test", "workspace_resolution", "--",
                  "--ignored", "--exact", "reference_mount_transition"],
        validate=lambda out, _: require(b"1 passed" in out, "missing mount test"))
    run("rust", ["cargo", "test", *cargo], 240,
        lambda out, _: require(b"alias_permissions_are_checked_again_before_dispatch ... ok" in out,
                               "missing NB-03 test"))
    run("format", ["rustfmt", "--edition", "2024", "--check", "src/main.rs", "src/lib.rs",
                   *map(str, Path("tests").glob("*.rs")), "examples/discovery_benchmark.rs"])
    run("clippy", ["cargo", "clippy", *cargo, "--all-targets", "--", "-D", "warnings"])
    scripts = ["bin/projivator", "tests/test-projivator.sh", "tests/run_m7_verification.sh", "tests/verify.sh"]
    run("shellcheck", ["shellcheck", *scripts])
    run("shfmt", ["shfmt", "-i", "4", "-ci", "-d", *scripts])
    run("gate", ["python3", "-I", "-B", "tests/publication_gate_test.py"], 360,
        validate=lambda _, err: require(b"Ran 63 tests in " in err and err.rstrip().endswith(b"\nOK"),
                                        "expected 63 gate tests without skips"))
    run("selftests", python+["tests/verification_test.py"],
        validate=lambda _, err: require(b"Ran 34 tests in " in err and err.rstrip().endswith(b"\nOK"),
                                        "expected 34 runner tests without skips"))
    run("terminal", python+["tests/terminal_cli.py", exe, str(ROOT/"assets/branding/terminal-banner.txt"), parent],
        validate=lambda out, _: require(b"RESULT: 67 executable/PTY checks passed" in out, "terminal count"))
    run("editor", python+["tests/editor_launch.py", exe, mock, parent],
        validate=lambda out, _: require(b"RESULT: 18 isolated M6 launch checks passed" in out, "editor count"))
    run("edges", python+["tests/compatibility_edges.py", str(OUT)])
    run("differential", python+["tests/compatibility.py", str(OUT)], 360, validate=differential)
    run("core-build", ["cargo", "build", *cargo, "--release", "--example", "discovery_benchmark"])
    for count in ("250", "1000"):
        run("core"+count, [parent+"/release/examples/discovery_benchmark", count],
            validate=lambda out, err, n=count: core(out, err, n))
    run("benchmark", python+["tests/compatibility_benchmark.py", str(OUT)], 240,
        validate=measurements)
    run("recovery", [str(ROOT/"bin/projivator"), "--version"],
        validate=lambda out, err: require(out == Path("VERSION").read_bytes() and not err, "Bash recovery"))
    return int(any(state != "PASS" for state in states.values()))


def campaign_status(profile):
    try:
        status = campaign(profile)
        if not status:
            expected = stages(profile)
            require(observed == [(name, event) for name in expected for event in ("START", "PASS")],
                    "invalid stage sequence")
            require(states == dict.fromkeys(expected, "PASS"), "incomplete campaign")
            with (OUT/"stages.csv").open(newline="") as stream:
                complete(list(csv.reader(stream)), [["stage", "status"]] +
                         [[name, "PASS"] for name in expected])
            for name in states:
                for suffix in (["meta"] if name == "preflight" else ["meta", "out", "err"]):
                    require((OUT/f"{name}.{suffix}").is_file(), "missing stage evidence")
            (OUT/"complete").touch()
        return status
    except Exception:
        import traceback
        traceback.print_exc()
        return 2 if "BLOCKED" in states.values() else 1


if __name__ == "__main__":
    if not os.environ.get("M7_HOST_PID_NS") or Path.cwd() != ROOT:
        sys.exit("Use tests/verify.sh")
    sys.exit(campaign_status(sys.argv[1]))
