#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

_Static_assert(AT_EMPTY_PATH == 0x1000, "AT_EMPTY_PATH ABI");

static int field(FILE *out, const char *value) {
    if (value == NULL) value = "<unset>";
    return fwrite(value, 1, strlen(value) + 1, out) == strlen(value) + 1;
}
int main(int argc, char **argv) {
    if (argc != 3 || strcmp(argv[1], "--new") != 0 || argv[2][0] != '/') return 90;
    const char *home = getenv("HOME");
    if (!home) return 91;
    char path[4096], cwd[4096];
    int n = snprintf(path, sizeof(path), "%s/m6-launch.log", home);
    if (n < 0 || (size_t)n >= sizeof(path) || !getcwd(cwd, sizeof(cwd))) return 92;
    for (int fd = 3; fd < 256; fd++) {
        errno = 0;
        if (fcntl(fd, F_GETFD) != -1 || errno != EBADF) return 93;
    }
    int fd = open(path, O_WRONLY | O_CREAT | O_EXCL | O_NOFOLLOW | O_CLOEXEC, 0600);
    if (fd < 0) return 94;
    FILE *out = fdopen(fd, "wb");
    if (!out) { close(fd); return 95; }
    int ok = field(out, argv[0]) && field(out, argv[1]) && field(out, argv[2])
        && field(out, cwd) && field(out, home) && field(out, getenv("PATH"))
        && field(out, getenv("DISPLAY")) && field(out, getenv("WAYLAND_DISPLAY"))
        && field(out, getenv("XDG_RUNTIME_DIR")) && field(out, getenv("DBUS_SESSION_BUS_ADDRESS"))
        && field(out, getenv("LD_LIBRARY_PATH")) && field(out, getenv("SSH_AUTH_SOCK"))
        && field(out, getenv("PROJIVATOR_TEST_SECRET")) && field(out, getenv("GIT_CONFIG_COUNT"));
    if (fclose(out) || !ok) return 96;
    const char *base = strrchr(argv[2], '/') + 1;
    if (strcmp(base, "Fail") == 0) return 7;
    if (strcmp(base, "Signal") == 0) { raise(SIGTERM); return 8; }
    return 0;
}
