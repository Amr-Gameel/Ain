/* k32.c — الـ٢٩ دالة اللي المترجم بيستوردها من kernel32، فوق POSIX.
 *
 * للإقلاع بس: بتخلّي صورة ويندوز arm64 من المرحلة صفر (عن طريق pe_run.c)، أو
 * ناتج C بتاع المترجم نفسه مربوط أصلي، يشتغلوا على ماك/لينكس arm64.
 * المسارات بتيجي UTF-16 بفواصل ويندوز، وأي مسار داخل على النظام الـ'\\'
 * فيه بتبقى '/'. */
#define _DARWIN_C_SOURCE
#define _GNU_SOURCE
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include <signal.h>
#include <spawn.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

extern char **environ;
typedef uint16_t wch;
typedef int32_t BOOL;

#define ERROR_FILE_NOT_FOUND 2
#define ERROR_PATH_NOT_FOUND 3
#define ERROR_ACCESS_DENIED 5
#define ERROR_INVALID_HANDLE 6
#define ERROR_NOT_ENOUGH_MEMORY 8
#define ERROR_NO_MORE_FILES 18
#define ERROR_FILE_EXISTS 80
#define ERROR_INVALID_PARAMETER 87
#define ERROR_BROKEN_PIPE 109
#define ERROR_ENVVAR_NOT_FOUND 203

static __thread uint32_t last_error;

static uint32_t err_from_errno(int e) {
    switch (e) {
    case ENOENT: return ERROR_FILE_NOT_FOUND;
    case ENOTDIR: return ERROR_PATH_NOT_FOUND;
    case EACCES: case EPERM: case EISDIR: case EROFS: return ERROR_ACCESS_DENIED;
    case EEXIST: return ERROR_FILE_EXISTS;
    case ENOMEM: return ERROR_NOT_ENOUGH_MEMORY;
    case EBADF: return ERROR_INVALID_HANDLE;
    case EPIPE: return ERROR_BROKEN_PIPE;
    default: return ERROR_INVALID_PARAMETER;
    }
}
static void set_errno_err(void) { last_error = err_from_errno(errno); }

/* ───────────── UTF-16 ↔ UTF-8 ───────────── */

static size_t wlen(const wch *s) { size_t n = 0; while (s[n]) n++; return n; }

/* UTF-8 في malloc؛ ولو `path` الـ'\\' بتبقى '/'. */
static char *to_utf8(const wch *s, size_t n, int path) {
    char *o = malloc(n * 3 + 1), *p = o;
    for (size_t i = 0; i < n; i++) {
        uint32_t c = s[i];
        if (c >= 0xD800 && c <= 0xDBFF && i + 1 < n && s[i + 1] >= 0xDC00 && s[i + 1] <= 0xDFFF) {
            c = 0x10000 + ((c - 0xD800) << 10) + (s[i + 1] - 0xDC00); i++;
        } else if (c >= 0xD800 && c <= 0xDFFF) c = 0xFFFD;
        if (path && c == '\\') c = '/';
        if (c < 0x80) *p++ = (char)c;
        else if (c < 0x800) { *p++ = 0xC0 | c >> 6; *p++ = 0x80 | (c & 63); }
        else if (c < 0x10000) { *p++ = 0xE0 | c >> 12; *p++ = 0x80 | (c >> 6 & 63); *p++ = 0x80 | (c & 63); }
        else { *p++ = 0xF0 | c >> 18; *p++ = 0x80 | (c >> 12 & 63); *p++ = 0x80 | (c >> 6 & 63); *p++ = 0x80 | (c & 63); }
    }
    *p = 0;
    return o;
}
static char *wpath(const wch *s) { return to_utf8(s, wlen(s), 1); }

/* UTF-8 ← UTF-16 في `out` (سعته `cap` وحدة)؛ بترجّع عدد الوحدات من غير الصفر. */
static size_t to_utf16(const char *s, wch *out, size_t cap) {
    const unsigned char *u = (const unsigned char *)s;
    size_t k = 0;
    while (*u) {
        uint32_t c; int n;
        if (*u < 0x80) { c = *u; n = 1; }
        else if ((*u & 0xE0) == 0xC0) { c = *u & 0x1F; n = 2; }
        else if ((*u & 0xF0) == 0xE0) { c = *u & 0x0F; n = 3; }
        else if ((*u & 0xF8) == 0xF0) { c = *u & 0x07; n = 4; }
        else { c = 0xFFFD; n = 1; }
        for (int j = 1; j < n; j++) {
            if ((u[j] & 0xC0) != 0x80) { c = 0xFFFD; n = j; break; }
            c = c << 6 | (u[j] & 63);
        }
        u += n;
        if (c >= 0x10000) {
            if (out && k + 1 < cap) { out[k] = 0xD800 + ((c - 0x10000) >> 10); out[k + 1] = 0xDC00 + ((c - 0x10000) & 0x3FF); }
            k += 2;
        } else {
            if (out && k < cap) out[k] = (wch)c;
            k += 1;
        }
    }
    return k;
}

