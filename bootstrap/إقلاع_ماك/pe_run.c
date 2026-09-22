/* pe_run.c — بيشغّل صورة PE لويندوز arm64 (من المرحلة صفر) على ماك/لينكس arm64.
 *
 *   pe_run <صورة.exe> [وسيطات...]
 *
 * بيخطّط الصورة، وبيطبّق تموضعات DIR64، وبيربط كل استيراد من kernel32 بـk32.c،
 * وبينده نقطة الدخول على مكدس كبير. النظامين بيستعملوا AAPCS64 في النداءات
 * دي، فالاستيراد بيتربط بدوال C على طول. */
#define _DARWIN_C_SOURCE
#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
#include <sys/mman.h>
#include <unistd.h>
#include <limits.h>
#ifdef __APPLE__
#include <libkern/OSCacheControl.h>
#endif

void k32_set_args(int argc, char **argv);
void k32_set_module(const char *p);

#define K(name) void name(void);
#define KERNEL32(X) \
    X(VirtualAlloc) X(VirtualFree) X(GetCommandLineW) X(GetFullPathNameW) \
    X(GetFileAttributesW) X(GetTempPathW) X(GetCurrentProcessId) X(DeleteFileW) \
    X(QueryPerformanceCounter) X(QueryPerformanceFrequency) X(CreateFileW) \
    X(CloseHandle) X(GetFileSizeEx) X(ReadFile) X(GetEnvironmentVariableW) \
    X(GetModuleFileNameW) X(CreateProcessW) X(WaitForSingleObject) \
    X(GetExitCodeProcess) X(GetLastError) X(GetStdHandle) X(GetConsoleMode) \
    X(WriteFile) X(WriteConsoleW) X(FindFirstFileW) X(FindNextFileW) \
    X(FindClose) X(ExitProcess) X(IsDebuggerPresent) X(Sleep)
KERNEL32(K)
#undef K
#define ENTRY(name) { #name, (void *)name },
static const struct { const char *name; void *fn; } table[] = { KERNEL32(ENTRY) };

static void die(const char *m, const char *x) {
    fprintf(stderr, "pe_run: %s%s%s\n", m, x ? ": " : "", x ? x : "");
    exit(125);
}

static uint16_t u16(const uint8_t *p) { return (uint16_t)(p[0] | p[1] << 8); }
static uint32_t u32(const uint8_t *p) { return (uint32_t)u16(p) | (uint32_t)u16(p + 2) << 16; }
static uint64_t u64(const uint8_t *p) { return (uint64_t)u32(p) | (uint64_t)u32(p + 4) << 32; }

static void (*entry)(void);
static void *run(void *arg) { (void)arg; entry(); return NULL; }

