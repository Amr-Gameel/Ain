#include <stdio.h>
#include <stdint.h>
#define N 11
int main(void) {
    int64_t perm[16] = {0}, perm1[16] = {0}, count[16] = {0};
    for (size_t i = 0; i < N; i++) perm1[i] = (int64_t)i;
    int64_t maxf = 0, checksum = 0, pc = 0;
    size_t r = N;
    for (;;) {
        while (r != 1) { count[r - 1] = (int64_t)r; r--; }
        for (size_t i = 0; i < N; i++) perm[i] = perm1[i];
        int64_t flips = 0, k = perm[0];
        while (k != 0) {
            int64_t i = 0, j = k;
            while (i < j) { int64_t t = perm[i]; perm[i] = perm[j]; perm[j] = t; i++; j--; }
            flips++;
            k = perm[0];
        }
        if (flips > maxf) maxf = flips;
        if (pc % 2 == 0) checksum += flips; else checksum -= flips;
        for (;;) {
            if (r == N) { printf("%lld\n%lld\n", (long long)checksum, (long long)maxf); return 0; }
            int64_t first = perm1[0];
            for (size_t i = 0; i < r; i++) perm1[i] = perm1[i + 1];
            perm1[r] = first;
            count[r]--;
            if (count[r] > 0) break;
            r++;
        }
        pc++;
    }
}
