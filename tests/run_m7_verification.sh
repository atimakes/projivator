#!/bin/bash
# Host entry point. Review this file and the pinned inputs before running.
set -euo pipefail
umask 077
export PATH=/usr/bin:/bin LC_ALL=C.UTF-8 GIT_OPTIONAL_LOCKS=0
unset CDPATH BASH_ENV ENV
block() {
    printf 'BLOCKED: %s\n' "$*" >&2
    exit 2
}
[[ $EUID != 0 && $(uname -m) == x86_64 ]] || block 'unprivileged Linux x86_64 required'
cd -P -- "$(dirname -- "${BASH_SOURCE[0]}")/.."
[[ $PWD == "$HOME/DevStudio/Projects/OpenSource/projivator" && $PWD == "$(git rev-parse --show-toplevel)" ]] || block 'repository root'
[[ -x /usr/bin/time ]] || block "GNU Time required"
for tool in git sha256sum bwrap timeout python3 shfmt shellcheck gcc findmnt mktemp cp sort diff; do
    command -v "$tool" >/dev/null || block "missing $tool"
done
base=94f06457f8fb833881d490a81741508a84767abf
runner=tests/run_m7_verification.sh
baseline() {
    [[ $(git branch --show-current) == main && $(git rev-parse HEAD) == "$base" ]] || block 'branch or HEAD'
    git diff --cached --quiet || block 'unexpected staged changes'
    git diff --check HEAD
    git diff --quiet HEAD -- bin tests/test-projivator.sh assets VERSION Cargo.toml Cargo.lock || block 'protected files'
    [[ -x bin/projivator && -x tests/test-projivator.sh && $(<VERSION) == 0.1.0-dev ]] || block 'launcher or version'
    diff -u <(printf '%s\n' "${changes[@]}" "$runner" | sort) <(
        {
            git diff --name-only HEAD
            git ls-files --others --exclude-standard
        } | sort
    ) || block 'unexpected working tree'
}
changes=(
    CHANGELOG.md docs/EDITOR-VALIDATION.md docs/NATIVE-COMPATIBILITY.md
    src/editor.rs tests/cli.rs tests/editor_launch.py tests/editor_validation.rs
    tests/fixtures/zed_mock.c tests/terminal_cli.py tests/compat_support.py
    tests/compatibility.py tests/compatibility_benchmark.py tests/compatibility_harness_test.py
    tests/compatibility_objectives.csv tests/compatibility_edges.py tests/m7_campaign.py
)
baseline
[[ -d target && ! -L target && -O target ]] || block 'unsafe or missing target'
git check-ignore -q target/m7-evidence/probe || block 'target not ignored'
out=$(mktemp -d "$PWD/target/m7-evidence.XXXXXXXX")
git check-ignore -q "$out/root/results/stages.csv" || block 'evidence not ignored'
printf 'Evidence: %s\n' "$out"
trap 'rc=$?; printf "exit=%s\n" "$rc" >"$out/status"; printf "M7 exit=%s evidence=%s\n" "$rc" "$out"' EXIT
cat >"$out/inputs.sha256" <<'HASHES'
0ac34bd9635934f72d253b11b387c382f5a0f47ada01924ac6a57650ff7a4092  CHANGELOG.md
1d866f0d726ceb71dc65b5831ffb3d3bdae537f5d7ed747789dc606de76cc274  Cargo.lock
3424b0f1130f10fb24f06499438f2f430aff59d94d4d9f91d64bd4fa84f4620d  Cargo.toml
c2ef39e09593cca70be98a0fb0ab435b53e2eb3c3d4e812cd7d43794eafa7728  VERSION
1fe7b9a099d4bbf1634d619ff7e13b787912660ab07602704f81fe3eea832acb  assets/branding/color-palette.json
e599192ba8d0e7562eaec27c6d8162882cf8e4b970e51ae350581f2a79fcc6c8  assets/branding/terminal-banner.txt
8120135329055b363e0560cbdee85bbcd66ad7cc0b58caf7df4cf8e70f7056a2  bin/projivator
c3a037809835b611cddf318527aa3c92c007aeb2c66d9553fa4b690d4f677fe2  docs/EDITOR-VALIDATION.md
2414c5fae7bdb150f9aec439a4b62d26e22873d4885e65222ef12306ed2aa7fc  docs/NATIVE-COMPATIBILITY.md
529230dbf69fcc53f720c3b79437f0450528bc9bccead0ba3588146be1be080f  examples/discovery_benchmark.rs
81d8119a55b353d43bb62873b8315f7889efa9bf8e0d17c9b94bc18b4cb90510  src/discovery.rs
c193898b7b6cd7f16b7fe4d7934a2529f2773cbb955ed33f7ed6594f117aa816  src/domain.rs
90966ed1b13665e4fedaed0958fcdfb9aec73dbf704550c1bb299e9af518b62f  src/editor.rs
13e5a4e0c0112d38e4e3ec95e935693c5720bf19b506c738931746897aa8d36b  src/lib.rs
7b88551aa56d9e8c15fd62ccf1e19faaf732b99c159bdd8e59e7dc5c1ec779c6  src/linux_fs.rs
abbb85d51824be47cb742b58338676fd820c113ba5e73a83925ff22819a9c984  src/main.rs
4ccfeef952745568a9c3b8b8d8678b3f99eaaf24eda32e581e0ae17393440125  src/presentation/branding.rs
86b2650a91710f076b6b1f0ad9e4cad7505565d9f5e1c988efdfc5758c9fff4d  src/presentation/mod.rs
0b35aa306702f48720a058b3bb569bc63901d1a928bef9c42df886ce1a7afe44  src/presentation/names.rs
3cb2ca7ab1fc23716566c10606cada5f80903ce7cfb1a29ea88af9ef5f4db1fd  src/presentation/selection.rs
e4a65d4318a80db1f83e4717506a885ff3bd1f652ddecbd718d2f72a77711115  src/terminal.rs
61c5fbe1ebdcdcb1e9ddd6a834c53b217db920e3309bc667e3c0957554106d8e  src/version.rs
3c1df5fff7787b247be8f839c37220fc70981728e32b77603f8c9493031e7aaf  tests/cli.rs
8f29ba74500afdf6bf6173aaea36e91555309657307483685f95463a23d48ff0  tests/compat_support.py
8dc3c82345cf2a51b447f6e2447f74ceb77733a00e2d57fb044e67f3c30fa978  tests/compatibility.py
148b8c17ff1757db1871bb68fd487b974b5941d085abc65fb4a93a3f44c97c4f  tests/compatibility_benchmark.py
99766c4c3789b115a6bebe3b56dd04be65472a9a980a5f2a9a847953202946bc  tests/compatibility_edges.py
c0e9955f52329ba4ce69c478d57dd6cd85d1f199135cdb939ab45b82ee4a1c36  tests/compatibility_harness_test.py
d005f429e75260d42bb7f7f5f76288078cf506dfe6d65737d539dfece2301d0b  tests/compatibility_objectives.csv
f33c08e57f08908a84956af8d6c171dbeeb91017e74e63327fc76efa14bad379  tests/discovery.rs
deaa16be7ea056f7bb6426742a508a357742f67a8a3bceb79a705f5fba400c96  tests/discovery_security.rs
02ae2cea1e7f0c470ba90fea10a264e6a0c6e6133cca6360e794c4de0f84d3fe  tests/editor_launch.py
ba2c4ea68f72f14462786377360594a5e35bd6fb51e18b01517f3f709d2bd0bb  tests/editor_validation.rs
94b17a3e829be14a39db412b42efa02ac1db35935165fba5e929ae9966e745ad  tests/fixtures/zed_mock.c
5702ec7e5a070902b566c3bd67f5c88139a32ebef925f8f0c6c5a42a05676a9a  tests/m7_campaign.py
086087b962b404597daadbf375819763c76b98e2d08fb2a4b68043645f4aa37a  tests/presentation.rs
1e656ac5dfda0b186094adc06e9a39c2d00f8e81fb505c33b1854e1d311797c8  tests/terminal_cli.py
86c48100de52c4d541d9f6c4d050c73f5e70d27eb24ecca5216c929e64d7a4ac  tests/test-projivator.sh
10ad9a8dafa5bb9b27bc96dd2d46ed20e364d810b8cf930d8ed2d8dcf48ed000  tests/workspace_resolution.rs
HASHES
sha256sum --strict -c "$out/inputs.sha256" >"$out/source-check" || block 'source mismatch'
sha256sum "$runner" >"$out/runner.sha256"
(
    cd -- "$HOME/DevStudio/Documentation/Projects/Projivator" || exit 2
    printf '%s  SHA256SUMS.txt\n' e934b829ee0d7edec51b66bbf73437e43db1b18ecaa035f5f988f38065e0ae29 | sha256sum --strict -c - || exit 2
    sha256sum --strict -c SHA256SUMS.txt
) >"$out/document-check" || block 'documentation mismatch'
[[ $(wc -l <"$out/document-check") == 45 ]] || block 'manifest count'
rust="$HOME/.rustup/toolchains/stable-x86_64-unknown-linux-gnu"
[[ -d $rust && ! -L $rust && -O $rust ]] || block 'expected local stable toolchain'
for tool in rustc cargo rustfmt clippy-driver cargo-clippy rustdoc; do
    [[ -x $rust/bin/$tool && -O $rust/bin/$tool ]] || block "missing/unowned $tool"
