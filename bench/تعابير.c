#include <stdio.h>
#include <stdint.h>
#include <string.h>
#include <stdbool.h>
static bool matchstar(uint8_t c, const uint8_t *re, size_t rl, size_t ri, const uint8_t *s, size_t sl, size_t si);
static bool matchhere(const uint8_t *re, size_t rl, size_t ri, const uint8_t *s, size_t sl, size_t si) {
    if (ri == rl) return true;
    if (ri + 1 < rl && re[ri + 1] == '*') return matchstar(re[ri], re, rl, ri + 2, s, sl, si);
    if (re[ri] == '$' && ri + 1 == rl) return si == sl;
    if (si < sl && (re[ri] == '.' || re[ri] == s[si])) return matchhere(re, rl, ri + 1, s, sl, si + 1);
    return false;
}
static bool matchstar(uint8_t c, const uint8_t *re, size_t rl, size_t ri, const uint8_t *s, size_t sl, size_t si) {
    size_t i = si;
    for (;;) {
        if (matchhere(re, rl, ri, s, sl, i)) return true;
        if (i < sl && (s[i] == c || c == '.')) i++; else return false;
    }
}
static bool match(const uint8_t *re, size_t rl, const uint8_t *s, size_t sl) {
    if (rl > 0 && re[0] == '^') return matchhere(re, rl, 1, s, sl, 0);
    size_t i = 0;
    for (;;) {
        if (matchhere(re, rl, 0, s, sl, i)) return true;
        if (i >= sl) return false;
        i++;
    }
}
int main(void) {
    const char *pats[6] = {"ab*c", "^a.*z$", "x.y.z", "q*w*e*r", "b.*b.*b", "^.*aaa"};
    uint8_t line[80];
    uint64_t b = 7;
    long long cnt[6] = {0};
    for (int n = 0; n < 1000000; n++) {
        b = b * 6364136223846793005ull + 1442695040888963407ull;
        size_t len = (size_t)(10 + (b >> 33) % 70);
        for (size_t i = 0; i < len; i++) { b = b * 6364136223846793005ull + 1442695040888963407ull; line[i] = (uint8_t)('a' + (b >> 33) % 26); }
        for (int k = 0; k < 6; k++) if (match((const uint8_t *)pats[k], strlen(pats[k]), line, len)) cnt[k]++;
    }
    printf("%lld %lld %lld %lld %lld %lld\n", cnt[0], cnt[1], cnt[2], cnt[3], cnt[4], cnt[5]);
    return 0;
}
