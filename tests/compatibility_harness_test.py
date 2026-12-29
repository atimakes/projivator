"""Run faulty candidates in a private directory. Only the exact fault counts."""
import os
from pathlib import Path
import sys
import tempfile

from compat_support import complete, contract, invoke, objectives, require
from compatibility import compare


def diagnostic_controls():
    bash = (127, b"menu", b"Zed not found. Make sure zed is on PATH.\n")
    rust = (127, b"menu", b"Zed not found. Make sure a supported Zed installation is on PATH.\n")
    none = (False, False)
    require(compare(74, bash, rust, launches=none)[0] == "APPROVED_DEVIATION",
            "approved diagnostic rejected")
    for number, (case_id, left, right, calls, reason) in enumerate([
        (74, bash, (*rust[:2], rust[2] + b"extra"), none, "native wording"),
        (74, (*bash[:2], bash[2].rstrip()), rust, none, "Bash wording"),
        (74, bash, (1, *rust[1:]), none, "native status"),
        (74, (1, *bash[1:]), rust, none, "Bash status"),
        (74, bash, (127, b"menu ", rust[2]), none, "stdout"),
        (74, bash, rust, (True, False), "Bash launch"),
        (74, bash, rust, (False, True), "native launch"),
        (73, bash, rust, none, "wrong objective"),
    ], 11):
        require(compare(case_id, left, right, launches=calls)[0] == "FAIL", reason)
        print(f"PASS NC-{number:02} rejected: {reason}", flush=True)


def main(parent, mock):
    objectives()
    for index, (fault, reason) in enumerate([
        ("pass", "stdout"),
        ("print('ok'); raise SystemExit(7)", "exit status"),
        ("print('ok')", "invocation count"),
        ("duplicate", "invocation count"),
        ("print('HB-001')", "incomplete run"),
        ("print('ok'); print('extra',file=sys.stderr)", "stderr"),
        ("print('x'*200000)", "native CLI output cap exceeded"),
        ("time.sleep(10)", "native CLI exceeded deadline"),
        ("wrong path", "argv"),
        ("if not os.fork(): time.sleep(10)", "descendant kept stream open"),
    ], 1):
        with tempfile.TemporaryDirectory(dir=parent) as tmp:
            home = Path(tmp)
            env = {"HOME": tmp}
            project = home / "Project" if index in (3, 4, 9) else None
            try:
                if index in (4, 9):
                    argument = project if index == 4 else home / "wrong"
                    for attempt in range(2 if index == 4 else 1):
                        rc, _, _ = invoke(mock, home, "", home, environment=env,
                                          args=("--new", argument), data=b"")
                        if rc != (94 if attempt == 1 else 0):
                            raise RuntimeError("mock injection failed")
                    result = (0, b"ok\n", b"")
                else:
                    code = "import os,sys,time\n" + fault
                    result = invoke(sys.executable, home, "", home, environment=env,
                                    args=("-I", "-B", "-c", code), data=b"", cap=4096,
                                    seconds=0.5 if index == 8 else 3)
                if index == 5:
                    complete(result[1].decode().splitlines(), ["HB-001", "HB-002"])
                contract(result, home, project=project, output=b"ok\n")
            except (AssertionError, TimeoutError) as exc:
                if str(exc) != reason:
                    raise
                print(f"PASS NC-{index:02} rejected: {reason}", flush=True)
            else:
                raise RuntimeError(f"false positive NC-{index:02}")
    diagnostic_controls()


if __name__ == "__main__":
    main(*map(Path, sys.argv[1:]))
