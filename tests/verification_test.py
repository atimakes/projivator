"""Focused runner tests. No real campaign, toolchain or user checkout required."""
import contextlib
import io
import fcntl
import hashlib
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import tempfile
import time
import unittest
from unittest.mock import patch

import m7_campaign as campaign
import verification as host


class Runner(unittest.TestCase):
    def setUp(self):
        for name, value in (("observed", []), ("states", {})):
            isolated = patch.object(campaign, name, value)
            isolated.start()
            self.addCleanup(isolated.stop)
        tmp = tempfile.TemporaryDirectory(prefix="runner test ")
        self.addCleanup(tmp.cleanup)
        capture = contextlib.redirect_stdout(io.StringIO())
        capture.__enter__()
        self.addCleanup(capture.__exit__, None, None, None)
        self.root = Path(tmp.name)
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(self.root)
        Path("src").mkdir()
        Path("src/lib.rs").write_bytes(b"old")
        self.paths = ["src/lib.rs"]
        self.extras = []

    def git(self, *args, limit=None):
        oid = hashlib.sha1(b"blob 3\0old").hexdigest()
        if args[0] == "rev-parse":
            return b"1"*40
        if args[0] == "ls-tree":
            return f"100644 blob {oid}\tsrc/lib.rs\0".encode()
        if args[0] == "ls-files":
            if "--others" in args:
                return "".join(p+"\0" for p in self.extras).encode()
            return "".join(f"H 100644 {oid} 0\t{p}\0" for p in self.paths).encode()
        self.assertEqual(args[0], "diff-index")
        return b""

    def test_cli(self):
        self.assertEqual([host.profile(a) for a in ([], ["--full"], ["--benchmark"])],
                         ["default", "full", "benchmark"])
        folder = self.root/"checkout with spaces/tests"
        folder.mkdir(parents=True)
        for file in ("verification.py", "verify.sh", "run_m7_verification.sh"):
            shutil.copy(host.ROOT/"tests"/file, folder)
        for args in (["--help"], ["-h"], ["--unknown"], ["--full", "--benchmark"],
                     ["--full", "--full"], ["--bench"]):
            result = subprocess.run(["bash", folder/"verify.sh", *args], cwd=self.root,
                                    env=host.ENV, capture_output=True, timeout=5)
            self.assertEqual(result.returncode, int(args[0] not in ("-h", "--help")))
            self.assertIn(b"Usage:", result.stdout+result.stderr)
        (folder/"verification.py").write_text("import sys\nsys.exit(9 if sys.argv[1:]==['--full'] else 8)")
        self.assertEqual(subprocess.call(["bash", folder/"run_m7_verification.sh"],
                                         env=host.ENV, timeout=5), 9)

    def test_matrix(self):
        common = set("preflight versions compiler historical release mount recovery".split())
        qa = set("rust format clippy shellcheck shfmt gate selftests".split())
        interactive = {"mock", "controls", "terminal"}
        self.assertEqual(set(campaign.stages("default")), common | qa)
        self.assertEqual(set(campaign.stages("full")),
                         common | qa | interactive | {"editor", "edges", "differential"})
        self.assertEqual(set(campaign.stages("benchmark")), common | interactive |
                         {"core-build", "core250", "core1000", "benchmark"})
        self.assertEqual(campaign.stages("probe"), ["preflight", "versions"])

    def test_selection(self):
        with patch.object(host, "git", self.git):
            self.assertFalse(host.inventory()["dirty"])
            for name in ("src/.gitattributes", ".github/workflows/other.yml",
                         ".github/workflows/qualify-linux.yaml", ".github/readme.md",
                         "tests/.hidden.py", "src/Private.rs", "tests/backup-old.sh"):
                with self.subTest(path=name), patch.object(self, "paths", self.paths+[name]):
                    with self.assertRaisesRegex(host.Blocked, "hidden or private"):
                        host.inventory()
            Path("src/lib.rs").write_bytes(b"modified")
            self.assertTrue(host.inventory()["dirty"])
            self.paths.append("src/new.rs")
            Path("src/new.rs").write_bytes(b"new")
            Path("target").mkdir()
            Path("target/ignored.rs").write_bytes(b"ignored")
            self.extras.append("tests/verify.sh")
            Path("tests").mkdir()
            script = Path("tests/verify.sh")
            script.write_bytes(b"script")
            script.chmod(0o700)
            dest = Path("copy")
            snap = host.snapshot(dest)
            self.assertEqual(set(snap["files"]), set(self.paths+self.extras))
            self.assertEqual((dest/"src/lib.rs").read_bytes(), b"modified")
            self.assertTrue(os.access(dest/script, os.X_OK))
            self.assertFalse((dest/"target").exists())
            self.extras.append("unrelated")
            with self.assertRaises(host.Blocked):
                host.inventory()

    def test_events(self):
        names = {name.encode() for profile in ("default", "full", "benchmark", "probe")
                 for name in campaign.stages(profile)}
        self.assertEqual(names, host.STAGES)
        good = b"STAGE core-build START\nSTAGE core-build PASS\nSTAGE rust FAIL\nSTAGE versions BLOCKED\n"
        bad = (b"STAGE unknown PASS\nSTAGE core-build DONE\nSTAGE rust PASS extra\n"
               b"STAGE  rust PASS\nSTAGE rust PASS\r\nSTAGE rust PASS\x1b[2J\n"
               b"STAGE core--build PASS\nSTAGE rust PASS")
        log, console = io.BytesIO(), io.StringIO()
        with contextlib.redirect_stdout(console):
            self.assertEqual(host.supervise(["python3", "-c",
                             f"import os; os.write(1, {good+bad!r})"], log), 0)
        self.assertEqual(console.getvalue().encode(), good)
        self.assertEqual(log.getvalue(), good+bad)

    def test_versions_status(self):
        for error, code, status in [(TimeoutError(), 1, "FAIL"),
                                    (subprocess.TimeoutExpired("bash", 1), 1, "FAIL"),
                                    (FileNotFoundError(), 2, "BLOCKED")]:
            def simulate(args, log):
                results = Path(args[args.index("--bind")+1])/"results"
                with patch.object(campaign, "OUT", results), patch.object(campaign, "states", {}), \
                        patch.object(campaign, "prerequisites"), patch.object(
                            campaign, "invoke", side_effect=error), contextlib.redirect_stderr(io.StringIO()):
                    result = campaign.campaign_status("probe")
                    self.assertEqual(campaign.states["versions"], status)
                    self.assertFalse((results/"complete").exists())
                    return result

            with patch.object(host, "ROOT", self.root), patch.object(
                    host, "git", side_effect=[os.fsencode(self.root), b"ignored", b""]), \
                    patch.object(host, "tools", return_value=None), patch.object(
                        host, "output", return_value=b"ext4"), patch.object(
                        host, "snapshot", return_value={}), patch.object(host, "supervise", simulate):
                self.assertEqual(host.main([], probe=True), code)
        summaries = [json.loads(p.read_text())["status"] for p in self.root.rglob("summary.json")]
        self.assertCountEqual(summaries, ["FAIL", "FAIL", "BLOCKED"])

    def test_real_git(self):
        host.git("init", "--quiet", "--template=")
        Path(".gitignore").write_text("/tests/ignored.py\n/copy/\n")
        host.git("add", ".gitignore", "src/lib.rs")
        # Detached tree baseline for read-only tree comparisons without a commit.
        Path(".git/HEAD").write_bytes(host.git("write-tree"))
        self.assertFalse(host.inventory()["dirty"])
        Path("src/lib.rs").write_bytes(b"edited")
        self.assertTrue(host.inventory()["dirty"])
        Path("tests").mkdir()
        Path("tests/ignored.py").write_bytes(b"ignored")
        script = Path("tests/new.sh")
        script.write_bytes(b"new")
        with self.assertRaisesRegex(host.Blocked, "unexpected untracked"):
            host.inventory()
        host.git("add", "--intent-to-add", "--", str(script))
        script.chmod(0o700)
        dest = Path("copy")
        snap = host.snapshot(dest)
        self.assertEqual(set(snap["files"]), {"src/lib.rs", str(script)})
        self.assertFalse((dest/"tests/ignored.py").exists())
        self.assertEqual((dest/"src/lib.rs").read_bytes(), b"edited")
        self.assertFalse(os.access(dest/"src/lib.rs", os.X_OK))
        self.assertEqual((dest/script).read_bytes(), b"new")
        self.assertTrue(os.access(dest/script, os.X_OK))

        # A separate disposable repository keeps the original dirty fixture intact.
        fixture = self.root/"metadata"
        fixture.mkdir()
        os.chdir(fixture)
        self.check_metadata_inventory()

    def check_metadata_inventory(self):
        def baseline():
            Path(".git/HEAD").write_bytes(host.git("write-tree"))

        host.git("init", "--quiet", "--template=")
        attrs = Path(".gitattributes")
        workflow = Path(".github/workflows/qualify-linux.yml")
        workflow.parent.mkdir(parents=True)
        attrs.write_bytes(b"tests/** linguist-detectable=false\n")
        Path(".gitignore").write_text("/copy/\n")
        controls = {".githooks/pre-commit", ".githooks/pre-push",
                    "tools/publication_gate.py", "tools/publication_policy.json"}
        for name in controls | {"src/lib.rs"}:
            path = Path(name)
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(b"fixture")
        host.git("add", ".gitignore", ".githooks", "tools", "src", str(attrs))
        baseline()
        initial = host.inventory()
        self.assertFalse(initial["dirty"])
        self.assertEqual(set(initial["metadata"]), {str(attrs)})
        workflow.write_bytes(b"name: fixture\n")
        with self.assertRaisesRegex(host.Blocked, "unexpected untracked"):
            host.inventory()
        host.git("add", str(workflow))
        with self.assertRaisesRegex(host.Blocked, "requires HEAD"):
            host.inventory()
        baseline()
        dest = Path("copy")
        snap = host.snapshot(dest)
        self.assertFalse(snap["dirty"])
        self.assertEqual(snap["metadata"], {
            str(p): ["100644", hashlib.sha256(p.read_bytes()).hexdigest()]
            for p in (attrs, workflow)})
        self.assertEqual(set(snap["files"]), controls | {"src/lib.rs"})
        for name in snap["files"]:
            self.assertEqual((dest/name).read_bytes(), b"fixture")
        for path in (attrs, workflow):
            with self.subTest(metadata=str(path)):
                self.assertFalse((dest/path).exists())
                original = path.read_bytes()
                path.write_bytes(b"# dirty one\n")
                first = host.inventory()
                self.assertTrue(first["dirty"])
                path.write_bytes(b"# dirty two\n")
                second = host.inventory()
                self.assertTrue(second["dirty"])
                self.assertNotEqual(first["metadata"], second["metadata"])
                with patch.object(host, "inventory", side_effect=[first, second]):
                    with self.assertRaisesRegex(host.Blocked, "changed during capture"):
                        host.snapshot(dest)
                path.write_bytes(original)
                for bit in (0o100, 0o010, 0o001):
                    with self.subTest(bit=bit):
                        path.chmod(0o600 | bit)
                        with self.assertRaisesRegex(host.Blocked, "executable repository"):
                            host.inventory()
                path.chmod(0o600)
                host.git("update-index", "--chmod=+x", str(path))
                with self.assertRaisesRegex(host.Blocked, "mode 100644"):
                    host.inventory()
                baseline()
                host.git("update-index", "--chmod=-x", str(path))
                with self.assertRaisesRegex(host.Blocked, "mode 100644"):
                    host.inventory()
                baseline()
                host.git("update-index", "--skip-worktree", str(path))
                with self.assertRaisesRegex(host.Blocked, "index flags"):
                    host.inventory()
                host.git("update-index", "--no-skip-worktree", str(path))
                host.git("update-index", "--force-remove", str(path))
                with self.assertRaisesRegex(host.Blocked, "staged deletions"):
                    host.inventory()
                host.git("add", "--intent-to-add", str(path))
                with self.assertRaisesRegex(host.Blocked, "intent-to-add"):
                    host.inventory()
                host.git("add", str(path))
        self.assertEqual(host.inventory(), snap)
        total = sum(Path(p).stat().st_size for p in
                    [*snap["files"], *snap["metadata"], ".gitignore"])
        for key, limit, reason in (("FILE_BYTES", attrs.stat().st_size-1, "file too large"),
                                   ("SNAPSHOT_BYTES", total-1, "snapshot too large"),
                                   ("FILE_COUNT", len(snap["files"])+2, "10000 files")):
            with self.subTest(limit=key), patch.object(host, key, limit):
                with self.assertRaisesRegex(host.Blocked, reason):
                    host.inventory()

    def test_discovery(self):
        header = b"projects,iteration,elapsed_ns\n"
        rows = [f"250,{i},12\n".encode() for i in range(1, 51)]
        valid = header+b"".join(rows)
        campaign.core(valid, b"", 250)
        with self.assertRaises(AssertionError):
            campaign.core(valid, b"warning", 250)
        with self.assertRaises(AssertionError):
            campaign.core(valid, b"", 1000)
        invalid = [valid.replace(b"projects", b"count"), valid+rows[-1],
                   valid[:-len(rows[-1])], valid.replace(rows[-1], rows[0]),
                   valid.replace(rows[-1], b"1000,50,12\n")]
        for value in ("0", "-1", "NaN", "inf", "1.5", "", "1,2"):
            invalid.append(valid.replace(rows[-1], f"250,50,{value}\n".encode()))
        for data in invalid:
            with self.assertRaises(AssertionError):
                campaign.core(data, b"", 250)

    def test_source_limits(self):
        self.paths.append("src/b.rs")
        Path("src/b.rs").write_bytes(b"abc")
        with patch.object(host, "git", self.git), patch.object(host, "FILE_BYTES", 3), \
                patch.object(host, "FILE_COUNT", 2), patch.object(host, "SNAPSHOT_BYTES", 6):
            host.snapshot(Path("copy"))
            for key, limit in [("FILE_BYTES", 2), ("FILE_COUNT", 1), ("SNAPSHOT_BYTES", 5)]:
                with patch.object(host, key, limit), self.assertRaises(host.Blocked):
                    host.inventory()
            self.extras.append("tests/verify.sh")
            with self.assertRaisesRegex(host.Blocked, "selection"):
                host.inventory()

    def test_git_budget(self):
        def limited(*args, limit):
            data = self.git(*args)
            self.assertEqual(limit, remaining[0])
            remaining[0] -= len(data)
            return data

        remaining = [host.GIT_BYTES]
        with patch.object(host, "git", limited):
            host.inventory()
            self.assertLess(remaining[0], host.GIT_BYTES)
        self.assertEqual(host.bounded_output(["printf", "123"], 3), b"123")
        with self.assertRaisesRegex(host.Blocked, "byte limit"):
            host.bounded_output(["yes"], 3)

    def test_late_git_success(self):
        now = [0]
        waitid = os.waitid

        def late(*args):
            result = waitid(*args)
            if result:
                self.assertEqual(result.si_status, 0)
                now[0] = 16
            return result

        with patch.object(host, "time") as clock, patch.object(os, "waitid", late):
            clock.monotonic.side_effect = lambda: now[0]
            with self.assertRaisesRegex(host.Blocked, "timed out"):
                host.bounded_output(["true"], 1)

    def test_late_phases(self):
        with patch.object(host, "time") as clock:
            clock.monotonic.return_value = 0
            with self.assertRaises(host.PreparationTimeout):
                with host.preparation():
                    clock.monotonic.return_value = 121
            clock.monotonic.side_effect = [0, 0, 0, 0, 1801]
            with self.assertRaises(TimeoutError):
                host.supervise(["true"], io.BytesIO())

    def test_blocked_alarm(self):
        old = signal.pthread_sigmask(signal.SIG_BLOCK, {signal.SIGALRM})
        try:
            with self.assertRaisesRegex(host.Blocked, "SIGALRM"):
                with host.preparation():
                    self.fail("entered preparation")
            self.assertIn(signal.SIGALRM, signal.pthread_sigmask(signal.SIG_BLOCK, set()))
        finally:
            signal.pthread_sigmask(signal.SIG_SETMASK, old)

    def test_active_timer(self):
        self.assertEqual(signal.getitimer(signal.ITIMER_REAL), (0, 0))
        signal.setitimer(signal.ITIMER_REAL, 30, 7)
        try:
            with self.assertRaisesRegex(host.Blocked, "timer"):
                host.supervise(["true"], io.BytesIO())
            left, interval = signal.getitimer(signal.ITIMER_REAL)
            self.assertTrue(0 < left < 30)
            self.assertEqual(interval, 7)
        finally:
            signal.setitimer(signal.ITIMER_REAL, 0)

    def test_signal_restoration(self):
        signals = (signal.SIGALRM, signal.SIGINT, signal.SIGTERM)
        handlers = list(map(signal.getsignal, signals))
        mask = signal.pthread_sigmask(signal.SIG_BLOCK, set())
        with self.assertRaises(FileNotFoundError):
            host.supervise(["./absent"], io.BytesIO())
        self.assertEqual(list(map(signal.getsignal, signals)), handlers)
        self.assertEqual(signal.pthread_sigmask(signal.SIG_BLOCK, set()), mask)
        self.assertEqual(signal.getitimer(signal.ITIMER_REAL), (0, 0))

    def test_spawn_failure_interrupt(self):
        previous = signal.signal(signal.SIGTERM, signal.default_int_handler)
        self.addCleanup(signal.signal, signal.SIGTERM, previous)

        def fail(*args, **kwargs):
            signal.raise_signal(signal.SIGTERM)
            raise OSError("registration failed")

        with patch.object(host, "ROOT", self.root), patch.object(
                host, "git", side_effect=[os.fsencode(self.root), b"ignored", b""]), patch.object(
                host, "execute", side_effect=lambda *_: host.bounded_output(["true"], 1)), patch.object(
                subprocess, "Popen", fail):
            self.assertEqual(host.main([]), 1)
        summary = json.loads(next(self.root.rglob("summary.json")).read_text())
        self.assertEqual((summary["status"], summary["reason"]), ("FAIL", "interrupted"))

    def test_exceptional_deferral(self):
        signals = (signal.SIGINT, signal.SIGTERM, signal.SIGALRM)
        previous = signal.signal(signal.SIGTERM, signal.default_int_handler)
        self.addCleanup(signal.signal, signal.SIGTERM, previous)
        handlers = list(map(signal.getsignal, signals))
        error = OSError("registration failed")
        with self.assertRaises(KeyboardInterrupt) as caught:
            with host.defer_interrupts():
                with host.defer_interrupts():
                    signal.raise_signal(signal.SIGTERM)
                    raise error
        self.assertIs(caught.exception.__context__, error)
        self.assertEqual(list(map(signal.getsignal, signals)), handlers)

    def test_spawn_interrupt(self):
        previous = signal.signal(signal.SIGINT, signal.default_int_handler)
        self.addCleanup(signal.signal, signal.SIGINT, previous)
        launch = subprocess.Popen
        children = []

        def interrupt(*args, **kwargs):
            children.append(launch(*args, **kwargs))
            signal.raise_signal(signal.SIGINT)
            return children[-1]

        with patch.object(subprocess, "Popen", interrupt):
            for operation in (lambda: host.bounded_output(["sleep", "3"], 1),
                              lambda: host.supervise(["sleep", "3"], io.BytesIO())):
                with self.assertRaises(KeyboardInterrupt):
                    operation()
                self.assertEqual(children[-1].returncode, -signal.SIGKILL)
                self.assertTrue(children[-1].stdout.closed)

    def test_log_failure(self):
        log = io.BytesIO()
        with patch.object(log, "flush", side_effect=OSError("storage")), self.assertRaisesRegex(
                OSError, "storage"):
            host.supervise(["sh", "-c", "echo $$; exec sleep 3"], log)
        with self.assertRaises(ProcessLookupError):
            os.kill(int(log.getvalue()), 0)

    def test_complete_sequence(self):
        original = campaign.run

        def simulate(name, cmd, seconds=120, validate=None):
            original(name, ["true"], seconds)

        with patch.object(campaign, "ROOT", self.root), patch.object(campaign, "prerequisites"), \
                patch.object(campaign, "objectives", return_value=range(159)), patch.object(
                    campaign, "invoke", return_value=(0, b"", b"")), patch.object(campaign, "run", simulate):
            for name in ("target/zed", "target/release/projivator"):
                Path(name).parent.mkdir(exist_ok=True)
                Path(name).touch()
            for profile in ("probe", "default", "full", "benchmark"):
                out = self.root/profile
                out.mkdir()
                with self.subTest(profile=profile), patch.object(campaign, "OUT", out):
                    self.assertEqual(campaign.campaign_status(profile), 0)
                    self.assertTrue((out/"complete").exists())

    def reject_sequence(self, names, skip_start=False):
        def simulate(profile):
            campaign.observed.clear()
            campaign.states.update(dict.fromkeys(campaign.stages(profile), "NOT_RUN"))
            for name in names:
                if not skip_start or name != "versions":
                    campaign.record(name, "START")
                for suffix in ("meta", "out", "err"):
                    Path(f"{name}.{suffix}").touch()
                campaign.record(name, "PASS")
            return 0

        with patch.object(campaign, "OUT", self.root), patch.object(
                campaign, "campaign", simulate), patch.object(
                campaign, "states", {}), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(campaign.campaign_status("probe"), 1)
            self.assertFalse(Path("complete").exists())

    def test_reordered(self):
        self.reject_sequence(["versions", "preflight"])

    def test_duplicate(self):
        self.reject_sequence(["preflight", "versions", "versions"])

    def test_invalid_lifecycle(self):
        self.reject_sequence(["preflight", "versions"], skip_start=True)
        self.reject_sequence(["preflight", "versions", "extra"])
        with self.assertRaisesRegex(AssertionError, "unknown stage"):
            campaign.run("extra", ["true"])

    def test_incomplete_campaign(self):
        with patch.object(campaign, "OUT", self.root), patch.object(
                campaign, "campaign", return_value=0), patch.object(
                campaign, "states", {"preflight": "PASS"}), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(campaign.campaign_status("probe"), 1)
            self.assertFalse(Path("complete").exists())

        with patch.object(campaign, "OUT", self.root), patch.object(
                campaign, "states", {}), patch.object(campaign, "prerequisites"), patch.object(
                campaign, "invoke", return_value=(0, b"", b"")):
            self.assertEqual(campaign.campaign("probe"), 0)
            Path("versions.err").rename("missing")
            with patch.object(campaign, "campaign", return_value=0), contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(campaign.campaign_status("probe"), 1)
                self.assertFalse(Path("complete").exists())
                Path("missing").rename("versions.err")
                self.assertEqual(campaign.campaign_status("probe"), 0)
                self.assertTrue(Path("complete").exists())

    def test_late_stage(self):
        with patch.object(campaign, "OUT", self.root), patch.object(
                campaign, "states", {"versions": "NOT_RUN"}), patch.object(
                campaign, "invoke", return_value=(0, b"saved", b"")), patch.object(
                campaign, "time") as clock:
            clock.monotonic.side_effect = [0, 2, 2]
            with self.assertRaises(TimeoutError):
                campaign.run("versions", ["true"], seconds=1)
            self.assertEqual(campaign.states["versions"], "FAIL")
            self.assertEqual(Path("versions.out").read_bytes(), b"saved")

    def test_inventory_timeout(self):
        with self.assertRaisesRegex(host.Blocked, "timed out"):
            host.bounded_output(["sh", "-c", "echo $$ > pid; exec sleep 10"], 8, 0.3)
        with self.assertRaises(ProcessLookupError):
            os.kill(int(Path("pid").read_text()), 0)

    def test_preparation_deadline(self):
        def slow(*args, **kwargs):
            time.sleep(0.2)
            return {}

        with patch.object(host, "ROOT", self.root), patch.object(
                host, "git", side_effect=[os.fsencode(self.root), b"ignored", b""]), \
                patch.object(host, "tools", return_value=None), patch.object(
                    host, "output", return_value=b"ext4"), patch.object(host, "PREP_SECONDS", 0.3), \
                patch.object(host, "inventory", side_effect=slow) as inventory, \
                patch.object(host, "supervise") as launch:
            self.assertEqual(host.main([]), 2)
            self.assertEqual(inventory.call_count, 2)
            launch.assert_not_called()
        out, = Path("verification-output").iterdir()
        self.assertEqual(list(out.iterdir()), [out/"summary.json"])
        self.assertIn("snapshot exceeded", json.loads((out/"summary.json").read_text())["reason"])

    def test_change_during_copy(self):
        with patch.object(host, "inventory", side_effect=[{"a": 1}, {"a": 2}]):
            with self.assertRaises(host.Blocked):
                host.snapshot(self.root)

    def test_links_and_mount(self):
        Path("link").symlink_to("src")
        Path("file").symlink_to("src/lib.rs")
        for path in ("../escape", "/absolute", "link/lib.rs", "file"):
            with self.assertRaises((host.Blocked, OSError)):
                host.read_source(path)
        with patch.object(host, "mount", side_effect=[1, 2]):
            with self.assertRaises(host.Blocked):
                host.read_source("src/lib.rs")
        attrs = Path(".gitattributes")
        attrs.symlink_to("src/lib.rs")
        with self.assertRaisesRegex(host.Blocked, "without links"):
            host.read_source(str(attrs))
        attrs.unlink()
        os.link("src/lib.rs", attrs)
        with self.assertRaisesRegex(host.Blocked, "without links"):
            host.read_source(str(attrs))
        Path(".github").symlink_to("src")
        with self.assertRaises(NotADirectoryError):
            host.read_source(".github/workflows/qualify-linux.yml")
        with patch.object(host, "mount", side_effect=[1, 2]):
            with self.assertRaisesRegex(host.Blocked, "crosses a mount"):
                host.read_source(str(attrs))

    def test_missing_tool(self):
        with patch.object(shutil, "which", return_value=None):
            with self.assertRaisesRegex(host.Blocked, "missing git"):
                host.tools()

    def test_isolation(self):
        args = host.sandbox(self.root, None, "default")
        self.assertIn("--unshare-all", args)
        self.assertIn("--clearenv", args)
        mounts = [args[i+1] for i, opt in enumerate(args) if opt in ("--bind", "--ro-bind")]
        self.assertEqual(mounts, [self.root, "/usr"])
        with patch.object(campaign, "ROOT", self.root), patch.dict(
                os.environ, HOME="/fixture/test", M7_HOST_PID_NS=os.readlink("/proc/self/ns/pid")):
            with self.assertRaisesRegex(AssertionError, "PID namespace"):
                campaign.prerequisites("default")

    def test_stage_failure(self):
        with patch.object(campaign, "OUT", self.root), patch.object(
                campaign, "states", {"rust": "NOT_RUN"}), patch.object(
                campaign, "invoke", return_value=(7, b"out", b"error")) as run:
            campaign.run("benchmark", ["false"])
            run.assert_not_called()
            with self.assertRaisesRegex(AssertionError, "exited 7"):
                campaign.run("rust", ["false"])
            self.assertIn("rust,FAIL", Path("stages.csv").read_text())
            self.assertIn("exit=7", Path("rust.meta").read_text())
            self.assertEqual(Path("rust.err").read_bytes(), b"error")

    def test_timeout(self):
        with Path("log").open("wb") as stream, self.assertRaises(TimeoutError):
            host.supervise(["python3", "-c", """
import fcntl, os, time
with open("leader", "w") as stream:
    print(os.getpid(), file=stream)
if not os.fork():
    lock = open("child", "w")
    fcntl.flock(lock, fcntl.LOCK_EX)
time.sleep(20)
"""], stream, 1)
        with Path("child").open() as lock:
            deadline = time.monotonic()+2
            while True:
                try:
                    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except BlockingIOError:
                    if time.monotonic() > deadline:
                        self.fail("descendant kept the lock")
                    time.sleep(0.01)
        with self.assertRaises(ProcessLookupError):
            os.kill(int(Path("leader").read_text()), 0)

    def test_timeout_status(self):
        with patch.object(host, "ROOT", self.root), patch.object(
                host, "git", side_effect=[os.fsencode(self.root), b"ignored", b""]), patch.object(
                host, "execute", side_effect=TimeoutError()):
            self.assertEqual(host.main([]), 1)
        summary = json.loads(next(self.root.rglob("summary.json")).read_text())
        self.assertEqual(summary["status"], "FAIL")

    def test_summary(self):
        with patch.object(host, "ROOT", self.root), patch.object(
                host, "git", side_effect=[os.fsencode(self.root), b"ignored", b""]), patch.object(
                host, "execute", side_effect=host.Blocked("missing capability")):
            self.assertEqual(host.main([]), 2)
        summary = json.loads(next(self.root.rglob("summary.json")).read_text())
        self.assertEqual(summary["status"], "BLOCKED")
        self.assertEqual(summary["profile"], "default")


if __name__ == "__main__":
    unittest.main()
