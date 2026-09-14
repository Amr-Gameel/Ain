/* كعب إقلاع RV32 على QEMU virt: مكدس، تصفير .bss، ain_entry، والخطّافات بـsemihosting. */
#include <stdint.h>
extern char __bss_start[], __bss_end[], __heap_start[], __stack_top[];
void ain_entry(void);
__attribute__((naked, section(".text.start"))) void _start(void) {
    __asm__("la sp, __stack_top\n call ain_crt\n");
}
__attribute__((noinline)) static long ain_semi(long op, long arg) {
    long r;
    {
        register long a0 __asm__("a0") = op;
        register long a1 __asm__("a1") = arg;
        __asm__(".option push\n.option norvc\n slli zero, zero, 0x1f\n ebreak\n srai zero, zero, 7\n.option pop\n");
        r = a0;
        (void)a1;
    }
    return r;
}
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
    if ((uintptr_t)(__stack_top - heap) < n + (8u << 20)) return 0;   /* سيب ٨ ميجا للمكدس */
    char* p = heap; heap += n;
    for (uintptr_t i = 0; i < n; i++) p[i] = 0;
    return p;
}
void ain_crt(void) {
    for (char* p = __bss_start; p < __bss_end; p++) *p = 0;
    ain_entry();
    ain_host_exit(0);
}
