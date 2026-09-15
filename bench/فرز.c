#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
static void sort(int64_t *s, int64_t lo, int64_t hi) {
    while (lo < hi) {
        int64_t p = s[(lo + hi) / 2], i = lo - 1, k = hi + 1;
        for (;;) {
            i++; while (s[i] < p) i++;
            k--; while (s[k] > p) k--;
            if (i >= k) break;
            int64_t t = s[i]; s[i] = s[k]; s[k] = t;
        }
        if (k - lo < hi - k) { sort(s, lo, k); lo = k + 1; } else { sort(s, k + 1, hi); hi = k; }
    }
}
int main(void) {
    size_t n = 8000000;
    int64_t *s = malloc(sizeof(int64_t) * n);
    uint64_t b = 99;
    for (size_t i = 0; i < n; i++) { b = b * 6364136223846793005ull + 1442695040888963407ull; s[i] = (int64_t)((b >> 20) % 1000000000); }
    sort(s, 0, (int64_t)n - 1);
    int sorted = 1; int64_t sum = 0;
    for (size_t i = 0; i < n; i++) {
        if (i > 0 && s[i - 1] > s[i]) sorted = 0;
        sum = (int64_t)((uint64_t)sum + (uint64_t)s[i] * (uint64_t)(i % 1000));
    }
    printf("%s %lld\n", sorted ? "صح" : "غلط", (long long)sum);
    return 0;
}
