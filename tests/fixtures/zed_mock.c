#define _GNU_SOURCE
#include <dirent.h>
#include <sys/stat.h>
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
    const char *home = getenv("HOME");
    if (!home) return 91;
    char path[4096], cwd[4096], descriptors[4096] = "";
    int n = snprintf(path, sizeof(path), "%s/calls", home);
    if (n < 0 || (size_t)n >= sizeof(path)) return 92;
    // Record attempts even when argv is wrong or the exclusive log exists.
    int count = open(path, O_APPEND | O_CREAT | O_WRONLY | O_CLOEXEC | O_NOFOLLOW, 0600);
    if (count < 0 || write(count, "+", 1) != 1 || close(count)) return 94;
    if (argc != 3 || strcmp(argv[1], "--new") != 0 || argv[2][0] != '/') return 90;
    DIR *dir = opendir("/proc/self/fd");
    if (!dir) return 93;
    size_t used = 0;
    errno = 0;
    struct dirent *entry;
    while ((entry = readdir(dir))) {
        int id = atoi(entry->d_name);
        if (id < 3 || id == dirfd(dir)) continue;
        n = snprintf(descriptors + used, sizeof(descriptors) - used, "%d,", id);
        if (n < 0 || (size_t)n >= sizeof(descriptors) - used) return 93;
        used += (size_t)n;
    }
    if (errno || closedir(dir)) return 93;
    struct stat expected, actual;
    int null_streams = stat("/dev/null", &expected) == 0;
    for (int i = 0; i < 3; i++)
        null_streams = null_streams && !fstat(i, &actual) && S_ISCHR(actual.st_mode)
            && actual.st_rdev == expected.st_rdev;
    n = snprintf(path, sizeof(path), "%s/m6-launch.log", home);
    if (n < 0 || (size_t)n >= sizeof(path) || !getcwd(cwd, sizeof(cwd))) return 92;
    int fd = open(path, O_WRONLY | O_CREAT | O_EXCL | O_NOFOLLOW | O_CLOEXEC, 0600);
    if (fd < 0) return 94;
    FILE *out = fdopen(fd, "wb");
    if (!out) { close(fd); return 95; }
    int ok = field(out, argv[0]) && field(out, argv[1]) && field(out, argv[2])
        && field(out, cwd) && field(out, home) && field(out, getenv("PATH"))
        && field(out, getenv("DISPLAY")) && field(out, getenv("WAYLAND_DISPLAY"))
        && field(out, getenv("XDG_RUNTIME_DIR")) && field(out, getenv("DBUS_SESSION_BUS_ADDRESS"))
        && field(out, getenv("LD_LIBRARY_PATH")) && field(out, getenv("SSH_AUTH_SOCK"))
        && field(out, getenv("PROJIVATOR_TEST_SECRET")) && field(out, getenv("GIT_CONFIG_COUNT"))
        && field(out, descriptors) && field(out, null_streams ? "null" : "other");
    if (fclose(out) || !ok) return 96;
    const char *base = strrchr(argv[2], '/') + 1;
    if (strcmp(base, "Fail") == 0) return 7;
    if (strcmp(base, "Signal") == 0) { raise(SIGTERM); return 8; }
    return 0;
}