done
# Only read selected local metadata. No services, device serials or settings.
observe() {
    local key=$1 value
    shift
    if value=$("$@" 2>/dev/null) && [[ -n $value ]]; then
        printf '%s=%s\n' "$key" "$value"
    else
        printf '%s=unavailable\n' "$key"
    fi
}
{
    date -u
    git rev-parse HEAD
    cat VERSION
    uname -srm
    observe os grep '^PRETTY_NAME=' /etc/os-release
    observe cpu grep -m 1 '^model name' /proc/cpuinfo
    observe affinity grep '^Cpus_allowed_list:' /proc/self/status
    observe limits cat /proc/self/limits
    observe load_before cat /proc/loadavg
    observe governors sort -u /sys/devices/system/cpu/cpufreq/policy*/scaling_governor
    observe energy_preference sort -u /sys/devices/system/cpu/cpufreq/policy*/energy_performance_preference
    observe platform_profile cat /sys/firmware/acpi/platform_profile
    observe saved_power_profile grep '^ActiveProfile=' /var/lib/power-profiles-daemon/state.ini
    group=$(sed -n 's/^0:://p' /proc/self/cgroup) || group=
    if [[ $group == /* && $group != *..* && -e /sys/fs/cgroup/cgroup.controllers ]]; then
        dir=/sys/fs/cgroup${group%/}
        level=0
        while [[ $dir == /sys/fs/cgroup || $dir == /sys/fs/cgroup/* ]]; do
            for key in cpu.max cpuset.cpus.effective memory.max memory.high memory.swap.max pids.max io.max; do
                observe "cgroup_v2_level_${level}_$key" cat "$dir/$key"
            done
            dir=${dir%/*}
            ((++level))
        done
    else
        printf 'cgroup_v2=unavailable\n'
    fi
    observe storage findmnt -no MAJ:MIN,FSTYPE -T "$out"
    device=$(findmnt -no MAJ:MIN -T "$out") || device=
    if [[ $device =~ ^[0-9]+:[0-9]+$ && -e /sys/dev/block/$device ]]; then
        disk=/sys/dev/block/$device
        if [[ -e $disk/partition ]]; then disk=$disk/..; fi
        observe block_model cat "$disk/device/model"
        observe rotational cat "$disk/queue/rotational"
        observe logical_sector_bytes cat "$disk/queue/logical_block_size"
    else
        printf 'block_characteristics=unavailable\n'
    fi
    /usr/bin/time --version
    nproc
    grep '^MemTotal:' /proc/meminfo
    bwrap --version
    findmnt -no ID,FSTYPE -T /
    findmnt -no ID,FSTYPE -T "$out"
    findmnt -no ID,FSTYPE -T /tmp
    sha256sum "$rust"/bin/{cargo,rustc,rustfmt,clippy-driver} /usr/bin/{bash,gcc,python3,bwrap,time}
} >"$out/host"
[[ $(findmnt -no FSTYPE -T /) == ext4 && $(findmnt -no ID -T /) == "$(findmnt -no ID -T "$out")" ]] || block 'workspace mount'
[[ $(findmnt -no ID -T /tmp) != "$(findmnt -no ID -T /)" ]] || block 'separate reference /tmp required'
root=$out/root
mkdir -p "$root"/{usr,rust,proc,dev,tmp,home/test,work/target,results}
while read -r hash file; do
    [[ $hash =~ ^[0-9a-f]{64}$ && -f $file && ! -L $file ]] || block 'invalid source'
    cp --parents -- "$file" "$root/work/"
done <"$out/inputs.sha256"
cp --parents -- "$runner" "$root/work/"
(cd "$root/work" && sha256sum --strict -c "$out/inputs.sha256" && sha256sum --strict -c "$out/runner.sha256") >"$out/copy-check"
# The private tree itself is the ext4 root. No bind mount crosses a synthetic HOME.
# A PID namespace contains descendants even if a candidate creates a new session.
args=(
    --unshare-all --die-with-parent --new-session --cap-drop ALL
    --bind "$root" / --ro-bind /usr /usr --ro-bind "$rust" /rust
    --symlink usr/bin /bin --symlink usr/lib /lib --symlink usr/lib64 /lib64
    --dir /etc --dir /etc/alternatives
    --symlink /usr/bin/gcc /etc/alternatives/cc
    --proc /proc --dev /dev --size 67108864 --tmpfs /tmp --chdir /work
    --clearenv --setenv HOME /home/test --setenv PATH /rust/bin:/usr/bin:/bin
    --setenv LC_ALL C.UTF-8 --setenv SHELL /bin/bash --setenv TMPDIR /tmp
    --setenv CARGO_HOME /home/test/cargo --setenv CARGO_NET_OFFLINE true
    --setenv PYTHONDONTWRITEBYTECODE 1 --setenv PYTHONUNBUFFERED 1
    --setenv M7_HOST_PID_NS "$(readlink /proc/self/ns/pid)"
    --setenv M7_HOST_NET_NS "$(readlink /proc/self/ns/net)"
    --setenv M7_HOST_MNT_NS "$(readlink /proc/self/ns/mnt)"
)
rc=0
timeout -k 5 1800 env -i PATH=/usr/bin:/bin bwrap "${args[@]}" /usr/bin/python3 -B -s tests/m7_campaign.py \
    </dev/null >"$out/campaign.log" 2>&1 || rc=$?
observe load_after cat /proc/loadavg >>"$out/host"
cat "$out/campaign.log"
baseline
sha256sum --strict -c "$out/inputs.sha256" >"$out/post-check"
sha256sum --strict -c "$out/runner.sha256"
[[ -f $root/results/stages.csv && ! -L $root/results/stages.csv ]] || block 'namespace startup or campaign failed'
if [[ -f $root/results/deviations.csv ]]; then
    grep -v ',PASS,' "$root/results/deviations.csv" || true
fi
exit "$rc"
