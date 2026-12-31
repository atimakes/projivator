"""Offline publication checks. Run with isolated Python (-I)."""
import hashlib
import json
import math
import os
from pathlib import Path
import re
import resource
import signal
import stat
from contextlib import contextmanager
import subprocess
import sys
from collections import Counter

POLICY_HASH = "529089146da954cac5410020df9c0807c47616a4a8387bdb0a44a5150c12131e"
POLICY = Path(__file__).with_name("publication_policy.json")
LIMIT = 16 * 1024 * 1024
TOTAL_LIMIT = 512 * 1024 * 1024
CONTROLS = {
    b"tools/publication_gate.py": b"100644",
    b"tools/publication_policy.json": b"100644",
    b".githooks/pre-commit": b"100755",
    b".githooks/pre-push": b"100755",
}
# Closed set of pre-introduction snapshots. Never extend for future commits.
LEGACY = set(b"""b106bceda584511c4605858d0441c1e4559c8338
084b7dc06eea94a055ea054e3d95edda68adb8e0
94f06457f8fb833881d490a81741508a84767abf
97ac45205ffe3cc5a35517dd2ebc4e7454a054bd
cc871b638c18afcb05bc28530c02f34b2fdfc314
649d731ce66947558dbf4b5245342747e16de894
be988923aa0a32e05cd5d76836e91fc320f2cc12
b84c8983a62a2e2fcce6fa9de4e400e7175d020b
98ec0ab28145fc5f6dffdbad661179adf95020a1
""".split())
ENV = dict(os.environ, GIT_NO_REPLACE_OBJECTS="1", GIT_NO_LAZY_FETCH="1",
           GIT_ALLOW_PROTOCOL="", GIT_TERMINAL_PROMPT="0", GIT_OPTIONAL_LOCKS="0")
GIT = ["git", "-c", "core.fsmonitor=false", "-c", "core.hooksPath=/dev/null"]
ACTIONS = {
    1: "Remove and rotate key or token",
    2: "Remove credentials and rotate exposed values",
    3: "Redact contact or personal path",
    4: "Review internal address or host",
    5: "Exclude private material",
    6: "Remove archive or unsupported binary",
    7: "Review size and provenance",
    8: "Verify both public identities",
    9: "Use safe paths and regular files",
    10: "Review opaque string",
    11: "Verify invocation, trusted policy, index and complete local objects",
    12: "Check push input and use branch updates only",
    13: "Restore reviewed graphic or audit new bytes",
    14: "Check documentation language and conflict markers",
}
PATTERNS = {
    1: rb"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----|(?:gh[pousr]_|github_pat_|sk-|xox[baprs]-)[\w-]{16,}|(?:AKIA|ASIA)[A-Z0-9]{16}",
    2: rb"""(?:password|passwd|pwd|secret|token|api[_-]?key|access[_-]?key)["']?\s*(?::|=(?!=))\s*(?:"[^"\r\n]+|'[^'\r\n]+|[^\s"']+)""",
    3: rb"(?<![\w.+%-])[\w.+%-]+@[\w.-]+\.[a-z]{2,}",
    4: rb"\b(?:10\.\d{1,3}|192\.168|172\.(?:1[6-9]|2\d|3[01]))\.\d{1,3}\.\d{1,3}\b|(?<![\w-])[\w-]+\.(?:lan|internal|local)(?![.\w])|(?:machine[_-]?id|hostname)\s*(?::|=(?!=))\s*\w+",
    14: rb"(?m)^(?:<<<<<<< |>>>>>>> )",
}
# Separate passes prevent one detector consuming another's input.
CHECKS = list(PATTERNS.items()) + [
    (2, rb"\b[a-z][\w+.-]{0,127}://[^/\s@]+@"),
    (3, rb"(?:(?<![\w./-])|file://(?:[\w.-]+)?)/(?:home/[^/\s]+|Users/[^/\s]+|root/)"),
    (3, rb"[a-z]:[\\/]Users[\\/][^\\/\s]+"),
]
PRIVATE = rb"(^|/)(?:\.env(?!\.example$)(?:\..*)?|\.secrets|\.publication|\.ai-sessions|private(?:[-_.].*)?|internal(?:[-_.].*)?|backups?|\.ssh|\.aws|\.codex|config/local|verification-output|publication-report[^/]*|publication_policy\.local\.json|(?:ai[-_]?sessions?|chatgpt|conversation)(?:[-_.].*)?|id_(?:rsa|ed25519)|[^/]+(?:~|\.(?:bak|old|orig|swp|pem|key|pfx|p12)))(?:/|$)"
ARCHIVE = rb"\.(?:zip|tar|gz|bz2|xz|7z|rar|tgz|zst|jar)$"


