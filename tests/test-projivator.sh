#!/bin/bash
set -eu

launcher=$(readlink -f -- "${BASH_SOURCE[0]%/*}/../bin/projivator")
tmp=$(mktemp -d /tmp/projivator.XXXXXXXXXX)
readonly tmp
trap 'rm -rf -- "$tmp"' EXIT
cd "$tmp"
studio=$tmp/home/DevStudio
open=$studio/Projects/OpenSource
private=$studio/Projects/Private
play=$studio/Playground
mkdir -p "$open" "$private" "$play" bin outside/Forbidden
ln -s /usr/bin/readlink bin/readlink
ln -s "$launcher" bin/projivator
cat >bin/zed <<'MOCK'
#!/bin/bash
printf '%s\0' "$@" >> "$HOME/args"
exit "$MOCK_STATUS"
MOCK
chmod +x bin/zed
# The child can only find the fixture executables. Clear inherited shell hooks.
sandbox=(env -i --default-signal=INT HOME="$tmp/home" PATH="$tmp/bin" SHELL=/bin/bash TERM=xterm-256color MOCK_STATUS=0)
passed=0
failed=0
check() {
    local title=$1
    shift
    if "$@"; then
        printf 'PASS  %s\n' "$title"
        ((++passed))
    else
        printf 'FAIL  %s\n' "$title" >&2
        ((++failed))
    fi
}

run() {
    local input=$1
    shift
    : >home/args
    status=0
    printf '%s' "$input" | timeout 5 "${sandbox[@]}" "$@" >out 2>err || status=$?
    output=$(<out)
}

contains() {
    [[ $1 == *"$2"* ]]
}

launched() {
    [[ $status == 0 ]] && printf '%s\0' --new "$1" | cmp -s - home/args
}

no_launch() {
    [[ $status == "$1" && ! -s home/args ]]
}

run '' "$launcher"
check 'Empty categories' test "$(grep -c 'No projects found' out)" = 3
check 'EOF' no_launch 0
rmdir "$private"
run $'0\n' "$launcher"
check 'Missing category' grep -q 'Directory not found' out
check 'Exit via zero' no_launch 0
mkdir "$private" "$open/Zulu" "$open/Alpha" "$open/Beta Project" "$open/.hidden" "$open/Alpha/Nested" "$private/Portal" "$play/Demo"
touch "$open/File"
ln -s "$tmp/outside" "$open/Escape"
run $'2\n' "$launcher"
check 'Spaces and exact Zed arguments' launched "$open/Beta Project"
expected=$'  OpenSource\n    1   Alpha\n    2   Beta Project\n    3   Zulu\n\n  Private\n    4   Portal\n\n  Playground\n    5   Demo'
check 'Grouping, sorting, numbering and filtering' contains "$output" "$expected"
check 'Only five projects' grep -Fq '[0-5]' out
check 'Redirected output is plain' test "$output" = "${output//$'\e'/}"
run $'\nabc\n01\n-1\n1.5\n6\n99999999999999999999999\n$(touch injected)\n4\n' "$launcher"
check 'Reject invalid selections' test "$(grep -c 'Invalid selection' err)" = 8
check 'Retry across categories' launched "$private/Portal"
run $'0\n' "$launcher"
check 'Zero with available projects' no_launch 0
run '' "$launcher" --help
check 'Help' grep -q 'Usage: projivator' out
check 'Help exits without Zed' no_launch 0
IFS= read -r expected_version <"${launcher%/*}/../VERSION"
run '' "$tmp/bin/projivator" --version
check 'Version through symlink' test "$output" = "$expected_version"
check 'Version exits without Zed' no_launch 0

# Copy the launcher because it resolves symlinks before locating VERSION.
mkdir -p semver/bin
fixture="$tmp/semver/bin/projivator"
cp "$launcher" "$fixture"

version_matches() {
    no_launch 0 && [[ ! -s err ]] && printf '%s\n' "$1" | cmp -s - out
}

