"""Bounded characterization outside the 159 historical assertions."""
import csv
import os
from pathlib import Path
import tempfile

from compatibility import INVALID, VERSION, layout
from compat_support import contract, invoke, menu, require


def characterize(root, out, writer):
    bash, native = layout(root/"app")
    home = root/"home"
    home.mkdir()
    tools = root/"tools"
    tools.mkdir()
    (tools/"readlink").symlink_to("/usr/bin/readlink")
    file = root/"app/VERSION"
    saved = root/"valid"
    saved.write_bytes(VERSION)
    for name in ("multiline", "nul", "symlink", "directory", "oversize", "fifo"):
        file.unlink()
        if name == "fifo":
            os.mkfifo(file)
        elif name == "directory":
            file.mkdir()
        elif name == "symlink":
            file.symlink_to(saved)
        else:
            file.write_bytes({"multiline": VERSION+b"extra\n", "nul": VERSION[:-1]+b"\0\n",
                              "oversize": VERSION+b"0"*(1024*1024)}[name])
        for exe in (bash, native):
            label = "bash" if exe == bash else "rust"
            try:
                result = invoke(exe, home, tools, root, args=("--version",), data=b"",
                                seconds=1 if name == "fifo" else 5)
            except TimeoutError:
                if exe != bash or name != "fifo":
                    raise
                writer.writerow((name, label, "APPROVED_DEVIATION", "blocked read bounded by harness", "M3-03"))
                continue
            rc, stdout, stderr = result
            (out/f"{name}-{label}.out").write_bytes(stdout)
            (out/f"{name}-{label}.err").write_bytes(stderr)
            if exe == native:
                contract(result, home, 1, INVALID, output=b"")
                writer.writerow((name, label, "PASS", rc, "M3-01..04"))
            else:
                require((rc == 0 and stdout == VERSION and not stderr) or
                        (rc == 1 and not stdout and stderr.endswith(INVALID)
                         and b"\x1b" not in stderr),
                        "unexpected historical VERSION behavior")
                writer.writerow((name, label, "APPROVED_DEVIATION" if not rc or stderr != INVALID
                                 else "PASS", rc, "M3-01..04/06"))
        if file.is_dir() and not file.is_symlink():
            file.rmdir()
        else:
            file.unlink()
        file.touch(exist_ok=False)

    file.write_bytes(VERSION)
    project = home/"DevStudio/Projects/OpenSource/Alpha"
    project.mkdir(parents=True)
    (home/"DevStudio/Projects/Private").mkdir()
    (home/"DevStudio/Playground").mkdir()
    for exe in (bash, native):
        label = "bash" if exe == bash else "rust"
        # No editor on PATH. An accepted choice would hit the missing-editor path.
        result = invoke(exe, home, tools, root, data=b"1\0\n0\n")
        rc, stdout, stderr = result
        (out/f"selection-nul-{label}.out").write_bytes(stdout)
        (out/f"selection-nul-{label}.err").write_bytes(stderr)
        menu(stdout, 1)
        if exe == bash and rc == 127:
            contract(result, home, 127, b"Zed not found. Make sure zed is on PATH.\n")
            writer.writerow(("selection-nul", label, "APPROVED_DEVIATION", rc, "M5 ASCII selection"))
        else:
            contract(result, home, 0, b"Invalid selection. Enter a number between 0 and 1.\n")
            require(stdout.count(b"Select a project") == 2, "NUL retry")
            writer.writerow(("selection-nul", label, "PASS", rc, "M5 selection"))


if __name__ == "__main__":
    import sys
    evidence = Path(sys.argv[1])
    with tempfile.TemporaryDirectory(dir=Path.cwd()/"target") as tmp:
        with (evidence/"version-edges.csv").open("x", buffering=1) as stream:
            log = csv.writer(stream)
            log.writerow(("case", "candidate", "status", "exit_or_observation", "decision"))
            characterize(Path(tmp), evidence, log)
