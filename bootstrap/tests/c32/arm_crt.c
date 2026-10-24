/* كعب إقلاع Cortex-M على QEMU mps2-an500: جدول المتجهات، الـFPU، تصفير .bss، ain_entry،
 * والخطّافات بـsemihosting — ومساعدات ٦٤ بت اللي compiler-rt كان هيقدّمها (القسمة والتحويل
 * بين ٦٤ بت والعشري). مش جزء من عين: ده مكان «مترجم سي بتاع المستخدم» في B-9. */
#include <stdint.h>
extern char __bss_start[], __bss_end[], __heap_start[], __heap_end[], __stack_top[];
void ain_entry(void);
void ain_reset(void);
__attribute__((section(".vectors"), used)) const void* const ain_vectors[2] = {
    __stack_top, (const void*)ain_reset   /* الرابط بيحط بت Thumb */
};
static long ain_semi(long op, long arg);
__asm__(".text\n.syntax unified\n.thumb\n.thumb_func\n.type ain_semi, %function\nain_semi:\n bkpt #0xab\n bx lr\n");
static long h_out = -1, h_err = -1;
static long semi_open(const char* name, long mode) {
    long blk[3] = { (long)name, mode, 3 };
    return ain_semi(0x01, (long)blk);
}
void ain_host_write(int32_t fd, const unsigned char* p, int32_t n) {
    long h;
    if (fd == 2) { if (h_err < 0) h_err = semi_open(":tt", 8); h = h_err; }
    else { if (h_out < 0) h_out = semi_open(":tt", 4); h = h_out; }
    long blk[3] = { h, (long)p, n };
    ain_semi(0x05, (long)blk);
}
void ain_host_exit(int32_t code) {
    long blk[2] = { 0x20026, code };   /* ADP_Stopped_ApplicationExit */
    ain_semi(0x20, (long)blk);
    for (;;) {}
}
static char* heap;
void* ain_host_alloc(uintptr_t n) {
    if (!heap) heap = __heap_start;
    n = (n + 4095) & ~(uintptr_t)4095;
    if ((uintptr_t)(__heap_end - heap) < n) return 0;
    char* p = heap; heap += n;
    for (uintptr_t i = 0; i < n; i++) p[i] = 0;
    return p;
}
void ain_reset(void) {
    *(uint32_t*)0xE000ED88u |= 0xFu << 20;   /* CPACR: CP10/CP11 */
    for (char* p = __bss_start; p < __bss_end; p++) *p = 0;
    ain_entry();
    ain_host_exit(0);
}

/* ── مساعدات ٦٤ بت (AEABI) ── */
static uint64_t udivmod(uint64_t n, uint64_t d, uint64_t* rem) {
    uint64_t q = 0, r = 0;
    for (int i = 63; i >= 0; i--) {
        r = (r << 1) | ((n >> i) & 1u);
        if (r >= d) { r -= d; q |= (uint64_t)1 << i; }
    }
    *rem = r;
    return q;
}
void ain_uldivmod(uint64_t n, uint64_t d, uint64_t* qr) { qr[0] = udivmod(n, d, &qr[1]); }
void ain_ldivmod(int64_t n, int64_t d, uint64_t* qr) {
    uint64_t un = n < 0 ? (uint64_t)0 - (uint64_t)n : (uint64_t)n;
    uint64_t ud = d < 0 ? (uint64_t)0 - (uint64_t)d : (uint64_t)d;
    uint64_t r, q = udivmod(un, ud, &r);
    qr[0] = ((n < 0) != (d < 0)) ? (uint64_t)0 - q : q;
    qr[1] = n < 0 ? (uint64_t)0 - r : r;
}
__asm__(".text\n.syntax unified\n.thumb\n"
    ".global __aeabi_uldivmod\n.thumb_func\n.type __aeabi_uldivmod, %function\n__aeabi_uldivmod:\n"
    " push {r4, lr}\n sub sp, sp, #24\n add r4, sp, #8\n str r4, [sp]\n bl ain_uldivmod\n"
    " ldr r0, [sp, #8]\n ldr r1, [sp, #12]\n ldr r2, [sp, #16]\n ldr r3, [sp, #20]\n add sp, sp, #24\n pop {r4, pc}\n"
    ".global __aeabi_ldivmod\n.thumb_func\n.type __aeabi_ldivmod, %function\n__aeabi_ldivmod:\n"
    " push {r4, lr}\n sub sp, sp, #24\n add r4, sp, #8\n str r4, [sp]\n bl ain_ldivmod\n"
    " ldr r0, [sp, #8]\n ldr r1, [sp, #12]\n ldr r2, [sp, #16]\n ldr r3, [sp, #20]\n add sp, sp, #24\n pop {r4, pc}\n");