/* اصطلاح Win32 لنسخ نص للنادي: لو نجح ← الطول من غير الصفر؛
 * لو المخزن صغير ← المقاس المطلوب بالصفر. */
static uint32_t put_w(const char *s, wch *buf, uint32_t cap) {
    size_t n = to_utf16(s, NULL, 0);
    if (n + 1 > cap) return (uint32_t)(n + 1);
    to_utf16(s, buf, cap);
    buf[n] = 0;
    return (uint32_t)n;
}

/* ───────────── المقابض ───────────── */

enum { H_FD = 1, H_PROC = 2 };
typedef struct { int kind, fd; pid_t pid; int done, code; } handle;
static handle std_h[3] = { { H_FD, 0 }, { H_FD, 1 }, { H_FD, 2 } };
#define INVALID_HANDLE ((void *)(intptr_t)-1)

static handle *H(void *h) {
    return (h == NULL || h == INVALID_HANDLE) ? NULL : (handle *)h;
}

void *GetStdHandle(uint32_t n) {
    switch ((int32_t)n) {
    case -10: return &std_h[0];
    case -11: return &std_h[1];
    case -12: return &std_h[2];
    }
    last_error = ERROR_INVALID_HANDLE;
    return INVALID_HANDLE;
}

BOOL WriteFile(void *h, const void *src, uint32_t n, uint32_t *done, void *ov) {
    (void)ov;
    handle *x = H(h);
    if (done) *done = 0;
    if (!x || x->kind != H_FD) { last_error = ERROR_INVALID_HANDLE; return 0; }
    const char *p = src;
    uint32_t left = n;
    while (left) {
        ssize_t w = write(x->fd, p, left);
        if (w < 0) { if (errno == EINTR) continue; set_errno_err(); return 0; }
        p += w; left -= (uint32_t)w;
    }
    if (done) *done = n;
    return 1;
}

BOOL ReadFile(void *h, void *dst, uint32_t n, uint32_t *done, void *ov) {
    (void)ov;
    handle *x = H(h);
    if (done) *done = 0;
    if (!x || x->kind != H_FD) { last_error = ERROR_INVALID_HANDLE; return 0; }
    ssize_t r;
    do r = read(x->fd, dst, n); while (r < 0 && errno == EINTR);
    if (r < 0) { set_errno_err(); return 0; }
    if (done) *done = (uint32_t)r;
    return 1;
}

void *CreateFileW(const wch *wp, uint32_t access, uint32_t share, void *sec,
                  uint32_t disp, uint32_t attrs, void *tmpl) {
    (void)share; (void)sec; (void)attrs; (void)tmpl;
    char *p = wpath(wp);
    int fl = 0;
    int rd = (access & 0x80000000u) != 0, wr = (access & 0x40000000u) != 0;
    fl = rd && wr ? O_RDWR : wr ? O_WRONLY : O_RDONLY;
    switch (disp) {
    case 1: fl |= O_CREAT | O_EXCL; break;   /* CREATE_NEW */
    case 2: fl |= O_CREAT | O_TRUNC; break;  /* CREATE_ALWAYS */
    case 3: break;                           /* OPEN_EXISTING */
    case 4: fl |= O_CREAT; break;            /* OPEN_ALWAYS */
    case 5: fl |= O_TRUNC; break;            /* TRUNCATE_EXISTING */
    default: free(p); last_error = ERROR_INVALID_PARAMETER; return INVALID_HANDLE;
    }
    int fd = open(p, fl | O_CLOEXEC, 0644);
    if (fd >= 0) {
        struct stat st;
        if (fstat(fd, &st) == 0 && S_ISDIR(st.st_mode)) { close(fd); fd = -1; errno = EACCES; }
    }
    if (fd < 0) {
        int e = errno;
        set_errno_err();
        if (e == ENOENT) {                   /* ويندوز بيفرّق لو المجلد الأب مش موجود */
            char *slash = strrchr(p, '/');
            if (slash && slash != p) {
                *slash = 0;
                struct stat st;
                if (stat(p, &st) != 0) last_error = ERROR_PATH_NOT_FOUND;
            }
        }
        free(p);
        return INVALID_HANDLE;
    }
    free(p);
    handle *x = calloc(1, sizeof *x);
    x->kind = H_FD; x->fd = fd;
    return x;
}

