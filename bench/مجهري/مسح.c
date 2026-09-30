/* مسح.عين بالسي، نفس المراحل ونفس الخرج: memchr وmemcmp بتوع المكتبة القياسية (متّجهة) — السقف. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

#define SIZE 32000000

static long long now_ms(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return (long long)t.tv_sec * 1000 + t.tv_nsec / 1000000;
}

static long find(const unsigned char *s, size_t n, const char *needle, size_t m) {
    if (m > n) return -1;
    size_t i = 0;
    while (i + m <= n) {
        const unsigned char *p = memchr(s + i, needle[0], n - m + 1 - i);
        if (!p) return -1;
        i = (size_t)(p - s);
        if (memcmp(s + i, needle, m) == 0) return (long)i;
        i++;
    }
    return -1;
}

/* سطور زي `نص.سطور()`: من غير «\n» ولا «\r» اللي قبلها، ومفيش سطر فاضي في الآخر. */
static size_t lines(const unsigned char *s, size_t n, size_t *bytes) {
    size_t count = 0, pos = 0;
    while (pos < n) {
        const unsigned char *p = memchr(s + pos, 10, n - pos);
        size_t end = p ? (size_t)(p - s) : n;
        size_t e = end;
        if (e > pos && s[e - 1] == 13) e--;
        count++;
        if (bytes) *bytes += e - pos;
        pos = p ? end + 1 : n;
    }
    return count;
}

int main(void) {
    unsigned char *s = malloc(SIZE);
    for (size_t i = 0; i < SIZE; i++) s[i] = (unsigned char)(97 + i % 23);
    s[SIZE - 2] = 122;
    s[SIZE - 1] = 113;

    long long start = now_ms();
    size_t sum = 0;
    for (int k = 0; k < 10; k++) { long m = find(s, SIZE, "zq", 2); if (m >= 0) sum += (size_t)m; }
    printf("دوّر النادرة: %zu في %lld مللي\n", sum, now_ms() - start);

    start = now_ms();
    sum = 0;
    for (int k = 0; k < 3; k++) { long m = find(s, SIZE, "abz", 3); if (m >= 0) sum += (size_t)m; }
    printf("دوّر الكتيرة: %zu في %lld مللي\n", sum, now_ms() - start);

    for (size_t i = 89; i < SIZE; i += 90) s[i] = 10;
    start = now_ms();
    size_t count = 0, bytes = 0;
    for (int k = 0; k < 10; k++) count += lines(s, SIZE, &bytes);
    printf("سطور: %zu و%zu بايت في %lld مللي\n", count, bytes, now_ms() - start);

    for (size_t i = 0; i < SIZE; i++) if (s[i] == 10) s[i] = 98;
    for (size_t i = 3999; i < SIZE; i += 4000) s[i] = 10;
    start = now_ms();
    count = 0;
    for (int k = 0; k < 10; k++) count += lines(s, SIZE, NULL);
    printf("سطور طويلة: %zu في %lld مللي\n", count, now_ms() - start);

    /* اقسم: قطعة زيادة لما النص بيخلص (حتى لو فاضية). */
    start = now_ms();
    count = 0;
    for (int k = 0; k < 10; k++) {
        size_t pos = 0;
        for (;;) {
            const unsigned char *p = memchr(s + pos, 10, SIZE - pos);
            count++;
            if (!p) break;
            pos = (size_t)(p - s) + 1;
        }
    }
    printf("اقسم: %zu في %lld مللي\n", count, now_ms() - start);

    for (size_t i = 0; i < SIZE; i++) if (s[i] == 10) s[i] = 98;
    for (size_t i = 11; i < SIZE; i += 12) s[i] = 10;
    start = now_ms();
    count = 0;
    for (int k = 0; k < 5; k++) count += lines(s, SIZE, NULL);
    printf("سطور قصيرة: %zu في %lld مللي\n", count, now_ms() - start);

    const unsigned char *short_text = (const unsigned char *)"abcdefghijklmnop";
    start = now_ms();
    sum = 0;
    for (int k = 0; k < 2000000; k++) {
        const char *needle = (k % 2 == 0) ? "mno" : "xyz";
        /* volatile عشان clang مايطويش الحلقة كلها. */
        const unsigned char *volatile text = short_text;
        long m = find(text, 16, needle, 3);
        if (m >= 0) sum += (size_t)m;
    }
    printf("دوّر في ١٦ بايت: %zu في %lld مللي\n", sum, now_ms() - start);
    free(s);
    return 0;
}
