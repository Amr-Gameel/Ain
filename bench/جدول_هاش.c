#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#define CAP (1u << 22)
static uint64_t hash(uint64_t k) { uint64_t h = k ^ (k >> 33); h *= 0xff51afd7ed558ccdull; h ^= h >> 33; return h; }
static uint64_t next(uint64_t b) { return b * 6364136223846793005ull + 1442695040888963407ull; }
int main(void) {
    uint64_t *keys = malloc(sizeof(uint64_t) * CAP), *vals = malloc(sizeof(uint64_t) * CAP);
    for (size_t i = 0; i < CAP; i++) { keys[i] = 0; vals[i] = 0; }
    uint64_t mask = CAP - 1, b = 12345;
    for (size_t i = 0; i < 2000000; i++) {
        b = next(b);
        uint64_t k = (b >> 1) | 1;
        size_t s = (size_t)(hash(k) & mask);
        while (keys[s] != 0 && keys[s] != k) s = (s + 1) & (CAP - 1);
        keys[s] = k;
        vals[s] = vals[s] + (uint64_t)i;
    }
    uint64_t found = 0, sum = 0;
    b = 12345;
    for (size_t i = 0; i < 8000000; i++) {
        b = next(b);
        uint64_t k = (b >> 1) | 1;
        if (i % 4 != 0) k ^= 0x5555;
        size_t s = (size_t)(hash(k) & mask);
        while (keys[s] != 0) {
            if (keys[s] == k) { found++; sum += vals[s]; break; }
            s = (s + 1) & (CAP - 1);
        }
    }
    printf("%llu %llu\n", (unsigned long long)found, (unsigned long long)sum);
    return 0;
}