BOOL CloseHandle(void *h) {
    handle *x = H(h);
    if (!x) { last_error = ERROR_INVALID_HANDLE; return 0; }
    if (x >= std_h && x < std_h + 3) return 1;
    if (x->kind == H_FD) close(x->fd);
    free(x);
    return 1;
}

BOOL GetFileSizeEx(void *h, int64_t *size) {
    handle *x = H(h);
    struct stat st;
    if (!x || x->kind != H_FD) { last_error = ERROR_INVALID_HANDLE; return 0; }
    if (fstat(x->fd, &st) != 0) { set_errno_err(); return 0; }
    if (size) *size = st.st_size;
    return 1;
}

BOOL DeleteFileW(const wch *wp) {
    char *p = wpath(wp);
    int r = unlink(p);
    if (r != 0) set_errno_err();
    free(p);
    return r == 0;
}

uint32_t GetFileAttributesW(const wch *wp) {
    char *p = wpath(wp);
    struct stat st;
    int r = stat(p, &st);
    free(p);
    if (r != 0) { set_errno_err(); return 0xFFFFFFFFu; }
    return S_ISDIR(st.st_mode) ? 0x10 : 0x80;
}

/* ───────────── الذاكرة ───────────── */

typedef struct region { void *addr; size_t size; struct region *next; } region;
static region *regions;

void *VirtualAlloc(void *addr, size_t size, uint32_t type, uint32_t prot) {
    (void)prot;
    if (size == 0) { last_error = ERROR_INVALID_PARAMETER; return NULL; }
    if (addr) {
        /* التزام جوه حجز موجود: متخطط قراية وكتابة من الأول */
        for (region *r = regions; r; r = r->next)
            if ((char *)addr >= (char *)r->addr && (char *)addr + size <= (char *)r->addr + r->size)
                return addr;
        if (!(type & 0x2000)) { last_error = ERROR_INVALID_PARAMETER; return NULL; }
    }
    void *p = mmap(addr, size, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANON, -1, 0);
    if (p == MAP_FAILED) { last_error = ERROR_NOT_ENOUGH_MEMORY; return NULL; }
    if (addr && p != addr) { munmap(p, size); last_error = ERROR_INVALID_PARAMETER; return NULL; }
    region *r = malloc(sizeof *r);
    r->addr = p; r->size = size; r->next = regions; regions = r;
    return p;
}

BOOL VirtualFree(void *addr, size_t size, uint32_t type) {
    if (type & 0x8000) {                     /* MEM_RELEASE: الحجز كله */
        for (region **pr = &regions; *pr; pr = &(*pr)->next)
            if ((*pr)->addr == addr) {
                region *r = *pr;
                munmap(r->addr, r->size);
                *pr = r->next;
                free(r);
                return 1;
            }
        last_error = ERROR_INVALID_PARAMETER;
        return 0;
    }
    if (type & 0x4000) {                     /* MEM_DECOMMIT: الصفحات تتساب والمدى يفضل */
        madvise(addr, size, MADV_FREE);
        return 1;
    }
    last_error = ERROR_INVALID_PARAMETER;
    return 0;
}

/* ───────────── العملية والوقت والبيئة ───────────── */

void ExitProcess(uint32_t code) {
    fflush(NULL);
    _exit((int)code);
}

uint32_t GetLastError(void) { return last_error; }

static wch *cmdline;

static void quote_arg(char **o, size_t *len, size_t *cap, const char *s) {
    /* قواعد CommandLineToArgvW اللي منصة.ضيف_وسيط بتكتب بيها */
    size_t need = strlen(s) * 2 + 4;
    if (*len + need + 1 > *cap) { *cap = (*len + need + 1) * 2; *o = realloc(*o, *cap); }
    char *p = *o + *len;
    int plain = *s != 0;
    for (const char *c = s; *c; c++)
        if (*c == ' ' || *c == '\t' || *c == '"' || *c == '\n' || *c == '\r') plain = 0;
    if (plain) { strcpy(p, s); *len += strlen(s); return; }
    *p++ = '"';
    size_t bs = 0;
    for (const char *c = s; *c; c++) {
        if (*c == '\\') { bs++; continue; }
        if (*c == '"') { for (size_t i = 0; i < bs * 2 + 1; i++) *p++ = '\\'; bs = 0; *p++ = '"'; continue; }
        for (size_t i = 0; i < bs; i++) *p++ = '\\';
        bs = 0;
        *p++ = *c;
    }
    for (size_t i = 0; i < bs * 2; i++) *p++ = '\\';
    *p++ = '"';
    *len = (size_t)(p - *o);
}