def require(condition):
    if not condition:
        raise ValueError()


def digest(data):
    return hashlib.sha256(data).hexdigest()


def snapshot(path, limit):
    before = path.lstat()
    require(stat.S_ISREG(before.st_mode) and before.st_size <= limit)
    with path.open("rb") as stream:
        raw = stream.read(limit+1)
        after = os.fstat(stream.fileno())

    def stamp(info):
        return info.st_dev, info.st_ino, info.st_ctime_ns, info.st_mtime_ns, info.st_size

    require(stamp(before) == stamp(after) and len(raw) == before.st_size)
    return raw, stamp(before)


def controls():
    result = {}
    for key, mode in CONTROLS.items():
        path = POLICY.parent.parent / key.decode()
        require(not path.parent.is_symlink())
        require(bool(path.stat().st_mode & 0o111) == (mode == b"100755"))
        result[key] = snapshot(path, 262144)
    return result


def unique(pairs):
    result = dict(pairs)
    require(len(result) == len(pairs))
    return result


def canonical(path):
    return re.fullmatch(r"[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)*", path) and all(
        part.lower() not in (".", "..", ".git") for part in path.split("/"))


def historical_controls(records):
    require(isinstance(records, list))
    ids, distributions, by_commit = set(), set(), {}
    for record in records:
        require(isinstance(record, dict) and set(record) == {
            "id", "controls", "commits", "justification", "review"})
        for key in ("id", "review"):
            require(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._/#-]{2,127}", record[key]))
        reason = record["justification"]
        require(isinstance(reason, str) and reason.isprintable() and len(reason.strip()) >= 12)
        files = record["controls"]
        require(isinstance(files, dict) and set(files) == {p.decode() for p in CONTROLS})
        expected = {}
        for path, mode in CONTROLS.items():
            item = files[path.decode()]
            require(isinstance(item, dict) and set(item) == {"mode", "sha256"})
            require(item["mode"] == mode.decode() and re.fullmatch("[a-f0-9]{64}", item["sha256"]))
            expected[path] = item["sha256"]
        signature = tuple(expected.items())
        require(record["id"] not in ids and signature not in distributions)
        ids.add(record["id"])
        distributions.add(signature)
        require(isinstance(record["commits"], list) and record["commits"])
        for commit in record["commits"]:
            require(re.fullmatch("[a-f0-9]{40}(?:[a-f0-9]{24})?", commit))
            oid = commit.encode()
            require(oid.strip(b"0") and oid not in LEGACY and oid not in by_commit)
            by_commit[oid] = expected
    return by_commit


def historical_identities(records, current):
    require(isinstance(records, list) and 0 < len(records) <= 128)
    ids, by_commit = set(), {}
    hashes = {digest(pair.encode()) for pair in current}
    for record in records:
        require(isinstance(record, dict) and set(record) == {
            "id", "review", "justification", "identity_sha256", "policy_email_offset", "commits"})
        for key in ("id", "review"):
            require(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._/#-]{2,127}", record[key]))
        reason = record["justification"]
        require(isinstance(reason, str) and reason.isprintable() and len(reason.strip()) >= 12)
        value = record["identity_sha256"]
        require(re.fullmatch("[a-f0-9]{64}", value) and value not in hashes)
        require(record["id"] not in ids)
        ids.add(record["id"])
        hashes.add(value)
        offset = record["policy_email_offset"]
        require(type(offset) is int and 0 <= offset < 262144)
        require(isinstance(record["commits"], list) and record["commits"])
        for commit in record["commits"]:
            require(re.fullmatch(r"[a-f0-9]{40}(?:[a-f0-9]{24})?", commit))
            oid = commit.encode()
            require(oid.strip(b"0") and oid not in by_commit and len(by_commit) < 4096)
            by_commit[oid] = value, offset
    return by_commit


def policy(raw):
    require(digest(raw) == POLICY_HASH)
    data = json.loads(raw.decode(), object_pairs_hook=unique)
    require(isinstance(data, dict) and set(data) == {
        "version", "identities", "assets", "exceptions", "synthetic", "historical_controls", "historical_identities"})
    require(type(data["version"]) is int and data["version"] == 2)
    ids = data["identities"]
    require(isinstance(ids, list) and 0 < len(ids) <= 128 and len(set(ids)) == len(ids))
    addresses = set()
    for identity in ids:
        require(identity.isprintable() and identity == identity.strip() and
                re.fullmatch(r"[^<>]+ <[0-9]+\+[\w-]+@users\.noreply\.github\.com>", identity))
        address = identity.split("<")[1].casefold()
        require(address not in addresses)
        addresses.add(address)
    require(isinstance(data["assets"], dict) and len(data["assets"]) == 7)
    for path, value in data["assets"].items():
        require(canonical(path) and path.startswith("assets/") and path.endswith((".png", ".svg")))
        require(re.fullmatch("[a-f0-9]{64}", value))
    for group in ("exceptions", "synthetic"):
        seen = set()
        require(isinstance(data[group], list))
        for item in data[group]:
            require(isinstance(item, dict))
            if group == "exceptions":
                require(set(item) == {"rule", "location", "fingerprint", "justification"})
                require(item["rule"] in ("PSG-04", "PSG-07", "PSG-10"))
                fields = ("location", "fingerprint")
                key = item["rule"], item["location"], item["fingerprint"]
            else:
                require(set(item) == {"rule", "path", "blob", "offset", "fingerprint",
                                      "justification", "review"})
                require(item["rule"] in ("PSG-02", "PSG-03"))
                require(canonical(item["path"]) and item["path"].startswith("tests/"))
                require(type(item["offset"]) is int and 0 <= item["offset"] < LIMIT)
                require(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._/#-]{2,127}", item["review"]))
                fields = ("blob", "fingerprint")
                key = item["path"], item["blob"], item["offset"]
            require(all(re.fullmatch("[a-f0-9]{64}", item[k]) for k in fields))
            reason = item["justification"]
            require(isinstance(reason, str) and reason.isprintable() and len(reason.strip()) >= 12)
            require(key not in seen)
            seen.add(key)
    return (data, historical_controls(data["historical_controls"]),
            historical_identities(data["historical_identities"], ids))


@contextmanager
def process(*args, stdin=subprocess.DEVNULL):
    with subprocess.Popen(GIT + list(args), env=ENV, stdin=stdin,
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as child:
        try:
            yield child
        finally:
            if child.poll() is None:
                child.kill()
                child.wait(timeout=5)


def git(*args, limit=65536):
    with process(*args) as child:
        raw = child.stdout.read(limit+1)
        require(len(raw) <= limit and child.wait(timeout=10) == 0)
        return raw


def literal(rule, path, checksum, match):
    header = f"PSG-literal-v1:{rule}:{path}:{checksum}:{match.start()}:"
    return rule, path, checksum, match.start(), digest(header.encode()+match.group())


def detections(data):
    for number, pattern in CHECKS:
        for match in re.finditer(pattern, data, re.I):
            if number not in (2, 3):
                yield number, None, False
                break
            email = pattern == PATTERNS[3] and not re.match(
                rb"[\w.-]", data[match.end():match.end()+1])
            yield number, match, email
    for match in re.finditer(rb"[a-zA-Z0-9+/=_-]{40,}", data):
        word = match.group()
        for start in range(0, len(word)-39, 64):
            sample = word[start:start+64]
            if len(set(sample)) >= 29:
                probs = [n / len(sample) for n in Counter(sample).values()]
                if -sum(p * math.log2(p) for p in probs) >= 4.7:
                    yield 10, None, False
                    return


def filter_findings(findings, identities, historical=None, approvals=None, path="", checksum=""):
    emails = {identity.split("<")[1][:-1].encode() for identity in identities}
    for number, match, email in findings:
        if email and (match.group() in emails or
                      (historical and historical.get(match.start()) == match.group())):
            continue
        if approvals and number in (2, 3) and literal(
                f"PSG-{number:02}", path, checksum, match) in approvals:
            continue
        yield number


def disclosures(data, identities, historical=None):
    return filter_findings(detections(data), identities, historical)


class Gate:
    def __init__(self):
        self.objects = Counter()
        self.counts = Counter()
        self.paths = 0
        self.blobs = {}
        self.commits = set()
        self.failure = 11
        self.total = 0
        self.invalid_controls = False
        self.policy_email = None

    def report(self, rules, path, checksum):
        location = digest(path)
        for number in sorted(set(rules)):
            rule = f"PSG-{number:02}"
            severity = {4: "REVIEW", 7: "REVIEW", 10: "REVIEW", 14: "WARN"}.get(number, "BLOCK")
            fp = digest(f"{rule}:{location}:{checksum}".encode())
            if severity == "REVIEW" and any(
                (x["rule"], x["location"], x["fingerprint"]) == (rule, location, fp)
                for x in self.config["exceptions"]
            ):
                severity = "APPROVED"
            self.counts[severity] += 1
            if sum(self.counts.values()) <= 500 or number in (11, 12):
                print(rule, severity, ACTIONS[number])
            elif sum(self.counts.values()) == 501:
                print("Further details omitted")

    def valid(self, oid):
        return re.fullmatch(rb"[0-9a-f]{%d}" % self.width, oid) and oid != self.zero

    def read(self, oid, kind):
        require(self.valid(oid))
        self.proc.stdin.write(oid+b"\n")
        self.proc.stdin.flush()
        stream = self.proc.stdout
        actual, typ, size = stream.readline(128).split()
        require(actual == oid and typ == kind and size.isdigit() and int(size) <= LIMIT)
        self.total += int(size)
        require(self.total <= TOTAL_LIMIT)
        data = stream.read(int(size))
        require(len(data) == int(size) and stream.read(1) == b"\n")
        header = kind+b" "+size+b"\0"
        require(hashlib.new(self.algorithm, header+data).hexdigest().encode() == oid)
        self.objects[kind.decode()] += 1
        require(sum(self.objects.values()) <= 200000)
        return data

    def blob(self, oid):
        key = oid
        if key not in self.blobs:
            data = self.read(oid, b"blob")
            checksum = digest(data)
            rules = set()
            if len(data) > 1048576:
                rules.add(7)
            try:
                decoded = data.decode()
                binary = bool(re.search(rb"[\x00-\x08\x0b\x0e-\x1f\x7f]", data))
                foreign = bool(re.search("[\u0400-\u052f\u4e00-\u9fff]{4}", decoded))
            except UnicodeError:
                binary, foreign = True, False
            png = data.startswith(b"\x89PNG")
            graphic = png or bool(re.search(rb"<(?:[\w.-]+:)?svg[\s/>]", data, re.I))
            # Cache raw detector matches only. Permissions depend on the occurrence.
            findings = () if binary else tuple(detections(data))
            if data.startswith((b"PK\x03\x04", b"PK\x05\x06", b"\x1f\x8b", b"Rar!", b"7z\xbc")) or data[257:262] == b"ustar":
                rules.add(6)
            self.blobs[key] = checksum, rules, binary, graphic, foreign, findings
        return self.blobs[key]

    def entry(self, path, mode, oid):
        self.paths += 1
        require(self.paths <= 500000 and len(path) <= 4096)
        self.total += len(path)
        require(self.total <= TOTAL_LIMIT)
        name = path.decode(errors="replace")
        rules = set(disclosures(path, self.config["identities"]))
        if (not name.isprintable() or "\ufffd" in name or b"\\" in path
                or any(c.lower() in (b"", b".", b"..", b".git") for c in path.split(b"/"))
                or mode not in (b"100644", b"100755", b"40000")):
            rules.add(9)
        if re.search(PRIVATE, path, re.I):
            rules.add(5)
        if re.search(ARCHIVE, path, re.I):
            rules.update((5, 6))
        checksum = oid.decode()
        if mode == b"40000":
            self.tree(path+b"/", oid)
        elif mode != b"160000":
            checksum, content, binary, graphic, foreign, findings = self.blob(oid)
            historical = None
            if (self.policy_email and path == b"tools/publication_policy.json"
                    and mode == CONTROLS[path] and checksum == self.policy_email[0]):
                historical = self.policy_email[1]
            rules.update(filter_findings(findings, self.config["identities"], historical,
                                         self.synthetic.get(name), name, checksum))
            rules.update(content)
            approved = self.config["assets"].get(name) == checksum
            if binary and not approved:
                rules.add(6)
            if (graphic or path.lower().endswith((b".svg", b".png"))) and not approved:
                rules.add(13)
            if foreign and path.lower().endswith((b".md", b".txt")):
                rules.add(14)
            if path in CONTROLS and mode == CONTROLS[path]:
                self.present[path] = checksum
        self.report(rules, path, checksum)

    def tree(self, prefix, oid):
        require(prefix.count(b"/") <= 128)
        raw = self.read(oid, b"tree")
        pos, previous, names = 0, b"", set()
        while pos < len(raw):
            end = raw.index(b"\0", pos)
            mode, name = raw[pos:end].split(b" ", 1)
            pos = end+1+self.width//2
            child = raw[end+1:pos].hex().encode()
            key = name + (b"/" if mode == b"40000" else b"")
            require(name and b"/" not in name and name not in names and key > previous)
            require(self.valid(child) and re.fullmatch(rb"[0-7]{5,6}", mode))
            previous = key
            names.add(name)
            self.entry(prefix+name, mode, child)

    def history(self, tips, current=False):
        if not current:
            require(git("rev-parse", "--is-shallow-repository") == b"false\n")
        pending = list(tips)
        while pending:
            oid = pending.pop()
            if oid in self.commits:
                continue
            self.commits.add(oid)
            raw = self.read(oid, b"commit")
            require(raw.count(b"\n") <= 200000)
            headers, _ = raw.split(b"\n\n", 1)
            lines = headers.split(b"\n")
            require(b"\0" not in raw and lines[0].startswith(b"tree "))
            raw.decode()
            i = 1
            while lines[i].startswith(b"parent "):
                parent = lines[i][7:]
                require(self.valid(parent))
                if not current:
                    require(len(pending) < 200000)
                    pending.append(parent)
                i += 1
            rules = set()
            previous = self.previous.get(oid)
            spans = {}
            start = sum(len(line)+1 for line in lines[:i])
            self.policy_email = None
            for field in (b"author", b"committer"):
                match = re.fullmatch(field+rb" ([^<>]+ <[^<>]*>) [0-9]+ [+-][0-9]{4}", lines[i])
                require(match)
                if previous:
                    if digest(match[1]) != previous[0]:
                        rules.add(8)
                    else:
                        email = match[1].split(b"<")[1][:-1]
                        spans[start + lines[i].index(b"<") + 1] = email
                elif match[1].decode() not in self.config["identities"]:
                    rules.add(8)
                start += len(lines[i])+1
                i += 1
            rules.update(disclosures(raw, self.config["identities"], spans))
            if previous and len(spans) == 2 and oid in self.historical and oid not in tips:
                policy_hash = self.historical[oid][b"tools/publication_policy.json"]
                self.policy_email = policy_hash, {previous[1]: next(iter(spans.values()))}
            for line in lines[i:]:
                require(line.startswith(b" ") or re.fullmatch(rb"(?!tree |parent |author |committer )[\w-]+ .+", line))
            self.report(rules, b"commit:"+oid, digest(raw))
            self.present = {}
            self.tree(b"", lines[0][5:])
            if oid in tips or oid not in LEGACY:
                expected = self.current if oid in tips else self.historical.get(oid, self.current)
                self.invalid_controls |= self.present != expected

    def staged(self):
        self.present = {}
        index = Path(os.fsdecode(git("rev-parse", "--git-path", "index")[:-1]))
        initial = snapshot(index, 4*LIMIT)
        header = initial[0][:12]
        require(len(header) == 12 and header[:4] == b"DIRC")
        require(int.from_bytes(header[4:8], "big") in (2, 3, 4))
        declared = int.from_bytes(header[8:], "big")
        require(not git("rev-parse", "--shared-index-path"))
        raw = git("ls-files", "--full-name", "--sparse", "-v", "--stage", "--debug",
                  "-z", "--", ":/", limit=4*LIMIT)
        files = set()
        pos = 0
        previous = b""
        while pos < len(raw):
            end = raw.index(b"\0", pos)
            header, path = raw[pos:end].split(b"\t", 1)
            require(path > previous and len(path) <= 4096 and path.count(b"/") <= 128)
            require(all(path[:m.start()] not in files for m in re.finditer(b"/", path)))
            files.add(path)
            previous = path
            flag, mode, oid, stage = header.split()
            require(self.valid(oid) and mode != b"40000")
            debug = DEBUG.match(raw, end+1)
            require(debug and flag == b"H" and stage == b"0" and mode != b"040000")
            pos = debug.end()
            self.entry(path, mode, oid)

        self.index_state = index, initial
        self.invalid_controls = len(files) != declared or self.present != self.current

    def updates(self):
        self.failure = 12
        raw = sys.stdin.buffer.read(1048577)
        require(len(raw) <= 1048576)
        require(raw and raw.count(b"\n") <= 1024)
        require(raw.endswith(b"\n"))
        tips, destinations = set(), set()
        for line in raw[:-1].split(b"\n"):
            src, new, dst, old = line.split(b" ")
            for ref in (src, dst):
                require(ref.startswith(b"refs/heads/"))
                git("check-ref-format", ref)
            require(self.valid(new) and (old == self.zero or self.valid(old)))
            require(dst not in destinations and git("show-ref", "--verify", "--hash", src) == new+b"\n")
            require(dst.decode().isprintable())
            self.report(disclosures(dst, self.config["identities"]), b"ref:"+dst, new.decode())
            destinations.add(dst)
            tips.add(new)
        self.failure = 11
        return tips

    def run(self, args):
        self.trusted = controls()
        self.config, self.historical, self.previous = policy(self.trusted[b"tools/publication_policy.json"][0])
        self.synthetic = {}
        for item in self.config["synthetic"]:
            self.synthetic.setdefault(item["path"], set()).add(tuple(
                item[k] for k in ("rule", "path", "blob", "offset", "fingerprint")))
        self.algorithm = git("rev-parse", "--show-object-format").strip().decode()
        require(self.algorithm in ("sha1", "sha256"))
        self.width = hashlib.new(self.algorithm).digest_size*2
        self.zero = b"0"*self.width
        self.current = {path: digest(value[0]) for path, value in self.trusted.items()}
        require(all(self.valid(oid) for oid in self.historical.keys() | self.previous.keys()))
        with process("cat-file", "--batch", stdin=subprocess.PIPE) as self.proc:
            if args == ["--staged"]:
                self.staged()
            elif args[0] == "--pre-push" and len(args) in (1, 3):
                tips = self.updates()
                self.history(tips)
            else:
                ref = "HEAD"
                if args[0] == "--history" and len(args) == 2:
                    ref = args[1]
                    if ref != "HEAD" and not self.valid(os.fsencode(ref)):
                        require(not ref.startswith("refs/") or ref.startswith("refs/heads/"))
                        if not ref.startswith("refs/heads/"):
                            ref = "refs/heads/"+ref
                        git("check-ref-format", ref)
                        ref = git("show-ref", "--verify", "--hash", ref).strip().decode()
                        require(self.valid(ref.encode()))
                else:
                    require(args in (["--current"], ["--ci"]))
                tip = git("rev-parse", "--verify", "--end-of-options", ref).strip()
                self.history({tip}, args == ["--current"])
            self.proc.stdin.close()
            require(self.proc.wait(timeout=10) == 0)
        if args == ["--staged"]:
            index, initial = self.index_state
            require(snapshot(index, 4*LIMIT) == initial)
        require(controls() == self.trusted and not self.invalid_controls)


DEBUG = re.compile(rb"(?:  [^\n]*\n){4}  size: \d+\tflags: 0\n")


def timeout(*_):
    raise TimeoutError()


def main(args):
    gate = Gate()
    scope = args[0] if args and args[0] in ("--current", "--history", "--ci", "--pre-push", "--staged") else "invalid"
    print("scope", scope)
    try:
        soft, hard = resource.getrlimit(resource.RLIMIT_AS)
        cap = 768*1024*1024
        resource.setrlimit(resource.RLIMIT_AS, (cap if soft < 0 else min(soft, cap), hard))
        if hasattr(signal, "SIGALRM"):
            signal.signal(signal.SIGALRM, timeout)
            signal.alarm(300)
        gate.run(args)
        result = int(bool(gate.counts["BLOCK"] or gate.counts["REVIEW"]))
    except (Exception, KeyboardInterrupt):
        signal.alarm(0)
        gate.report([gate.failure], b"inspection", scope)
        result = 2
    signal.alarm(0)
    print("objects", sum(gate.objects.values()), dict(gate.objects), "paths", gate.paths,
          "findings", sum(gate.counts.values()), dict(gate.counts), ("PASS", "BLOCK", "INCOMPLETE")[result])
    return result


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
