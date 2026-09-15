#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include <stdbool.h>
#define CAP (1u << 20)
static uint64_t hash(const uint8_t *s, size_t from, size_t to) {
    uint64_t h = 0xcbf29ce484222325ull;
    for (size_t i = from; i < to; i++) h = (h ^ (uint64_t)s[i]) * 0x100000001b3ull;
    return h;
}
static bool same(const uint8_t *s, size_t a, size_t b, size_t n) {
    for (size_t i = 0; i < n; i++) if (s[a + i] != s[b + i]) return false;
    return true;
}
int main(void) {
    size_t n = 30 * 1024 * 1024;
    uint8_t *text = malloc(n);
    uint64_t b = 42;
    size_t i = 0;
    while (i < n) {
        b = b * 6364136223846793005ull + 1442695040888963407ull;
        size_t len = (size_t)(1 + (b >> 33) % 6);
        size_t k = 0;
        while (k < len && i < n) {
            b = b * 6364136223846793005ull + 1442695040888963407ull;
            text[i] = (uint8_t)('a' + (b >> 33) % 6);
            i++; k++;
        }
        if (i < n) { text[i] = ' '; i++; }
    }
    size_t *starts = malloc(sizeof(size_t) * CAP), *lens = malloc(sizeof(size_t) * CAP);
    int64_t *counts = malloc(sizeof(int64_t) * CAP);
    for (size_t s = 0; s < CAP; s++) { lens[s] = 0; counts[s] = 0; }
    int64_t distinct = 0, all = 0, most = 0;
    i = 0;
    while (i < n) {
        while (i < n && text[i] == ' ') i++;
        if (i >= n) break;
        size_t start = i;
        while (i < n && text[i] != ' ') i++;
        size_t len = i - start;
        all++;
        size_t s = (size_t)hash(text, start, i) & (CAP - 1);
        for (;;) {
            if (lens[s] == 0) { starts[s] = start; lens[s] = len; counts[s] = 1; distinct++; break; }
            if (lens[s] == len && same(text, starts[s], start, len)) { counts[s]++; if (counts[s] > most) most = counts[s]; break; }
            s = (s + 1) & (CAP - 1);
        }
    }
    printf("%lld %lld %lld\n", (long long)all, (long long)distinct, (long long)most);
    return 0;
}