/* argv[0] هو البرنامج بالاسم اللي ويندوز كان هيدّيه. */
void k32_set_args(int argc, char **argv) {
    size_t len = 0, cap = 256;
    char *o = malloc(cap);
    for (int i = 0; i < argc; i++) {
        if (i) { if (len + 2 > cap) { cap *= 2; o = realloc(o, cap); } o[len++] = ' '; }
        quote_arg(&o, &len, &cap, argv[i]);
    }
    o[len] = 0;
    size_t n = to_utf16(o, NULL, 0);
    cmdline = malloc((n + 1) * sizeof(wch));
    to_utf16(o, cmdline, n + 1);
    cmdline[n] = 0;
    free(o);
}

wch *GetCommandLineW(void) {
    static wch empty[1];
    return cmdline ? cmdline : empty;
}

BOOL QueryPerformanceCounter(int64_t *c) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    if (c) *c = (int64_t)ts.tv_sec * 1000000000 + ts.tv_nsec;
    return 1;
}

BOOL QueryPerformanceFrequency(int64_t *f) {
    if (f) *f = 1000000000;
    return 1;
}

void Sleep(uint32_t ms) {
    struct timespec ts = { ms / 1000, (long)(ms % 1000) * 1000000 };
    while (nanosleep(&ts, &ts) != 0 && errno == EINTR) {}
}

BOOL IsDebuggerPresent(void) { return 0; }

/* لما تفشل المكتبة بتكتب بايتات UTF-8 بـWriteFile. */
BOOL GetConsoleMode(void *h, uint32_t *mode) {
    (void)h;
    if (mode) *mode = 0;
    last_error = ERROR_INVALID_HANDLE;
    return 0;
}

BOOL WriteConsoleW(void *h, const wch *src, uint32_t n, uint32_t *done, void *r) {
    (void)r;
    char *s = to_utf8(src, n, 0);
    uint32_t w;
    BOOL ok = WriteFile(h, s, (uint32_t)strlen(s), &w, NULL);
    free(s);
    if (done) *done = ok ? n : 0;
    return ok;
}

static char *module_path;
void k32_set_module(const char *p) { module_path = strdup(p); }

uint32_t GetModuleFileNameW(void *mod, wch *buf, uint32_t cap) {
    (void)mod;
    if (!module_path) { last_error = ERROR_FILE_NOT_FOUND; return 0; }
    size_t n = to_utf16(module_path, NULL, 0);
    if (n + 1 > cap) {                       /* بيقصّ وبيرجّع cap */
        if (cap) { to_utf16(module_path, buf, cap); buf[cap - 1] = 0; }
        last_error = 122;
        return cap;
    }
    return put_w(module_path, buf, cap);
}

uint32_t GetEnvironmentVariableW(const wch *name, wch *buf, uint32_t cap) {
    char *n = to_utf8(name, wlen(name), 0);
    const char *v = getenv(n);
    free(n);
    if (!v) { last_error = ERROR_ENVVAR_NOT_FOUND; return 0; }
    return put_w(v, buf, cap);
}

/* بالحروف زي ويندوز: بيوصل بالمجلد الحالي وبيطوي «.» و«..». */
uint32_t GetFullPathNameW(const wch *wp, uint32_t cap, wch *buf, wch **filepart) {
    char *p = wpath(wp);
    char cwd[PATH_MAX];
    size_t need = strlen(p) + PATH_MAX + 2;
    char *full = malloc(need);
    if (p[0] == '/') strcpy(full, p);
    else {
        if (!getcwd(cwd, sizeof cwd)) { free(p); free(full); set_errno_err(); return 0; }
        snprintf(full, need, "%s/%s", cwd, p);
    }
    free(p);
    /* طي الأجزاء */
    char *out = malloc(strlen(full) + 2);
    size_t o = 0;
    char *save = NULL;
    int trailing = full[strlen(full) - 1] == '/';
    for (char *c = strtok_r(full, "/", &save); c; c = strtok_r(NULL, "/", &save)) {
        if (!strcmp(c, ".")) continue;
        if (!strcmp(c, "..")) { while (o > 0 && out[--o] != '/') {} continue; }
        out[o++] = '/';
        strcpy(out + o, c);
        o += strlen(c);
    }
    if (o == 0 || trailing) out[o++] = '/';
    out[o] = 0;
    free(full);
    uint32_t r = put_w(out, buf, cap);
    if (filepart) {
        *filepart = NULL;
        if (r < cap) {
            for (uint32_t i = r; i > 0; i--) if (buf[i - 1] == '/') { *filepart = buf[i] ? &buf[i] : NULL; break; }
        }
    }
    free(out);
    return r;
}