int main(int argc, char **argv) {
    if (argc < 2) die("usage: pe_run <image.exe> [args...]", NULL);
    FILE *f = fopen(argv[1], "rb");
    if (!f) die("cannot open", argv[1]);
    fseek(f, 0, SEEK_END);
    long fsize = ftell(f);
    fseek(f, 0, SEEK_SET);
    uint8_t *file = malloc((size_t)fsize);
    if (fread(file, 1, (size_t)fsize, f) != (size_t)fsize) die("short read", argv[1]);
    fclose(f);

    if (fsize < 0x40 || file[0] != 'M' || file[1] != 'Z') die("not a PE image", argv[1]);
    const uint8_t *pe = file + u32(file + 0x3c);
    if (memcmp(pe, "PE\0\0", 4) != 0) die("no PE signature", argv[1]);
    if (u16(pe + 4) != 0xAA64) die("not an arm64 image", argv[1]);
    unsigned nsec = u16(pe + 6);
    const uint8_t *opt = pe + 24;
    if (u16(opt) != 0x20B) die("not PE32+", argv[1]);
    uint32_t entry_rva = u32(opt + 16);
    uint64_t pref = u64(opt + 24);
    uint32_t image_size = u32(opt + 56), header_size = u32(opt + 60);
    uint32_t ndirs = u32(opt + 108);
    const uint8_t *dirs = opt + 112;
    const uint8_t *sec = opt + u16(pe + 20);

    uint8_t *base = mmap((void *)pref, image_size, PROT_READ | PROT_WRITE,
                         MAP_PRIVATE | MAP_ANON, -1, 0);
    if (base == MAP_FAILED) die("mmap failed", NULL);
    memcpy(base, file, header_size);
    for (unsigned i = 0; i < nsec; i++) {
        const uint8_t *s = sec + 40 * i;
        uint32_t va = u32(s + 12), raw = u32(s + 16), ptr = u32(s + 20);
        if (raw) memcpy(base + va, file + ptr, raw);
    }

    /* تموضعات الأساس */
    int64_t delta = (int64_t)((uint64_t)(uintptr_t)base - pref);
    if (delta && ndirs > 5 && u32(dirs + 8 * 5)) {
        const uint8_t *r = base + u32(dirs + 8 * 5), *end = r + u32(dirs + 8 * 5 + 4);
        while (r < end) {
            uint32_t page = u32(r), size = u32(r + 4);
            if (size < 8) break;
            for (uint32_t k = 8; k + 2 <= size; k += 2) {
                uint16_t e = u16(r + k);
                if ((e >> 12) == 10) {
                    uint8_t *at = base + page + (e & 0xFFF);
                    uint64_t v; memcpy(&v, at, 8); v += (uint64_t)delta; memcpy(at, &v, 8);
                } else if ((e >> 12) != 0) die("unsupported relocation type", NULL);
            }
            r += size;
        }
    } else if (delta) {
        die("image has no relocations and could not load at its base", NULL);
    }

    /* الاستيراد */
    if (ndirs > 1 && u32(dirs + 8)) {
        for (const uint8_t *d = base + u32(dirs + 8); u32(d + 12); d += 20) {
            const char *dll = (const char *)base + u32(d + 12);
            if (strcasecmp(dll, "kernel32.dll") != 0) die("unsupported DLL", dll);
            uint32_t ilt = u32(d) ? u32(d) : u32(d + 16);
            uint64_t *iat = (uint64_t *)(base + u32(d + 16));
            for (const uint8_t *t = base + ilt; u64(t); t += 8, iat++) {
                uint64_t e = u64(t);
                if (e >> 63) die("import by ordinal", dll);
                const char *name = (const char *)base + (e & 0x7FFFFFFF) + 2;
                void *fn = NULL;
                for (size_t k = 0; k < sizeof table / sizeof *table; k++)
                    if (!strcmp(table[k].name, name)) { fn = table[k].fn; break; }
                if (!fn) die("unresolved import kernel32!", name);
                *iat = (uint64_t)(uintptr_t)fn;
            }
        }
    }

    /* حماية الأقسام */
    long pg = sysconf(_SC_PAGESIZE);
    for (unsigned i = 0; i < nsec; i++) {
        const uint8_t *s = sec + 40 * i;
        uint32_t va = u32(s + 12), vs = u32(s + 8), ch = u32(s + 36);
        if (!(ch & 0x20000000)) continue;      /* IMAGE_SCN_MEM_EXECUTE */
        uintptr_t lo = (uintptr_t)(base + va) & ~(uintptr_t)(pg - 1);
        uintptr_t hi = ((uintptr_t)(base + va + vs) + pg - 1) & ~(uintptr_t)(pg - 1);
        /* أقسام PE محاذاتها ٤ كيلوبايت وصفحات Apple Silicon ١٦، والصفحة ما
         * ينفعش تبقى للكتابة وللتنفيذ في نفس الوقت. */
        for (unsigned j = 0; j < nsec; j++) {
            const uint8_t *t = sec + 40 * j;
            uintptr_t a = (uintptr_t)(base + u32(t + 12)), b = a + u32(t + 8);
            if ((u32(t + 36) & 0x80000000u) && a < hi && b > lo)
                die("a writable section shares a page with code (4 KiB sections, 16 KiB pages)", NULL);
        }
#ifdef __APPLE__
        sys_icache_invalidate((void *)lo, hi - lo);
#else
        __builtin___clear_cache((char *)lo, (char *)hi);
#endif
        if (mprotect((void *)lo, hi - lo, PROT_READ | PROT_EXEC) != 0) die("mprotect failed", NULL);
    }
    free(file);

    char abspath[PATH_MAX];
    k32_set_module(realpath(argv[1], abspath) ? abspath : argv[1]);
    k32_set_args(argc - 1, argv + 1);
    if (!getenv("K32_PE_LOADER")) {
        char self[PATH_MAX];
        if (realpath(argv[0], self)) setenv("K32_PE_LOADER", self, 1);
    }

    entry = (void (*)(void))(base + entry_rva);
    pthread_attr_t at;
    pthread_attr_init(&at);
    pthread_attr_setstacksize(&at, (size_t)512 << 20);
    pthread_t th;
    if (pthread_create(&th, &at, run, NULL) != 0) die("pthread_create failed", NULL);
    pthread_join(th, NULL);
    return 0;  /* نقطة الدخول عادةً بتخرج بـExitProcess */
}