version_rejected() {
    no_launch 1 && [[ ! -s out ]] && grep -Fxq 'Missing or invalid VERSION file.' err
}

run '' "$fixture" --version
check 'Missing VERSION' version_rejected
for candidate in 0.0.0 0.1.0 0.1.0-dev 1.2.3 10.20.30 \
    1.0.0-alpha 1.0.0-alpha.1 1.0.0-beta.2 1.0.0-rc.1 1.0.0-0 \
    1.0.0-01a 1.0.0-alpha-beta 1.0.0+build.42 1.0.0+001 \
    1.0.0-rc.1+build.007 1.0.0-- 999999999999999999999.0.0; do
    printf '%s\n' "$candidate" >semver/VERSION
    run '' "$fixture" --version
    check "Accept $candidate" version_matches "$candidate"
done

for candidate in '' 1 1.2 1.2.3.4 v1.2.3 01.2.3 1.02.3 1.2.03 -1.2.3 \
    1.2.3- 1.2.3+ 1.2.3-01 1.2.3-alpha.01 1.2.3-alpha..1 1.2.3-alpha. \
    1.2.3+build..42 1.2.3+build+42 1.2.3-dev_test 1.2.3-ä ' 1.2.3' '1.2.3 ' 1.2.3/dev; do
    printf '%s\n' "$candidate" >semver/VERSION
    run '' "$fixture" --version
    check "Reject '$candidate'" version_rejected
done

: >semver/VERSION
run '' "$fixture" --version
check 'Empty VERSION' version_rejected
printf '1.2.3' >semver/VERSION
run '' "$fixture" --version
check 'Missing final LF' version_rejected
printf '1.2.3\r\n' >semver/VERSION
run '' "$fixture" --version
check 'CRLF in VERSION' version_rejected
printf '%s\n' "1.2.3-\$(echo injected >semver/injected)" >semver/VERSION
run '' "$fixture" --version
check 'Reject shell metacharacters' version_rejected
check 'No command execution' test ! -e semver/injected
printf '1.2.3-\e[2J\n' >semver/VERSION
run '' "$fixture" --version
check 'Reject terminal escape' version_rejected
check 'No terminal escape in diagnostic' test "$(<err)" = 'Missing or invalid VERSION file.'
run $'1\n' "$fixture"
check 'Invalid VERSION prevents menu and launch' version_rejected
run '' "$fixture" --help
check 'Help ignores invalid VERSION' no_launch 0
check 'Help still prints usage' grep -q 'Usage: projivator' out
run '' "$fixture" --bad
check 'Unknown option precedes validation' no_launch 2
for candidate in 0.1.0-dev 1.0.0+build.42; do
    printf '%s\n' "$candidate" >semver/VERSION
    run $'0\n' "$fixture"
    check "Menu shows $candidate" grep -Fxq "  Projivator   v$candidate" out
    check "Menu exits with $candidate" no_launch 0
done

run '' "$launcher" --bad
check 'Unknown option' no_launch 2
run $'5\n' MOCK_STATUS=7 "$launcher"
check 'Failed launch' test "$status" = 1
check 'Launch diagnostic' grep -q 'Failed to launch' err
mv bin/zed bin/mock
run $'1\n' "$launcher"
check 'Missing Zed' no_launch 127
mv bin/mock bin/zed

special=$'Zürich $HOME & ; * [x] "quote" \x27'
mkdir "$play/$special"
run $'6\n' "$tmp/bin/projivator"
check 'Unicode and shell metacharacters' launched "$play/$special"
control=$'zz\e[2J\n\r\t'
mkdir "$play/$control"
run $'7\n' "$launcher"
check 'Raw control bytes passed only to mock' launched "$play/$control"
check 'No terminal escape in name' test "$output" = "${output//$'\e'/}"
check 'Name stays on one line' grep -Fq '\n\r\t' out

for component in "$open" "$studio/Projects" "$studio"; do
    mv "$component" saved
    ln -s "$tmp/saved" "$component"
    run $'0\n' "$launcher"
    check "Reject symlink at ${component##*/}" test "$output" = "${output//Alpha/}"
    unlink "$component"
    mv saved "$component"
