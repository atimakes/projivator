"""Private host campaign. Run only inside the verified M7 namespace."""
import csv
import hashlib
import os
from pathlib import Path
import pty
import shutil
import sys
from collections import Counter

from compat_support import complete, invoke, objectives, require

ROOT = Path("/work")
OUT = Path("/results")
STAGES = ("preflight versions compiler mock controls historical debug release rust mount "
          "format clippy shellcheck shfmt terminal editor edges differential "
          "core-build core250 core1000 benchmark recovery").split()
states = dict.fromkeys(STAGES, "NOT_RUN")


def record(name, state):
    states[name] = state
    print(name, state, flush=True)
    with (OUT/"stages.csv").open("w") as stream:
        writer = csv.writer(stream)
        writer.writerow(("stage", "status"))
        writer.writerows(states.items())


def prerequisites():
    require(os.geteuid() != 0 and Path.cwd() == ROOT, "unprivileged isolated cwd")
    require(os.environ["HOME"] == "/home/test", "private HOME")
    require(os.readlink("/proc/self/ns/pid") != os.environ["M7_HOST_PID_NS"], "PID namespace")
    require(os.readlink("/proc/self/ns/net") != os.environ["M7_HOST_NET_NS"], "network namespace")
    require(os.readlink("/proc/self/ns/mnt") != os.environ["M7_HOST_MNT_NS"], "mount namespace")
    mounts = {}
    for line in Path("/proc/self/mountinfo").read_text().splitlines():
        fields = line.split()
        mounts[fields[4]] = (fields[0], fields[fields.index("-")+1], fields[5])
    for name in ("/", "/tmp", "/proc", "/dev", "/usr", "/rust"):
        print(name, mounts[name])
    require(mounts["/"][1] == "ext4" and mounts["/tmp"][1] == "tmpfs"
            and mounts["/proc"][1] == "proc", "isolated mounts")
    for name in ("/usr", "/rust"):
        require("ro" in mounts[name][2].split(","), "read-only tools")
    for path in (ROOT, ROOT/"target", OUT, Path("/home/test")):
        fd = os.open(path, os.O_DIRECTORY)
        try:
            meta = Path(f"/proc/self/fdinfo/{fd}").read_text().splitlines()
            require(f"mnt_id:\t{mounts['/'][0]}" in meta, "workspace mount transition")
        finally:
            os.close(fd)
    for ns in ("mnt", "pid", "net"):
        print(ns, "host", os.environ[f"M7_HOST_{ns.upper()}_NS"], "private",
              os.readlink(f"/proc/self/ns/{ns}"))
    require(os.access("/usr/bin/time", os.X_OK), "GNU Time required")
    for fd in pty.openpty():
        os.close(fd)
    for tool in ("bash cat chmod cmp cp env grep head ln mkdir mkfifo mktemp mv readlink rm "
                 "rmdir script sed sleep stty tail timeout touch tr unlink gcc cc ld as python3 "
                 "shfmt shellcheck cargo cargo-clippy clippy-driver rustc rustfmt rustdoc").split():
        path = shutil.which(tool)
        require(path and path.startswith(("/usr/bin/", "/rust/bin/")), f"tool {tool}")
    require(not shutil.which("zed"), "real editor in PATH")
    require(os.sysconf("SC_OPEN_MAX") > 300, "high FD probe")
    require(not list(ROOT.rglob(".cargo")) and not (ROOT/"build.rs").exists(), "build configuration")
    require(len(objectives()) == 159, "coverage")
    require(Path("Cargo.lock").read_text().count("[[package]]") == 1, "unexpected dependency")


def run(name, cmd, seconds=120, validate=None, optional_failure=False):
    """Stop the namespace on infrastructure errors or mandatory safety failures."""
    try:
        timing = {}
        rc, out, err = invoke(shutil.which(cmd[0]), Path("/home/test"), "", ROOT,
                              environment=dict(os.environ), args=cmd[1:], seconds=seconds,
                              data=b"", cap=8*1024*1024, timing=timing)
        (OUT/f"{name}.out").write_bytes(out)
        (OUT/f"{name}.err").write_bytes(err)
        (OUT/f"{name}.meta").write_text(f"{cmd!r}\nexit={rc}\n{timing}\n")
        if rc:
            record(name, "FAIL" if rc == 1 else "ERROR")
            if optional_failure and rc == 1:
                return
            raise RuntimeError(f"{name} exited {rc}")
        if validate:
            validate(out, err)
        record(name, "PASS")
    except AssertionError:
        record(name, "FAIL")
        raise
    except BaseException:
        if states[name] == "NOT_RUN":
            record(name, "ERROR")
        raise