uint32_t GetTempPathW(uint32_t cap, wch *buf) {
    const char *t = getenv("TMPDIR");
    if (!t || !*t) t = "/tmp/";
    char tmp[PATH_MAX];
    snprintf(tmp, sizeof tmp, "%s%s", t, t[strlen(t) - 1] == '/' ? "" : "/");
    return put_w(tmp, buf, cap);
}

uint32_t GetCurrentProcessId(void) { return (uint32_t)getpid(); }

/* ───────────── CreateProcessW ───────────── */

/* CommandLineToArgvW: argv[0] لحد أول مسافة (الاقتباس بيجمّع ومفيش هروب)،
 * وبعده قواعد الشرطة المايلة والاقتباس المعروفة. */
static char **split_cmdline(const char *s, int *argc) {
    size_t cap = 8; int n = 0;
    char **v = malloc(cap * sizeof *v);
    char *buf = malloc(strlen(s) + 1);
    const char *c = s;
    /* argv[0] */
    size_t k = 0; int q = 0;
    while (*c && (q || (*c != ' ' && *c != '\t'))) { if (*c == '"') q = !q; else buf[k++] = *c; c++; }
    buf[k] = 0; v[n++] = strdup(buf);
    for (;;) {
        while (*c == ' ' || *c == '\t') c++;
        if (!*c) break;
        k = 0; q = 0;
        while (*c && (q || (*c != ' ' && *c != '\t'))) {
            if (*c == '\\') {
                size_t bs = 0;
                while (*c == '\\') { bs++; c++; }
                if (*c == '"') {
                    for (size_t i = 0; i < bs / 2; i++) buf[k++] = '\\';
                    if (bs % 2) { buf[k++] = '"'; c++; }
                } else for (size_t i = 0; i < bs; i++) buf[k++] = '\\';
                continue;
            }
            if (*c == '"') {
                if (q && c[1] == '"') { buf[k++] = '"'; c += 2; continue; }
                q = !q; c++; continue;
            }
            buf[k++] = *c++;
        }
        buf[k] = 0;
        if ((size_t)n + 2 > cap) { cap *= 2; v = realloc(v, cap * sizeof *v); }
        v[n++] = strdup(buf);
    }
    v[n] = NULL;
    free(buf);
    *argc = n;
    return v;
}

typedef struct { void *process, *thread; uint32_t pid, tid; } proc_info;

BOOL CreateProcessW(const wch *app, wch *cmd, void *psec, void *tsec, BOOL inherit,
                    uint32_t flags, void *env, const wch *dir, void *startup, proc_info *out) {
    (void)psec; (void)tsec; (void)inherit; (void)flags; (void)env; (void)startup;
    char *line = to_utf8(cmd, wlen(cmd), 0);
    int argc;
    char **argv = split_cmdline(line, &argc);
    free(line);
    char *prog = app ? wpath(app) : strdup(argv[0]);
    for (char *c = prog; *c; c++) if (*c == '\\') *c = '/';
    free(argv[0]);
    argv[0] = strdup(prog);

    /* صورة ويندوز بترجع تعدّي من المحمّل اللي شغّلنا. */
    char **run = argv;
    char **wrapped = NULL;
    char *loader = getenv("K32_PE_LOADER");
    FILE *f = fopen(prog, "rb");
    if (f) {
        char mz[2] = { 0 };
        if (fread(mz, 1, 2, f) == 2 && mz[0] == 'M' && mz[1] == 'Z' && loader) {
            wrapped = malloc(((size_t)argc + 2) * sizeof *wrapped);
            wrapped[0] = loader;
            for (int i = 0; i < argc; i++) wrapped[i + 1] = argv[i];
            wrapped[argc + 1] = NULL;
            run = wrapped;
        }
        fclose(f);
    }
    posix_spawn_file_actions_t fa;
    posix_spawn_file_actions_init(&fa);
    char *d = dir ? wpath(dir) : NULL;
#ifdef __APPLE__
    if (d) posix_spawn_file_actions_addchdir_np(&fa, d);
#endif
    pid_t pid;
    int e = posix_spawn(&pid, run[0], &fa, NULL, run, environ);
    if (e == ENOENT) e = posix_spawnp(&pid, run[0], &fa, NULL, run, environ);
    posix_spawn_file_actions_destroy(&fa);
    free(d);
    free(wrapped);
    for (int i = 0; i < argc; i++) free(argv[i]);
    free(argv);
    free(prog);
    if (e != 0) { errno = e; set_errno_err(); return 0; }
    handle *x = calloc(1, sizeof *x);
    x->kind = H_PROC; x->pid = pid;
    out->process = x; out->thread = NULL; out->pid = (uint32_t)pid; out->tid = 0;
    return 1;
}

