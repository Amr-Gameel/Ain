#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
int main(void) {
    uint32_t t[256];
    for (uint32_t i = 0; i < 256; i++) {
        uint32_t q = i;
        for (int j = 0; j < 8; j++) q = (q & 1) == 1 ? (q >> 1) ^ 0xEDB88320u : q >> 1;
        t[i] = q;
    }
    size_t n = 32 * 1024 * 1024;
    uint8_t *s = malloc(n);
    uint64_t b = 88172645463325252ull;
    for (size_t i = 0; i < n; i++) { b = b * 6364136223846793005ull + 1442695040888963407ull; s[i] = (uint8_t)(b >> 56); }
    uint32_t all = 0;
    for (int r = 0; r < 10; r++) {
        uint32_t c = 0xFFFFFFFFu;
        for (size_t i = 0; i < n; i++) c = t[(c ^ s[i]) & 0xFF] ^ (c >> 8);
        all = all * 31u + (c ^ 0xFFFFFFFFu);
    }
    printf("%u\n", all);
    return 0;
}