def historical(out, err):
    lines = out.decode().splitlines()
    require(not err and lines[-1] == "159 passed, 0 failed, 0 skipped", "historical summary")
    complete(lines[:-1], ["PASS  " + row["objective"] for row in objectives()])


def core(out, err):
    rows = list(csv.DictReader(out.decode().splitlines()))
    complete([int(r["iteration"]) for r in rows], range(1, 51))
    require(not err and all(int(r["elapsed_ns"]) > 0 for r in rows), "core samples")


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


def campaign():
    os.umask(0o077)
    try:
        prerequisites()
    except Exception:
        record("preflight", "BLOCKED")
        raise
    record("preflight", "PASS")
    run("versions", ["bash", "-ec", "rustc -vV; cargo -V; rustfmt -V; clippy-driver -V; "
         "gcc --version; ld --version; /usr/bin/time --version; python3 -V; bash --version; shfmt --version; shellcheck --version; "
         "printf 'true\\n' | shfmt -i 4 -ci >/dev/null"],
        validate=lambda out, _: require(b"GNU Time" in out, "unsupported time utility"))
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
    run("debug", ["cargo", "build", *cargo])
    run("release", ["cargo", "build", *cargo, "--release"])
    with (OUT/"binaries.sha256").open("w") as hashes:
        for path in ("target/debug/projivator", exe, mock):
            hashes.write(f"{hashlib.sha256(Path(path).read_bytes()).hexdigest()}  {path}\n")
    run("rust", ["cargo", "test", *cargo], 240,
        lambda out, _: require(b"alias_permissions_are_checked_again_before_dispatch ... ok" in out,
                               "missing NB-03 test"))
    run("mount", ["cargo", "test", *cargo, "--test", "workspace_resolution", "--",
                  "--ignored", "--exact", "reference_mount_transition"],
        validate=lambda out, _: require(b"1 passed" in out, "missing mount test"))
    run("format", ["rustfmt", "--edition", "2024", "--check", "src/main.rs", "src/lib.rs",
                   *map(str, Path("tests").glob("*.rs")), "examples/discovery_benchmark.rs"],
        optional_failure=True)
    run("clippy", ["cargo", "clippy", *cargo, "--all-targets", "--", "-D", "warnings"], optional_failure=True)
    scripts = ["bin/projivator", "tests/test-projivator.sh", "tests/run_m7_verification.sh"]
    run("shellcheck", ["shellcheck", *scripts], optional_failure=True)
    run("shfmt", ["shfmt", "-i", "4", "-ci", "-d", *scripts], optional_failure=True)
    run("terminal", python+["tests/terminal_cli.py", exe, str(ROOT/"assets/branding/terminal-banner.txt"), parent],
        validate=lambda out, _: require(b"RESULT: 67 executable/PTY checks passed" in out, "terminal count"))
    run("editor", python+["tests/editor_launch.py", exe, mock, parent],
        validate=lambda out, _: require(b"RESULT: 18 isolated M6 launch checks passed" in out, "editor count"))
    run("edges", python+["tests/compatibility_edges.py", str(OUT)])
    run("differential", python+["tests/compatibility.py", str(OUT)], 360, validate=differential,
        optional_failure=True)
    run("core-build", ["cargo", "build", *cargo, "--release", "--example", "discovery_benchmark"])
    for count in ("250", "1000"):
        run("core"+count, [parent+"/release/examples/discovery_benchmark", count], validate=core)
    run("benchmark", python+["tests/compatibility_benchmark.py", str(OUT)], 240,
        validate=measurements)
    run("recovery", [str(ROOT/"bin/projivator"), "--version"],
        validate=lambda out, err: require(out == b"0.1.0-dev\n" and not err, "Bash recovery"))
    return int(any(state != "PASS" for state in states.values()))


if __name__ == "__main__":
    if not os.environ.get("M7_HOST_PID_NS") or Path.cwd() != ROOT:
        sys.exit("Use tests/run_m7_verification.sh")
    try:
        sys.exit(campaign())
    except Exception:
        import traceback
        traceback.print_exc()
        sys.exit(2)