static void reap(handle *x) {
    if (x->done) return;
    int st;
    while (waitpid(x->pid, &st, 0) < 0 && errno == EINTR) {}
    x->done = 1;
    x->code = WIFEXITED(st) ? WEXITSTATUS(st) : 128 + WTERMSIG(st);
}

uint32_t WaitForSingleObject(void *h, uint32_t ms) {
    (void)ms;
    handle *x = H(h);
    if (!x || x->kind != H_PROC) { last_error = ERROR_INVALID_HANDLE; return 0xFFFFFFFFu; }
    reap(x);
    return 0;
}

BOOL GetExitCodeProcess(void *h, uint32_t *code) {
    handle *x = H(h);
    if (!x || x->kind != H_PROC) { last_error = ERROR_INVALID_HANDLE; return 0; }
    if (!x->done) { if (code) *code = 259; return 1; }  /* STILL_ACTIVE */
    if (code) *code = (uint32_t)x->code;
    return 1;
}

/* ───────────── FindFirstFileW ───────────── */

typedef struct {
    uint32_t attrs, c_lo, c_hi, a_lo, a_hi, w_lo, w_hi, size_hi, size_lo, r0, r1;
    wch name[260];
    wch alt[14];
} find_data;

typedef struct { DIR *dir; char *base; } finder;

static int next_entry(finder *f, find_data *d) {
    struct dirent *e;
    while ((e = readdir(f->dir))) {
        memset(d, 0, sizeof *d);
        char *full = malloc(strlen(f->base) + strlen(e->d_name) + 2);
        sprintf(full, "%s/%s", f->base, e->d_name);
        struct stat st;
        int ok = stat(full, &st) == 0;
        free(full);
        d->attrs = ok && S_ISDIR(st.st_mode) ? 0x10 : 0x80;
        if (ok) { d->size_hi = (uint32_t)(st.st_size >> 32); d->size_lo = (uint32_t)st.st_size; }
        size_t n = to_utf16(e->d_name, NULL, 0);
        if (n >= 260) continue;
        to_utf16(e->d_name, d->name, 260);
        d->name[n] = 0;
        return 1;
    }
    return 0;
}

/* النمط «مجلد\\*» اللي المترجم بيستعمله بس. */
intptr_t FindFirstFileW(const wch *pattern, find_data *d) {
    char *p = wpath(pattern);
    size_t n = strlen(p);
    if (n >= 1 && p[n - 1] == '*') p[--n] = 0;
    if (n >= 1 && p[n - 1] == '/' && n > 1) p[--n] = 0;
    if (n == 0) strcpy(p, ".");
    DIR *dir = opendir(p);
    if (!dir) { set_errno_err(); if (last_error == ERROR_FILE_NOT_FOUND) last_error = ERROR_PATH_NOT_FOUND; free(p); return -1; }
    finder *f = malloc(sizeof *f);
    f->dir = dir; f->base = p;
    if (!next_entry(f, d)) { closedir(dir); free(p); free(f); last_error = ERROR_FILE_NOT_FOUND; return -1; }
    return (intptr_t)f;
}

BOOL FindNextFileW(intptr_t h, find_data *d) {
    finder *f = (finder *)h;
    if (!f || h == -1) { last_error = ERROR_INVALID_HANDLE; return 0; }
    if (!next_entry(f, d)) { last_error = ERROR_NO_MORE_FILES; return 0; }
    return 1;
}

BOOL FindClose(intptr_t h) {
    finder *f = (finder *)h;
    if (!f || h == -1) { last_error = ERROR_INVALID_HANDLE; return 0; }
    closedir(f->dir);
    free(f->base);
    free(f);
    return 1;
}
