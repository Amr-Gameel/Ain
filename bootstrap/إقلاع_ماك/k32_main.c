/* k32_main.c — مدخل المضيف الأصلي لناتج C بتاع المترجم: بيسجّل سطر الأوامر
 * ومسار الملف التنفيذي لـk32.c، وبعدين بيشغّل ain_entry على مكدس كبير. */
#include <limits.h>
#include <mach-o/dyld.h>
#include <pthread.h>
#include <stdint.h>
#include <stdlib.h>

void ain_entry(void);
void k32_set_args(int argc, char **argv);
void k32_set_module(const char *p);

static void *run(void *arg) { (void)arg; ain_entry(); return NULL; }

int main(int argc, char **argv) {
    char exe[PATH_MAX], real[PATH_MAX];
    uint32_t n = sizeof exe;
    if (_NSGetExecutablePath(exe, &n) == 0 && realpath(exe, real)) k32_set_module(real);
    k32_set_args(argc, argv);
    pthread_attr_t at;
    pthread_attr_init(&at);
    pthread_attr_setstacksize(&at, (size_t)512 << 20);
    pthread_t th;
    if (pthread_create(&th, &at, run, NULL) != 0) return 125;
    pthread_join(th, NULL);
    return 0;
}
