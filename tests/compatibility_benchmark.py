"""Interleaved latency and separate GNU Time runs in private workspaces."""
import csv
import math
from pathlib import Path
import statistics
import sys
import tempfile
import time

from compatibility import HELP, VERSION, layout
from compat_support import complete, contract, invoke, menu, require

TIME = "/usr/bin/time"
WORKLOADS = (
    ("help", 0, ("--help",), HELP), ("version", 0, ("--version",), VERSION),
    ("empty", 0, (), None), ("menu250", 250, (), None),
    ("prompt250", 250, (), None), ("menu1000", 1000, (), None),
)
# Keep private dirty pages live through the residency check. The interpreter
# is the controlled fixture here, never a wrapper around a candidate.
PROBE = """
import sys
def anonymous():
    with open('/proc/self/status') as status:
        return next(int(line.split()[1]) for line in status if line.startswith('RssAnon:'))
before = anonymous()
pages = bytearray(int(sys.argv[1]) << 20)
pages[::4096] = b'x' * (len(pages) // 4096)
print(anonymous() - before, sum(pages[::4096]))
"""


def measure(exe, args, home, tools, root, **kwargs):
    # GNU Time starts its own child after exec. The Python parent's wait
    # accounting never supplies the candidate RSS.
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        report = Path(tmp)/"rss"
        command = ("-o", report, "-f", "%M %x", "--", exe, *args)
        result = invoke(TIME, home, tools, root, args=command, **kwargs)
        require(result[0] == 0 and report.stat().st_size <= 64, "GNU Time failed")
        peak, status = report.read_text().split()
        require(status == "0" and peak.isdecimal() and int(peak) > 0, "invalid GNU Time report")
        return result, int(peak)


def check_calibration(rows):
    complete([(int(r["parent_mib"]), int(r["fixture_mib"])) for r in rows],
             [(pad, size) for pad in (0, 32) for size in (2, 18)])
    peaks = []
    for row in rows:
        kib = int(row["fixture_mib"]) * 1024
        resident = int(row["resident_delta_kib"])
        peak = int(row["peak_kib"])
        require(abs(resident - kib) <= 1024 and peak >= resident, "fixture residency")
        peaks.append(peak)
    for low, high in (peaks[:2], peaks[2:]):
        require(12*1024 <= high - low <= 20*1024, "RSS sensitivity")
    require(all(abs(a-b) <= 4096 for a, b in zip(peaks[:2], peaks[2:])),
            "RSS affected by parent allocation")


def calibrate(root, evidence):
    path = evidence/"rss-calibration.csv"
    with path.open("x", buffering=1) as stream:
        writer = csv.writer(stream)
        writer.writerow(("parent_mib", "fixture_mib", "resident_delta_kib", "peak_kib"))
        for pad in (0, 32):
            pressure = bytearray(pad << 20)
            pressure[::4096] = b"p" * (len(pressure) // 4096)
            for size in (2, 18):
                result, peak = measure(sys.executable, ("-I", "-B", "-S", "-c", PROBE, str(size)),
                                       root, "", root, data=b"")
                resident = int(result[1].split()[0])
                contract(result, root, output=f"{resident} {size*256*120}\n".encode())
                writer.writerow((pad, size, resident, peak))
            del pressure
    with path.open() as stream:
        check_calibration(list(csv.DictReader(stream)))


def workloads(root):
    bash, native = layout(root/"app")
    asset = Path("assets/branding/terminal-banner.txt")
    target = root/"app"/asset
    target.parent.mkdir(parents=True)
    target.write_bytes(asset.read_bytes())
    tools = root/"tools"
    tools.mkdir()
    for name in ("stty", "readlink"):
        (tools/name).symlink_to("/usr/bin/"+name)
    home = root/"home"
    folders = [home/"DevStudio"/name for name in ("Projects/OpenSource", "Projects/Private", "Playground")]
    for folder in folders:
        folder.mkdir(parents=True)
    size = 0
    for workload, count, args, expected in WORKLOADS:
        for index in range(size, count):
            (folders[index % 3]/f"project-{index:06}").mkdir()
        size = count
        yield workload, count, args, expected, home, tools, (("bash", bash), ("rust", native))


def benchmark(root, writer, memory):
    for workload, count, args, expected, home, tools, pair in workloads(root):
        pty = workload == "prompt250"
        options = dict(columns=90, action=lambda *_: None,
                       prompt=f"Select a project [0-{count}] > ".encode()) if pty else {}
        stats = {"bash": [], "rust": []}
        for sample in (range(5) if memory else range(-5, 30)):
            reference = None
            for order, (label, exe) in enumerate(pair[::-1] if sample % 2 else pair):
                if memory:
                    result, value = measure(exe, args, home, tools, root, **options)
                else:
                    timing = {}
                    result = invoke(exe, home, tools, root, args=args, timing=timing, **options)
                    value = timing["prompt_ns" if pty else "ns"]
                contract(result, home, output=expected)
                if expected is None:
                    plain = menu(result[1], count)
                    require(plain.count(b"project-") == count, "incomplete workload")
                if reference is not None:
                    require(result == reference, "benchmark output mismatch")
                reference = result
                writer.writerow((workload, label, sample, order, value))
                if sample >= 0:
                    stats[label].append(value)
        for label, values in stats.items():
            if memory:
                print(workload, label, "median_peak_kib", statistics.median(values),
                      "max_peak_kib", max(values), flush=True)
                continue
            q1, _, q3 = statistics.quantiles(values, method="inclusive")
            print(workload, label, "median_ns", statistics.median(values),
                  "iqr_ns", q3-q1, "p95_ns", sorted(values)[math.ceil(.95*len(values))-1],
                  "min_ns", min(values), "max_ns", max(values), flush=True)
        if not memory:
            print("paired rust-bash median_ns", statistics.median(
                r-b for r, b in zip(stats["rust"], stats["bash"])))


def discovery(root, writer):
    exe = Path.cwd()/"target/release/examples/discovery_benchmark"
    for count in ("250", "1000"):
        for sample in range(5):
            result, peak = measure(exe, (count,), root, "", root, data=b"", seconds=15)
            contract(result, root)
            rows = list(csv.DictReader(result[1].decode().splitlines()))
            complete([(r["projects"], int(r["iteration"])) for r in rows],
                     [(count, i) for i in range(1, 51)])
            require(all(int(r["elapsed_ns"]) > 0 for r in rows), "invalid discovery result")
            writer.writerow(("core"+count, "rust", sample, 0, peak))


def main(evidence):
    print(time.get_clock_info("monotonic"))
    for name in ("loadavg", "limits"):
        try:
            print(name, (Path("/proc/loadavg") if name == "loadavg" else Path("/proc/self/limits")).read_text())
        except OSError:
            print(name, "unavailable")
    for memory, filename, metric in ((False, "samples.csv", "elapsed_ns"),
                                     (True, "memory.csv", "peak_kib")):
        with tempfile.TemporaryDirectory(dir=Path.cwd()/"target") as tmp:
            root = Path(tmp)
            if memory:
                calibrate(root, evidence)
            with (evidence/filename).open("x", buffering=1) as stream:
                writer = csv.writer(stream)
                writer.writerow(("workload", "candidate", "sample", "order", metric))
                benchmark(root, writer, memory)
                if memory:
                    discovery(root, writer)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