done

terminal() {
    printf '0\n' | timeout 5 "${sandbox[@]}" "$@" /usr/bin/script -qec projivator /dev/null >terminal.log
}
terminal COLORTERM=truecolor
check 'True-color terminal' grep -Fq $'\e[38;2;0;157;255m' terminal.log
for setting in NO_COLOR=1 TERM=dumb; do
    terminal "$setting"
    check "Menu in terminal with $setting" grep -q Projivator terminal.log
    check "Plain terminal with $setting" test "$(cat terminal.log)" = "$(tr -d '\033' <terminal.log)"
done

# Terminal tests run through the symlink with a controlled output size.
root=${launcher%/*}/..
asset=$root/assets/branding/terminal-banner.txt
palette=$root/assets/branding/color-palette.json
cat >bin/stty <<'MOCK'
#!/bin/bash
[[ $1 == size && -t 0 ]] || exit 1
printf '24 %s\n' "${MOCK_WIDTH:-0}"
MOCK
chmod +x bin/stty

run '' "$launcher" --help
check 'Application name' grep -Fxq Projivator out
check 'Application description' grep -Fxq 'Development Workspace Manager' out
check 'Slogan' grep -Fxq 'Navigate your development workspace.' out
check 'Plain help' test "$output" = "${output//$'\e'/}"
run '' "$launcher" --version
check 'Plain exact version' version_matches "$expected_version"

# Each new terminal assertion requires the prompt, a clean exit and no launch.
capture_menu() {
    : >home/args
    status=0
    terminal LC_ALL=C.UTF-8 MOCK_WIDTH="$1" "${@:2}" || status=$?
    screen=$(tr -d '\r' <terminal.log)
    plain=$(sed $'s/\033\\[[0-9;]*m//g;s/\r//g' terminal.log)
}

menu_ok() {
    no_launch 0 && contains "$plain" 'Select a project [0-' && contains "$plain" 'Alpha'
}

full_banner() {
    local expected
    expected=$(sed 's/^/  /' "$asset")
    menu_ok && contains "$plain" "$expected" &&
        contains "$plain" 'Development Workspace Manager' &&
        contains "$plain" 'Navigate your development workspace.'
}

compact_banner() {
    menu_ok && contains "$plain" '  Projivator' &&
        contains "$plain" 'Development Workspace Manager' &&
        contains "$plain" 'Navigate your development workspace.' &&
        [[ $plain != *[█║═╝╗╔╚]* ]]
}

simple_banner() {
    menu_ok && contains "$plain" $'\nProjivator\n' &&
        [[ $plain != *'Development Workspace Manager'* && $plain != *[█║═╝╗╔╚]* ]]
}

plain_menu() {
    menu_ok && [[ $screen != *$'\e'* ]]
}

capture_menu 120
check 'Symlink resolves original banner' full_banner
for cols in 120 90 89 60 45 44 20; do
    capture_menu "$cols"
    if ((cols >= 90)); then
        check "Full at $cols" full_banner
    elif ((cols >= 45)); then
        check "Compact at $cols" compact_banner
    else
        check "Simple at $cols" simple_banner
    fi
done
for cols in 0 abc 99999999999999999999999 '2+100'; do
    capture_menu "$cols" COLUMNS="$cols"
    check "Invalid width $cols" simple_banner
done
mv bin/stty bin/stty-mock
capture_menu 120
check 'Unknown width' simple_banner
capture_menu 120 COLUMNS=60
check 'COLUMNS when stty unavailable' compact_banner
mv bin/stty-mock bin/stty
capture_menu 44 COLUMNS=120
check 'Terminal size takes precedence' simple_banner
capture_menu 90 LC_ALL=C.UTF-8
check 'UTF-8 locale' full_banner
for loc in C POSIX ''; do
    capture_menu 90 LC_ALL="$loc"
    check "ASCII locale '$loc'" compact_banner
done
capture_menu 90 LC_ALL=C LC_CTYPE=C.UTF-8 LANG=C.UTF-8
check 'LC_ALL overrides UTF-8' compact_banner
capture_menu 90 LC_ALL= LC_CTYPE=C LANG=C.UTF-8
check 'LC_CTYPE overrides LANG' compact_banner

violet=$'\e[38;2;121;40;255m'
blue=$'\e[38;2;0;157;255m'
turquoise=$'\e[38;2;0;201;196m'
reset=$'\e[0m'
gradient_ok() {
    local row count=0
    full_banner || return 1
    while IFS= read -r row; do
        [[ $row == *[█║═╝╗╔╚]* ]] || continue
        [[ $row == "  $violet"*"$blue"*"$turquoise"?"$reset" ]] || return 1
        ((++count))
    done <<<"$screen"
    [[ $count == 6 ]]
}

palette_ok() {
    local name rgb r g b hex
    while IFS=: read -r name rgb; do
        IFS=';' read -r r g b <<<"$rgb"
        printf -v hex '#%02X%02X%02X' "$r" "$g" "$b"
        grep -Fq "\"$name\": \"$hex\"" "$palette" &&
            contains "$screen" $'\e[38;2;'"${rgb}m" || return 1
    done <<'COLORS'
Vibrant Violet:121;40;255
Electric Blue:0;157;255
Turquoise:0;201;196
Cyan:0;217;245
Silver Gray:169;175;188
Frost White:245;247;250
COLORS
}

for capability in truecolor 24bit; do
    capture_menu 90 COLORTERM="$capability"
    check "Gradient direction, endpoints and resets ($capability)" gradient_ok
done
check 'V001 color consistency' palette_ok
capture_menu 60 COLORTERM=truecolor
check 'Compact Electric Blue and reset' contains "$screen" "${blue}Projivator${reset}"
capture_menu 90 TERM=xterm-256color
check 'Indexed full banner' full_banner
indexed_gradient() {
    [[ $screen == *$'\e[38;5;99m'*$'\e[38;5;39m'*$'\e[38;5;44m'* && $screen != *$'\e[38;2;'* ]]
}
check 'Indexed gradient' indexed_gradient
capture_menu 90 TERM=xterm
check 'Basic ANSI banner' full_banner
check 'Basic violet, blue and cyan' grep -Eq $'\e\\[35m.*\e\\[34m.*\e\\[36m' terminal.log
for term in unknown ''; do
    capture_menu 90 TERM="$term"
    check "Unrecognized TERM '$term' is plain" plain_menu
done
for value in 1 0; do
    capture_menu 90 NO_COLOR="$value" COLORTERM=truecolor
    check "NO_COLOR=$value full" full_banner
    check "NO_COLOR=$value plain" plain_menu
done
capture_menu 90 TERM=dumb COLORTERM=truecolor
check 'Dumb terminal simple' simple_banner
check 'Dumb terminal plain' plain_menu
run $'0\n' COLORTERM=truecolor COLUMNS=120 "$launcher"
check 'Redirected stable version header' grep -Fxq "  Projivator   v$expected_version" out
check 'No redirected ANSI' test "$output" = "${output//$'\e'/}"
check 'Redirected menu exits cleanly' no_launch 0

# Keep stderr redirected while stdout is a terminal.
status=0
printf '1\n' | timeout 5 "${sandbox[@]}" MOCK_STATUS=7 COLORTERM=truecolor \
    /usr/bin/script -qec 'projivator 2>diagnostic' /dev/null >terminal.log || status=$?
check 'Failed launch with redirected stderr' test "$status" = 1
check 'Redirected diagnostic has no ANSI' grep -Fxq 'Failed to launch Zed.' diagnostic

# Exercise damaged assets only on a private copy.
mkdir -p branding/bin branding/assets/branding
cp "$launcher" branding/bin/projivator
cp "$root/VERSION" branding/VERSION
copy=$tmp/branding/bin/projivator
test_asset=branding/assets/branding/terminal-banner.txt
fixture_path="PATH=$tmp/branding/bin:$tmp/bin"
fallback() {
    capture_menu 90 "$fixture_path" NO_COLOR=1
    compact_banner && plain_menu && [[ $screen != *injected* && ! -e injected ]]
}

check 'Missing banner' fallback
run '' "$copy" --help
check 'Help without assets' grep -Fxq Projivator out
check 'Help without assets exits successfully' no_launch 0
run '' "$copy" --version
check 'Version without assets' version_matches "$expected_version"
run $'1\n' "$copy"
check 'Launch without assets' launched "$open/Alpha"
: >"$test_asset"
check 'Empty banner' fallback
head -n 5 "$asset" >"$test_asset"
check 'Incomplete banner never renders partially' fallback
cp "$asset" "$test_asset"
chmod 000 "$test_asset"
if [[ -r $test_asset ]]; then
    # Privileged users can read mode 000. Use an inaccessible file type.
    chmod 600 "$test_asset"
    mv "$test_asset" branding/saved
    mkdir "$test_asset"
    check 'Directory instead of banner' fallback
    rmdir "$test_asset"
else
    check 'Unreadable banner' fallback
    chmod 600 "$test_asset"
    mv "$test_asset" branding/saved
fi
ln -s "$tmp/branding/saved" "$test_asset"
check 'Banner symlink' fallback
unlink "$test_asset"
mv branding/assets/branding branding/real
cp "$asset" branding/real/terminal-banner.txt
ln -s "$tmp/branding/real" branding/assets/branding
check 'Branding directory symlink' fallback
unlink branding/assets/branding
mv branding/real branding/assets/branding
mkfifo branding/pipe
mv branding/pipe "$test_asset"
check 'FIFO rejected without blocking' fallback
mv "$test_asset" branding/pipe
printf '\e[2Jinjected\n' >"$test_asset"
check 'Terminal injection rejected' fallback
printf '%s\n' "\$(echo injected >injected)" >"$test_asset"
check 'Shell injection rejected' fallback
printf '%05000d\n' 0 >"$test_asset"
check 'Oversized banner' fallback
{
    head -c 100 "$asset"
    printf '\0'
    tail -c +101 "$asset"
} >"$test_asset"
check 'Embedded NUL rejected' fallback
cp "$asset" "$test_asset"
printf '\0' >>"$test_asset"
check 'Trailing NUL rejected' fallback
sed '6s/ /X/' "$asset" >"$test_asset"
check 'Invalid last row never renders partially' fallback
sed '6s/═/█/' "$asset" >"$test_asset"
check 'Substituted banner glyph' fallback
cp "$asset" "$test_asset"
capture_menu 90 "$fixture_path" COLORTERM=truecolor
check 'No palette file needed at runtime' gradient_ok

printf -v long_version '1.0.0+%0200d' 1
printf '%s\n' "$long_version" >branding/VERSION
run '' "$copy" --version
check 'Long version preserved exactly' version_matches "$long_version"
for cols in 45 90; do
    capture_menu "$cols" "$fixture_path"
    check "Long version omitted from $cols-column header" test "$plain" = "${plain//v1.0.0/}"
    check "Long version menu usable at $cols" menu_ok
done

# Wait for the prompt before changing the filesystem or sending SIGINT.
mkfifo input
exec 3<>input
start_menu() {
    : >home/args
    : >out
    "${sandbox[@]}" "$launcher" <input >out 2>err &
    pid=$!
    for ((i = 0; i < 200; i++)); do
        if grep -q 'Select a project' out; then return; fi
        sleep 0.01
    done
    kill "$pid" || true
    exit 1
}
start_menu
mv "$open/Alpha" saved
ln -s "$tmp/outside" "$open/Alpha"
printf '1\n' >&3
status=0
wait "$pid" || status=$?
check 'Revalidate after menu display' no_launch 1
start_menu
kill -INT "$pid"
status=0
wait "$pid" || status=$?
check 'Interrupt' no_launch 130
printf '%d passed, %d failed, 0 skipped\n' "$passed" "$failed"
((failed == 0))