/* التحويلات: من قطعتين ٣٢ بت، والجمع الواحد بيقرّب صح لأن القطعتين مظبوطين. */
/* دوال الـRTABI دي بالاصطلاح الأساسي (القيم في r0–r3) حتى مع -mfloat-abi=hard: كانت بترجّع الناتج في d0 والمنادي
   بيقراه من r0:r1، فـ(double)ص٦٤ وقت التشغيل كان بيطلع بتات العدد (لقيمات/٢٤). */
#define AAPCS __attribute__((pcs("aapcs")))
AAPCS double __aeabi_ul2d(uint64_t v) { return (double)(uint32_t)(v >> 32) * 4294967296.0 + (double)(uint32_t)v; }
AAPCS double __aeabi_l2d(int64_t v) { return v < 0 ? -__aeabi_ul2d((uint64_t)0 - (uint64_t)v) : __aeabi_ul2d((uint64_t)v); }
AAPCS float __aeabi_ul2f(uint64_t v) { return (float)__aeabi_ul2d(v); }
AAPCS float __aeabi_l2f(int64_t v) { return (float)__aeabi_l2d(v); }
AAPCS uint64_t __aeabi_d2ulz(double v) {
    if (!(v > 0)) return 0;
    uint32_t hi = (uint32_t)(v / 4294967296.0);
    uint32_t lo = (uint32_t)(v - (double)hi * 4294967296.0);
    return ((uint64_t)hi << 32) | lo;
}
AAPCS int64_t __aeabi_d2lz(double v) { return v < 0 ? (int64_t)((uint64_t)0 - __aeabi_d2ulz(-v)) : (int64_t)__aeabi_d2ulz(v); }
AAPCS uint64_t __aeabi_f2ulz(float v) { return __aeabi_d2ulz((double)v); }
AAPCS int64_t __aeabi_f2lz(float v) { return __aeabi_d2lz((double)v); }
/* memcpy وmemset بيتعرّفوا في الملف المطلّع نفسه (خلفية سي). */
void* memcpy(void*, const void*, unsigned long);
void* memset(void*, int, unsigned long);
void* memmove(void* d, const void* s, unsigned long n) {
    unsigned char* a = d; const unsigned char* b = s;
    if (a < b) { while (n--) *a++ = *b++; } else { a += n; b += n; while (n--) *--a = *--b; }
    return d;
}
void __aeabi_memcpy(void* d, const void* s, unsigned long n) { memcpy(d, s, n); }
void __aeabi_memcpy4(void* d, const void* s, unsigned long n) { memcpy(d, s, n); }
void __aeabi_memcpy8(void* d, const void* s, unsigned long n) { memcpy(d, s, n); }
void __aeabi_memmove(void* d, const void* s, unsigned long n) { memmove(d, s, n); }
void __aeabi_memset(void* d, unsigned long n, int c) { memset(d, c, n); }
void __aeabi_memclr(void* d, unsigned long n) { memset(d, 0, n); }
void __aeabi_memclr4(void* d, unsigned long n) { memset(d, 0, n); }
void __aeabi_memclr8(void* d, unsigned long n) { memset(d, 0, n); }
