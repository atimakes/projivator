"""Offline black-box tests for the publication gate."""
import shutil
import runpy
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "tools/publication_gate.py"
POLICY = SCRIPT.with_name("publication_policy.json")
CONFIG = json.loads(POLICY.read_bytes())
SAMPLE = "gh" + "p_" + "X" * 36
GATE = runpy.run_path(str(SCRIPT))
ZERO = "0" * 40


class Tests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        name, email = CONFIG["identities"][0][:-1].split(" <")
        self.env = dict(PATH=os.environ["PATH"], HOME=temp.name, LC_ALL="C",
                        GIT_CONFIG_NOSYSTEM="1", GIT_ALLOW_PROTOCOL="")
        for role in ("AUTHOR", "COMMITTER"):
            self.env["GIT_"+role+"_NAME"] = name
            self.env["GIT_"+role+"_EMAIL"] = email
            self.env["GIT_"+role+"_DATE"] = "1700000000 +0000"
        self.git("init", "--template=", "-b", "main")
        for key in GATE["CONTROLS"]:
            target = self.root/key.decode()
            target.parent.mkdir(exist_ok=True)
            shutil.copy2(ROOT/key.decode(), target)
            self.git("add", key.decode())
        self.put("a", "safe")
        self.commit()

    def git(self, *args):
        return subprocess.check_output(["git", *args], cwd=self.root, env=self.env,
                                       timeout=10, stderr=subprocess.PIPE).decode().strip()

    def put(self, path, value):
        file = self.root / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(value.encode() if isinstance(value, str) else value)
        self.git("add", "-f", "--", path)

    def commit(self, msg="sample"):
        self.git("commit", "--no-verify", "--allow-empty", "-m", msg)

    def scan(self, code, rule="", *args, data="", script=SCRIPT, cwd=None):
        result = subprocess.run([sys.executable, "-I", script, *(args or ["--staged"])],
                                input=data, text=True, capture_output=True, timeout=30,
                                env=self.env, cwd=cwd or self.root)
        self.assertFalse(SAMPLE in result.stdout+result.stderr)
        self.assertEqual(result.stderr, "")
        self.assertEqual(result.returncode, code, result.stdout)
        lines = result.stdout.splitlines()
        self.assertEqual(lines[0], "scope "+(args or ["--staged"])[0])
        self.assertRegex(lines[-1], r"^objects \d+ .* paths \d+ findings \d+ .* "+
                         ("PASS", "BLOCK", "INCOMPLETE")[code]+"$")
        if code == 0:
            summary = lines[-1]
            self.assertRegex(summary, r"^objects [1-9]")
            self.assertIn(f"findings {len(lines)-2} ", summary)
            if lines[0] == "scope --staged":
                count = len(self.git("ls-files", "-z").split("\0"))-1
                self.assertIn(f"paths {count} ", summary)
            else:
                self.assertRegex(summary, r"paths [1-9]")
                self.assertRegex(summary, r"'commit': [1-9]")
            self.assertNotRegex(result.stdout, r"PSG-\d+ (BLOCK|REVIEW)")
        self.assertNotRegex(result.stdout, r"[a-f0-9]{40}|location=|fingerprint=")
        self.assertIn(rule, result.stdout)
        return result.stdout

    def test_snapshots(self):
        self.scan(0)
        self.scan(0, "", "--ci")
        (self.root/"a").write_text(SAMPLE)
        self.scan(0)
        self.git("add", "a")
        (self.root/"a").write_text("safe")
        self.scan(1, "PSG-01")
        self.scan(0, "", "--current")

    def test_bypass_deletion(self):
        self.put("private/notes", SAMPLE)
        self.commit()
        self.git("rm", "private/notes")
        self.commit()
        self.scan(0, "", "--current")
        self.assertIn("PSG-05", self.scan(1, "PSG-01", "--history", "main"))

    def test_metadata(self):
        self.env["GIT_COMMITTER_NAME"] = "Synthetic"
        self.commit(SAMPLE)
        self.assertIn("PSG-08", self.scan(1, "PSG-01", "--ci"))

    def test_review(self):
        self.put("large", b"a"*1048577)
        self.scan(1, "PSG-07 REVIEW")
        location = GATE["digest"](b"large")
        checksum = GATE["digest"](b"a"*1048577)
        fp = GATE["digest"](f"PSG-07:{location}:{checksum}".encode())
        script = self.repin(dict(CONFIG, exceptions=[dict(
            rule="PSG-07", location=location, fingerprint=fp,
            justification="Synthetic repeated bytes for boundary check")]))
        self.scan(0, "APPROVED", script=script)
        self.put("other", b"a"*1048577)
        self.scan(1, "REVIEW", script=script)
        self.git("rm", "-f", "other")
        self.put("large", b"b"*1048577)
        self.scan(1, "REVIEW", script=script)

    def test_paths(self):
        self.put("a\033[31m\n\t"+SAMPLE, "safe")
        self.put("ordinary space ü", "safe")
        self.put("a.zip", "safe")
        self.put("image", b"\x00")
        out = self.scan(1, "PSG-09")
        self.assertNotIn("\033", out)
        self.assertIn("PSG-06", out)
        self.assertIn("PSG-05", out)

    def test_assets(self):
        for path in list(CONFIG["assets"])+["assets/branding/terminal-banner.txt",
                                            "assets/branding/color-palette.json"]:
            self.put(path, (ROOT/path).read_bytes())
        self.scan(0)
        self.put("file", "<"+"svg><script/></svg>")
        self.put("a.png", b"\x89PNG\x00injected")
        self.assertEqual(self.scan(1, "PSG-13").count("PSG-13"), 2)

    def update(self, branch="main", old=ZERO):
        ref = "refs/heads/"+branch
        return f"{ref} {self.git('rev-parse', ref)} {ref} {old}\n"

    def test_push(self):
        self.git("switch", "-c", "side")
        self.commit(SAMPLE)
        self.git("switch", "main")
        self.put("b", "safe")
        self.commit()
        other = self.git("rev-parse", "main")
        self.scan(1, "PSG-01", "--pre-push", "origin", SAMPLE,
                  data=self.update()+self.update("side", "1"*40))
        self.scan(1, "PSG-01", "--pre-push", data=self.update("side", other))
        self.git("merge", "--no-ff", "-m", "merge", "side")
        self.scan(1, "PSG-01", "--pre-push", data=self.update(old=other))
        for bad in (self.update().replace("heads", "tags"), self.update().strip(), "bad\n"):
            self.scan(2, "PSG-12", "--pre-push", data=bad)

    def test_incomplete(self):
        oid = self.git("rev-parse", "HEAD")
        (self.root/".git/shallow").write_text(oid+"\n")
        self.scan(2, "PSG-11", "--ci")
        blob = self.git("rev-parse", "HEAD:a")
        (self.root/".git/objects"/blob[:2]/blob[2:]).unlink()
        self.scan(2, "PSG-11", "--current")

    def test_index_versions(self):
        index = self.root/".git/index"
        for version in (2, 3, 4):
            self.git("update-index", "--index-version", str(version))
            raw = index.read_bytes()
            # Git can downgrade v3 to v2 when extended flags are absent.
            if version == 3 and raw[7] == 2:
                import hashlib
                body = raw[:7]+b"\x03"+raw[8:-20]
                index.write_bytes(body+hashlib.sha1(body).digest())
            self.assertEqual(int.from_bytes(index.read_bytes()[4:8], "big"), version)
            self.assertIn("paths 5 ", self.scan(0))

    def test_index_header(self):
        index = self.root/".git/index"
        raw = index.read_bytes()
        # Keep Git's shared-index query and listing valid despite malformed headers.
        (self.root/".git/good").write_bytes(raw)
        self.intercept('export GIT_INDEX_FILE=.git/good; exec "$REAL_GIT" "$@"',
                       pattern='*" --shared-index-path "*|*" ls-files "*')
        for bad, paths in [(b"FAIL"+raw[4:], 0), (raw[:7]+b"\x05"+raw[8:], 0),
                           (raw[:11], 0), (raw[:11]+b"\x06"+raw[12:], 5),
                           (raw[:11]+b"\x04"+raw[12:], 5)]:
            index.write_bytes(bad)
            self.assertIn(f"paths {paths} ", self.scan(2, "PSG-11 BLOCK"))

    def test_omitted_entry(self):
        alternate = self.root/".git/alternate"
        shutil.copyfile(self.root/".git/index", alternate)
        self.env["GIT_INDEX_FILE"] = str(alternate)
        self.assertIn("paths 5 ", self.scan(0))
        self.put("z", SAMPLE)
        self.assertIn("paths 6 ", self.scan(1, "PSG-01 BLOCK"))
        self.intercept('exec "$REAL_GIT" "$@" ":(exclude)z"')
        out = self.scan(2, "PSG-11 BLOCK")
        self.assertIn("paths 5 ", out)
        self.assertNotIn("PSG-01", out)

    def distribution(self, name="old"):
        files = {}
        for path, mode in GATE["CONTROLS"].items():
            files[path.decode()] = dict(mode=mode.decode(),
                sha256=GATE["digest"]((self.root/path.decode()).read_bytes()))
        return dict(id=name, controls=files, commits=[self.git("rev-parse", "HEAD")],
                    review="AUDIT-123", justification="Reviewed prior distribution")

    def upgrade(self, *records):
        script = self.repin(dict(CONFIG, historical_controls=records))
        self.commit()
        return script

    def test_upgrades(self):
        first = self.distribution()
        script = self.upgrade(first)
        self.scan(0, "", "--ci", script=script)
        self.scan(2, "PSG-11", "--history", first["commits"][0], script=script)
        second = self.distribution("second")
        script = self.upgrade(first, second)
        self.scan(0, "", "--ci", script=script)
        self.scan(0, "", "--pre-push", data=self.update(), script=script)

    def test_unapproved_upgrade(self):
        old = self.distribution()
        self.scan(2, "PSG-11", "--ci", script=self.upgrade())
        wrong = dict(old, commits=[self.git("rev-parse", "HEAD")])
        self.scan(2, "PSG-11", "--ci", script=self.upgrade(wrong))

    def test_historical_inventory(self):
        for change in ("mixed", "unknown", "missing", "mode", "association"):
            with self.subTest(change=change):
                self.git("switch", "-c", change, "main")
                first = self.distribution()
                script = self.upgrade(first)
                second = self.distribution("second")
                hook = ".githooks/pre-push"
                if change == "mixed":
                    self.git("restore", "--source=main", "--staged", "--worktree", "tools/"+POLICY.name)
                elif change == "unknown":
                    self.put(hook, "other")
                elif change == "missing":
                    self.git("rm", hook)
                elif change == "mode":
                    self.git("update-index", "--chmod=-x", hook)
                self.commit()
                first["commits"].append(self.git("rev-parse", "HEAD"))
                self.git("restore", "--source=main", "--staged", "--worktree", ".githooks")
                script = self.upgrade(first, second)
                self.scan(0, "", "--current", script=script)
                self.scan(2, "PSG-11", "--ci", script=script)

    def test_merge_controls(self):
        old = self.distribution()
        self.git("switch", "-c", "side")
        self.put(".githooks/pre-push", "unknown")
        self.commit()
        self.git("switch", "main")
        script = self.upgrade(old)
        self.git("merge", "-s", "ours", "--no-edit", "side")
        self.scan(2, "PSG-11", "--ci", script=script)

    def test_reviewed_history_content(self):
        old = self.distribution()
        self.put("a", SAMPLE)
        self.commit()
        old["commits"].append(self.git("rev-parse", "HEAD"))
        self.put("a", "safe")
        self.scan(1, "PSG-01 BLOCK", "--ci", script=self.upgrade(old))

    def test_distribution_schema(self):
        old = self.distribution()
        files = old["controls"].copy()
        path, item = files.popitem()
        other = dict(old, id="other", commits=["1"*40])
        changed = dict(other, controls={**files, path:dict(item, sha256="2"*64)})
        for records in ([old, other], [old, dict(changed, id="old")],
                        [old, dict(changed, commits=old["commits"])],
                        [dict(old, controls=files)], [dict(old, review="")],
                        [dict(old, commits=[])], [dict(old, commits=["short"])],
                        [dict(old, controls={**files, path:dict(item, mode="100644")})],
                        [dict(old, controls={**files, path:dict(item, sha256="bad")})]):
            self.scan(2, "PSG-11", script=self.repin(dict(CONFIG, historical_controls=records)))

    def decision(self, path, raw, match):
        blob = GATE["digest"](raw)
        return dict(rule="PSG-02", path=path, blob=blob, offset=match.start(),
                    fingerprint=GATE["literal"]("PSG-02", path, blob, match)[-1],
                    review="TEST-123", justification="Reviewed synthetic literal")

    def test_detector_spans(self):
        key = b"secret"
        one = key+b"=x"
        two = key+b"=y"
        for raw, spans in [(one+b" "+two, [(0, 8), (9, 17)]),
                           (key+b'="a b" '+two, [(0, 11), (13, 21)]),
                           (one+b","+two, [(0, 17)]),
                           ("é ".encode()+one, [(3, 11)]),
                           (key+b"=https:"+b"//user@site", [(0, 24), (7, 20)])]:
            matches = [m for n, pattern in GATE["CHECKS"] if n == 2
                       for m in re.finditer(pattern, raw, re.I)]
            self.assertEqual([m.span() for m in matches], spans)
            path = "tests/example"
            self.put(path, raw)
            item = self.decision(path, raw, matches[0])
            script = self.repin(dict(CONFIG, synthetic=[item]))
            if len(matches) > 1:
                self.scan(1, "PSG-02 BLOCK", script=script)
            else:
                self.scan(0, script=script)

    def test_shared_blob(self):
        paths = ["tests/first", "tests/second"]
        one = b"secret"+b"=fixture"
        for suffix in (b" "+one, b" "+SAMPLE.encode(), b""):
            raw = one+suffix
            match = re.search(GATE["PATTERNS"][2], raw, re.I)
            for path in paths:
                self.put(path, raw)
            self.assertEqual(*[self.git("rev-parse", ":"+path) for path in paths])
            items = [self.decision(path, raw, match) for path in paths]
            if not suffix:
                for item in items:
                    script = self.repin(dict(CONFIG, synthetic=[item]))
                    self.assertEqual(self.scan(1, script=script).count("PSG-02 BLOCK"), 1)
            script = self.repin(dict(CONFIG, synthetic=items))
            if suffix:
                rule = "PSG-02" if suffix.endswith(one) else "PSG-01"
                self.assertEqual(self.scan(1, script=script).count(rule+" BLOCK"), 2)
            else:
                self.scan(0, script=script)
                self.commit()
                self.git("switch", "--orphan", "introduction")
                for path in paths:
                    self.put(path, raw)
                self.git("restore", "--source=main", "--staged", "--worktree", ".githooks")
                script = self.repin(dict(CONFIG, synthetic=items))
                self.commit()
                self.put("a", "safe")
                self.commit()
                self.scan(0, "", "--ci", script=script)

    def test_index(self):
        (self.root/"link").symlink_to("a")
        self.git("add", "link")
        self.scan(1, "PSG-09")
        (self.root/"new").touch()
        self.git("add", "-N", "new")
        self.scan(2, "PSG-11")

    def test_failure(self):
        script = self.root/SCRIPT.name
        script.write_bytes(SCRIPT.read_bytes())
        self.scan(2, "PSG-11", script=script)
        (self.root/POLICY.name).write_text("{")
        self.scan(2, "PSG-11", script=script)
        self.env["PATH"] = ""
        self.scan(2, "PSG-11")

    def test_conflict(self):
        self.git("switch", "-c", "side")
        self.put("a", "theirs")
        self.commit()
        self.git("switch", "main")
        self.put("a", "ours")
        self.commit()
        with self.assertRaises(subprocess.CalledProcessError):
            self.git("merge", "side")
        self.scan(2, "PSG-11")

    def test_replacement(self):
        self.commit(SAMPLE)
        self.git("replace", "HEAD", "HEAD^")
        self.scan(1, "PSG-01", "--ci")
        self.scan(2, "PSG-11", "--history", "HEAD~1")

    def test_control_change(self):
        self.put("tools/publication_policy.json", "{}")
        self.scan(2, "PSG-11")

    def test_hooks(self):
        self.git("config", "core.hooksPath", ".githooks")
        self.put("a", SAMPLE)
        self.commit()
        self.put("a", b"\0")
        (self.root/".git/input").write_text(self.update())
        for hook, args, rule, other in [("pre-commit", [], "06", "01"),
                                        ("pre-push", ["origin", SAMPLE], "01", "06")]:
            result = subprocess.run(["git", "hook", "run", "--to-stdin=.git/input",
                                     hook, "--", *args], capture_output=True, text=True,
                                    timeout=10, cwd=self.root, env=self.env)
            self.assertEqual(result.returncode, 1, result.stderr)
            output = result.stdout+result.stderr
            self.assertIn("PSG-"+rule+" BLOCK", output)
            self.assertNotIn("PSG-"+other, output)
            self.assertNotIn(SAMPLE, output)

    def test_patterns(self):
        self.put("notes.md", "<<<"+"<<<< conflict")
        self.scan(0, "WARN")
        self.put("notes.md", "pass"+"word="+SAMPLE+"\n/home"+"/synthetic/x\n"+
                 "192."+"168.0.1\n"+"ABCDEFGHIJKLMNOPQRSTUVWXYZ"+
                 "abcdefghijklmnopqrstuvwxyz0123456789+/")
        out = self.scan(1, "PSG-02")
        for rule in ("03", "04", "10"):
            self.assertIn("PSG-"+rule, out)


    def repin(self, config):
        raw = config if isinstance(config, bytes) else json.dumps(config).encode()
        self.put("tools/"+POLICY.name, raw)
        self.put("tools/"+SCRIPT.name, SCRIPT.read_text().replace(
            GATE["POLICY_HASH"], GATE["digest"](raw)))
        return self.root/"tools"/SCRIPT.name

    def exact(self, value, rule="", level="BLOCK", path="a"):
        self.put(path, value)
        out = self.scan(int(bool(rule) and level != "WARN"))
        self.assertEqual(re.findall(r"^(PSG-\d+ \w+)", out, re.M),
                         [rule+" "+level] if rule else [])

    def test_assignment_names(self):
        for name in ("password", "passwd", "pwd", "secret", "token", "api_key",
                     "apikey", "api-key", "access_key", "access-key", "accesskey"):
            self.exact(name+"=fixture", "PSG-02")
            self.exact(name+"=''")
        self.exact("https"+"://example.org/public")

    def test_positions(self):
        for offset in (0, 3400, 4095, 4096, 8191):
            for value in ("https"+"://"+"x"*5000+"@host",
                          "api_"+"key"+(" "*4200)+"="+(" "*700)+"'   two words'",
                          '"pass'+'word": "  value"'):
                self.exact(" "*offset+value, "PSG-02")
        self.exact("export MY_"+"TOKEN"+"=' '", "PSG-02")
        self.exact("pass"+"word == ''")

    def former(self):
        return CONFIG["identities"][0].replace("+atimakes", "+Atillium")

    def test_future_roles(self):
        name, email = CONFIG["identities"][0][:-1].split(" <")
        old = self.former().split("<")[1][:-1]
        unknown = "other"+"@example.org"
        for author, committer in ((old, old), (old, email), (email, old),
                                  (unknown, email), (email, unknown),
                                  (email.upper(), email), ("9"+email, email),
                                  (email.replace("+atimakes", "+other"), email)):
            with self.subTest(author=author, committer=committer):
                self.env.update(GIT_AUTHOR_EMAIL=author, GIT_COMMITTER_EMAIL=committer)
                self.commit()
                out = self.scan(1, "PSG-08", "--current")
                self.assertIn("PSG-03", out)
        self.env.update(GIT_AUTHOR_EMAIL=email, GIT_COMMITTER_EMAIL=email)
        for role in ("AUTHOR", "COMMITTER"):
            key = "GIT_"+role+"_NAME"
            self.env[key] = "Other"
            self.commit()
            self.scan(1, "PSG-08", "--current")
            self.env[key] = name
        self.scan(1, "PSG-08", "--pre-push", data=self.update())

    def test_historical_schema(self):
        record = CONFIG["historical_identities"][0]
        ids = record["commits"]
        active = GATE["digest"](CONFIG["identities"][0].encode())
        invalid = [dict(commits=c) for c in ([], ids*2, [ZERO], ["HEAD"], ["*"],
                                              [ids[0][:7]], [ids[0].upper()], ["a"*64])]
        invalid += [dict(review=""), dict(justification="short"), dict(identity_sha256=active),
                    dict(identity_sha256="bad"), dict(extra=True), dict(policy_email_offset=True),
                    dict(policy_email_offset=-1)]
        for records in [[], [record]*2, [record]*129] + [[dict(record, **v)] for v in invalid]:
            script = self.repin(dict(CONFIG, historical_identities=records))
            self.scan(2, "PSG-11", script=script)

    def migration(self, copy=None, message="sample"):
        self.git("switch", "--orphan", "prior")
        self.git("restore", "--source=main", "--staged", "--worktree", ".githooks", "tools")
        pair = self.former()
        email = pair.split("<")[1][:-1]
        raw = json.dumps(dict(identities=[pair])).encode()
        self.put("tools/"+POLICY.name, raw)
        if copy:
            self.put(copy, raw)
        current = self.env.copy()
        self.env.update(GIT_AUTHOR_EMAIL=email, GIT_COMMITTER_EMAIL=email)
        self.commit(message)
        self.env = current
        controls = self.distribution()
        if copy:
            self.git("rm", copy)
        record = dict(CONFIG["historical_identities"][0], commits=controls["commits"],
                      policy_email_offset=raw.index(email.encode()))
        config = dict(CONFIG, historical_identities=[record], historical_controls=[controls])
        script = self.repin(config)
        self.commit()
        return script, config

    def test_migration_modes(self):
        script, config = self.migration()
        self.scan(0, script=script)
        for args in (("--history", "HEAD"), ("--ci",), ("--current",)):
            self.scan(0, "", *args, script=script)
        self.scan(0, "", "--pre-push", data=self.update("prior"), script=script)
        old = config["historical_controls"][0]["commits"][0]
        self.scan(2, "PSG-11", "--history", old, script=script)
        self.git("branch", "older", old)
        self.scan(2, "PSG-11", "--pre-push", data=self.update("older"), script=script)
        self.git("restore", "--source="+old, "--staged", "tools")
        self.commit()
        self.scan(2, "PSG-11", "--current", script=script)

    def test_identity_independent(self):
        _, config = self.migration()
        record = config["historical_identities"][0]
        base = record["commits"][0]
        for change in (dict(identity_sha256="1"*64), dict(commits=["1"*40]),
                       dict(policy_email_offset=0)):
            self.git("switch", "-c", next(iter(change)), base)
            script = self.repin(dict(config, historical_identities=[dict(record, **change)]))
            self.commit()
            out = self.scan(1, "PSG-03", "--ci", script=script)
            self.assertEqual("PSG-08" in out, "policy_email_offset" not in change)

    def test_retired_email(self):
        old = self.former().split("<")[1][:-1]
        self.commit(old)
        self.scan(1, "PSG-03", "--current")
        for path in ("example.rs", "docs/example.md"):
            self.exact(old, "PSG-03", path=path)
            self.put(path, "safe")
        self.put("a", "secret"+"="+old)
        self.assertIn("PSG-03", self.scan(1, "PSG-02"))
        self.scan(1, "PSG-03", "--pre-push",
                  data=self.update().replace("refs/heads/main "+ZERO, "refs/heads/"+old+" "+ZERO))

    def test_historical_message(self):
        script, _ = self.migration(message=self.former())
        self.scan(1, "PSG-03", "--ci", script=script)

    def test_cache_allowed_first(self):
        script, _ = self.migration(copy="z")
        self.assertEqual(self.scan(1, "PSG-03", "--ci", script=script).count("PSG-03"), 1)

    def test_cache_denied_first(self):
        script, _ = self.migration(copy="b")
        self.assertEqual(self.scan(1, "PSG-03", "--ci", script=script).count("PSG-03"), 1)

    def test_authenticated_controls(self):
        _, config = self.migration()
        old = config["historical_controls"][0]
        base = old["commits"][0]
        for i, path in enumerate(old["controls"]):
            self.git("switch", "-c", "case"+str(i), base)
            files = old["controls"].copy()
            files[path] = dict(files[path], sha256="1"*64)
            script = self.repin(dict(config, historical_controls=[dict(old, controls=files)]))
            self.commit()
            self.scan(2, "PSG-11", "--ci", script=script)

    def test_identity(self):
        email = CONFIG["identities"][0].split("<")[1][:-1]
        self.exact(email)
        self.exact("https"+"://"+email, "PSG-02")
        self.exact("secret"+"="+email, "PSG-02")
        self.exact(email+" "+SAMPLE, "PSG-01")
        self.exact(email+" somebody"+"@example.org", "PSG-03")

    def test_paths_and_hosts(self):
        for prefix in ("/"+"home/", "/"+"Users/", "/"+"root/",
                       "C:"+r"\Users"+ "\\", "D:"+"/"+"Users/"):
            for scheme in ("", "file:"+("//" if prefix.startswith("/") else "///")):
                self.exact(scheme+prefix+"example/work", "PSG-03")
        self.exact("./home/example src/Users/example home/example")
        for host in ("10."+"0.0.1", "172."+"31.1.1", "192."+"168.0.1",
                     "host."+"internal", "host."+"lan", "host."+"local",
                     "machine_"+"id"+"=abc", "host"+"name"+": abc"):
            self.exact(host, "PSG-04", "REVIEW")
        self.exact("172.32.0.1 example.org")

    def test_keys(self):
        for prefix in ("gh"+"p_", "github_"+"pat_", "sk"+"-", "xox"+"b-", "AK"+"IA", "AS"+"IA"):
            self.exact(prefix+"A"*16, "PSG-01")
            self.exact(prefix+"A"*15)
        self.exact("-----BEGIN "+"RSA PRIVATE "+"KEY-----", "PSG-01")
        self.exact("-----BEGIN PUBLIC KEY-----")

    def test_signatures(self):
        for value in (b"PK\3\4", b"PK\5\6", b"\x1f\x8b", b"Rar!", b"7z\xbc",
                      b"."*257+b"ustar", b"\xff", b"\0"):
            self.exact(value, "PSG-06")
        self.exact(b"."*256+b"ustar")
        for extension in ("zip", "tar", "gz", "bz2", "xz", "7z", "rar", "tgz", "zst", "jar"):
            name = "fixture."+extension
            self.put(name, "safe")
            out = self.scan(1)
            self.assertEqual(re.findall(r"^(PSG-\d+ \w+)", out, re.M),
                             ["PSG-05 BLOCK", "PSG-06 BLOCK"])
            self.git("rm", "-f", name)
        self.exact("safe", "PSG-05", path="private/file")
        self.git("rm", "-f", "private/file")
        self.exact("safe", path=".env.example")

    def test_thresholds(self):
        alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"+"abcdefghijklmn"
        self.exact(alphabet[:39])
        self.exact(alphabet, "PSG-10", "REVIEW")
        self.exact(alphabet[:28]+alphabet[:12])
        self.exact(alphabet[:29]+alphabet[:11], "PSG-10", "REVIEW")
        self.exact(alphabet[:29]+"A"*11)
        self.exact(b"a"*1048576)
        self.exact(b"a"*1048577, "PSG-07", "REVIEW")
        self.exact(b"\n"*GATE["LIMIT"], "PSG-07", "REVIEW")
        self.put("a", b"\n"*(GATE["LIMIT"]+1))
        self.scan(2, "PSG-11 BLOCK")

    def test_language(self):
        self.exact("界"*3, path="a.md")
        self.exact("界"*4, "PSG-14", "WARN", "a.md")
        self.exact(">>>"+">>>> marker", "PSG-14", "WARN", "a.md")

    def test_graphic_binding(self):
        path = next(x for x in CONFIG["assets"] if x.endswith(".svg"))
        raw = (ROOT/path).read_bytes()
        self.exact(raw, path=path)
        self.exact(raw+b" ", "PSG-13", path=path)
        self.git("mv", path, "other.svg")
        self.exact(raw, "PSG-13", path="other.svg")

    def test_scope(self):
        self.put("docs/sub/file", "safe")
        empty = self.root/"docs/empty"
        empty.mkdir()
        self.env["GIT_INDEX_FILE"] = str(self.root/".git/alternate")
        self.git("read-tree", "HEAD")
        self.put("a", SAMPLE)
        reference = self.scan(1, "PSG-01 BLOCK")
        for folder in (self.root/"docs/sub", empty):
            self.assertEqual(reference, self.scan(1, cwd=folder))
        del self.env["GIT_INDEX_FILE"]
        self.scan(0)

    def test_flags(self):
        for flag in ("skip-worktree", "assume-unchanged"):
            self.git("update-index", "--"+flag, "a")
            self.scan(2, "PSG-11 BLOCK")
            self.git("update-index", "--no-"+flag, "a")
        self.git("update-index", "--index-version=4")
        self.scan(0)
        self.git("update-index", "--split-index")
        self.scan(2, "PSG-11 BLOCK")

    def test_sparse(self):
        self.git("sparse-checkout", "set", "--sparse-index", "--cone", "tools")
        self.scan(2, "PSG-11 BLOCK")

    def test_inventory(self):
        for name in GATE["CONTROLS"]:
            self.git("rm", name.decode())
            self.scan(2, "PSG-11 BLOCK")
            self.git("restore", "--source=HEAD", "--staged", "--worktree", name.decode())
        self.git("update-index", "--chmod=-x", ".githooks/pre-push")
        self.scan(2, "PSG-11 BLOCK")
        self.git("rm", "-f", ".githooks/pre-push")
        self.put(".githooks/pre-push/child", "safe")
        self.scan(2, "PSG-11 BLOCK")
        self.git("rm", "-rf", ".githooks", "tools")
        self.commit()
        self.scan(2, "PSG-11 BLOCK", "--current")
        self.git("restore", "--source=HEAD^", "--staged", "--worktree", ".githooks", "tools")
        self.commit()
        self.scan(2, "PSG-11 BLOCK", "--ci")

    def test_push_records(self):
        for data in ("", self.update()*2, self.update().replace("refs/heads/", "refs/notes/")):
            self.scan(2, "PSG-12 BLOCK", "--pre-push", data=data)
        self.scan(0, "", "--pre-push", data=self.update())

    def test_graft_rename_and_alternate(self):
        self.put("old", SAMPLE)
        self.commit()
        self.git("mv", "old", "new")
        self.commit()
        self.git("rm", "new")
        self.commit()
        (self.root/".git/info").mkdir(exist_ok=True)
        (self.root/".git/info/grafts").write_text(self.git("rev-parse", "HEAD")+"\n")
        alternate = self.root/"store"
        (self.root/".git/objects").rename(alternate)
        (self.root/".git/objects").mkdir()
        self.env["GIT_ALTERNATE_OBJECT_DIRECTORIES"] = str(alternate)
        self.assertEqual(self.scan(1, "PSG-01 BLOCK", "--ci").count("PSG-01"), 2)

    def test_corruption(self):
        oid = self.git("rev-parse", "HEAD:a")
        (self.root/".git/objects"/oid[:2]/oid[2:]).chmod(0o600)
        (self.root/".git/objects"/oid[:2]/oid[2:]).write_bytes(b"malformed")
        self.scan(2, "PSG-11 BLOCK")

    def test_schema(self):
        decision = dict(rule="PSG-07", location="0"*64, fingerprint="1"*64,
                        justification="Synthetic fixture review")
        assets = CONFIG["assets"].copy()
        _, value = assets.popitem()
        bad = [dict(version=True), dict(version=1), dict(version=2.0), dict(version=1.0), dict(identities=CONFIG["identities"]*2),
               dict(exceptions={}), dict(exceptions=[decision]*2), dict(synthetic=[{}])]
        bad += [dict(assets={**assets, path:value}) for path in
                ("assets//a.png", "assets/../a.svg", "/a.svg", "assets/./a.png")]
        bad += [dict(exceptions=[dict(decision, rule=f"PSG-{i:02}")])
                for i in range(1, 15) if i not in (4, 7, 10)]
        for changes in bad:
            self.scan(2, "PSG-11 BLOCK", script=self.repin(dict(CONFIG, **changes)))
        for raw in (b'{"version":1,'+POLICY.read_bytes()[1:], b" "*262145):
            self.scan(2, "PSG-11 BLOCK", script=self.repin(raw))

    def test_literals(self):
        path = "tests/example"
        for number, value in [(2, b"secret"+b"=fixture"), (3, b"/"+b"home/example")]:
            for suffix in (b"", b" "+value, b" "+SAMPLE.encode()):
                raw = value+suffix
                self.put(path, raw)
                match = next(m for n, pattern in GATE["CHECKS"] if n == number
                             for m in re.finditer(pattern, raw, re.I))
                rule = f"PSG-{number:02}"
                blob = GATE["digest"](raw)
                fp = GATE["literal"](rule, path, blob, match)[-1]
                item = dict(rule=rule, path=path, blob=blob, offset=0, fingerprint=fp,
                            review="TEST-123", justification="Verified synthetic fixture")
                script = self.repin(dict(CONFIG, synthetic=[item]))
                if suffix:
                    expected = rule if suffix.endswith(value) else "PSG-01"
                    out = self.scan(1, expected+" BLOCK", script=script)
                    self.assertEqual(out.count(" BLOCK "), 1)
                    continue
                self.scan(0, script=script)
                self.put(path, raw+b" ")
                self.scan(1, rule+" BLOCK", script=script)
                self.put(path, raw)
                self.git("mv", path, "tests/moved")
                self.scan(1, rule+" BLOCK", script=script)
                self.git("mv", "tests/moved", path)
                for change in (dict(offset=1), dict(fingerprint="0"*64)):
                    self.scan(1, rule+" BLOCK", script=self.repin(
                        dict(CONFIG, synthetic=[dict(item, **change)])))
                for decisions in ([item, item], [item, dict(item, fingerprint="0"*64)],
                                  [dict(item, rule="PSG-11")], [dict(item, offset=True)]):
                    self.scan(2, "PSG-11 BLOCK", script=self.repin(
                        dict(CONFIG, synthetic=decisions)))


    def intercept(self, body, pattern='*" ls-files "*'):
        # Only the synthetic repository uses this Git shim.
        directory = self.root/".git/bin"
        directory.mkdir(exist_ok=True)
        shim = directory/"git"
        shim.write_text('#!/bin/sh\ncase " $* " in\n'+pattern+')\n'+body+
                        '\n;;\nesac\nexec "$REAL_GIT" "$@"\n')
        shim.chmod(0o700)
        self.env["REAL_GIT"] = shutil.which("git")
        self.env["PATH"] = str(directory)+":"+os.environ["PATH"]

    def test_races(self):
        for command in ("cp .git/index .git/new && mv .git/new .git/index",
                        "printf x >> .githooks/pre-push"):
            self.intercept(command)
            self.scan(2, "PSG-11 BLOCK", script=self.root/"tools"/SCRIPT.name)

    def test_nonadjacent_conflict(self):
        self.put("a.b", "safe")
        self.put("b/c", "safe")
        self.intercept('''"$REAL_GIT" "$@" | sed 's@b/c@a/c@g'
exit 0''')
        self.scan(2, "PSG-11 BLOCK")

    def test_timeout_and_interrupt(self):
        script = self.root/"tools"/SCRIPT.name
        self.put("tools/"+SCRIPT.name, SCRIPT.read_text().replace("alarm(300)", "alarm(2)"))
        for action in ("", "kill -INT $PPID"):
            self.intercept("echo $$ > .git/pid\n"+action+"\nexec sleep 20")
            self.scan(2, "PSG-11 BLOCK", script=script)
            with self.assertRaises(ProcessLookupError):
                os.kill(int((self.root/".git/pid").read_text()), 0)

    def test_aggregate(self):
        # Preserve scanner length as the limit itself is part of the fixture.
        script = self.root/"tools"/SCRIPT.name
        source = SCRIPT.read_text().replace("512 * 1024 * 1024", "00000000000000000")
        size = len(source)+sum((self.root/key.decode()).stat().st_size
                               for key in GATE["CONTROLS"] if key != b"tools/publication_gate.py")
        size += sum(map(len, GATE["CONTROLS"]))+len("asafe")
        for cap, code in ((size, 0), (size-1, 2)):
            self.put("tools/"+SCRIPT.name, source.replace("00000000000000000", f"{cap:<17}"))
            self.scan(code, "PSG-11 BLOCK" if code else "", script=script)

    def test_preintroduction(self):
        self.git("switch", "--orphan", "legacy")
        self.put("a", "safe")
        self.commit()
        old = self.git("rev-parse", "HEAD")
        # Model a single pinned ancestor in a synthetic distribution.
        self.git("restore", "--source=main", "--staged", "--worktree", ".githooks", "tools")
        script = self.root/"tools"/SCRIPT.name
        source = SCRIPT.read_text().replace("ENV = dict", f'LEGACY.add(b"{old}")\nENV = dict')
        self.put("tools/"+SCRIPT.name, source)
        self.commit()
        self.scan(2, "PSG-11 BLOCK", "--history", old, script=script)
        self.scan(0, "", "--ci", script=script)

    def test_control_history(self):
        self.put(".githooks/pre-push", "changed")
        self.commit()
        self.git("restore", "--source=HEAD^", "--staged", "--worktree", ".githooks")
        self.commit()
        self.scan(0, "", "--current")
        self.scan(2, "PSG-11 BLOCK", "--history", "main")

    def test_depth(self):
        self.put("d/"*128+"file", "safe")
        self.commit()
        self.scan(0, "", "--current")
        self.put("d/"*129+"file", "safe")
        self.commit()
        self.scan(2, "PSG-11 BLOCK", "--current")

    def test_report_limit(self):
        for i in range(510):
            (self.root/f"note{i}").write_text(SAMPLE)
        self.git("add", ".")
        out = self.scan(1, "Further details omitted")
        self.assertEqual(out.count("PSG-01 BLOCK"), 500)
        self.assertIn("findings 510 ", out)
        self.assertNotIn("note1", out)

    def test_metadata_only(self):
        self.env["GIT_AUTHOR_NAME"] = "Example"
        self.commit()
        out = self.scan(1, "PSG-08 BLOCK", "--current")
        self.assertEqual(out.count(" BLOCK "), 1)
        self.assertNotIn("Example", out)

    def test_link_only(self):
        (self.root/"link").symlink_to("a")
        self.git("add", "link")
        self.assertEqual(self.scan(1, "PSG-09 BLOCK").count(" BLOCK "), 1)


if __name__ == "__main__":
    unittest.main()
