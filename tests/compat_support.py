"""Contract checks shared by the independent comparisons and fault injections."""
import csv
import os
from pathlib import Path

from terminal_cli import invoke, screen


def require(condition, reason):
    if not condition:
        raise AssertionError(reason)


def complete(actual, expected):
    require(list(actual) == list(expected), "incomplete run")


def objectives():
    path = Path(__file__).with_name("compatibility_objectives.csv")
    with path.open() as stream:
        rows = list(csv.DictReader(stream))
    complete((r["id"] for r in rows), (f"HB-{n:03}" for n in range(1, 160)))
    complete((r["case"] for r in rows), (f"D-{n:03}" for n in range(1, 160)))
    lines = path.with_name("test-projivator.sh").read_text().splitlines()
    for row in rows:
        require(lines[int(row["bash_line"]) - 1].strip().startswith("check "), "source line")
    return rows


def contract(result, home, status=0, error=b"", project=None, output=None):
    rc, out, err = result
    require(rc == status, "exit status")
    require(err == error, "stderr")
    require(out == output if output is not None else bool(out), "stdout")
    calls = home / "calls"
    attempts = calls.read_bytes() if calls.exists() else b""
    require(attempts == (b"+" if project else b""), "invocation count")
    log = home / "m6-launch.log"
    require(log.exists() == bool(project), "launch log")
    if project:
        fields = log.read_bytes().split(b"\0")
        require(fields[1:3] == [b"--new", os.fsencode(project)], "argv")
        return fields


def menu(out, count):
    plain = screen(out)
    require(f"Select a project [0-{count}] > ".encode() in plain, "prompt")
    for title in (b"OpenSource", b"Private", b"Playground"):
        require(b"  " + title + b"\n" in plain, "category")
    return plain
