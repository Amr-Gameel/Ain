#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#define LIMIT 40000000
int main(void) {
    uint8_t *s = malloc(LIMIT + 1);
    for (size_t i = 0; i < LIMIT + 1; i++) s[i] = 1;
    s[0] = 0; s[1] = 0;
    for (size_t i = 2; i * i <= LIMIT; i++)
        if (s[i] == 1)
            for (size_t k = i * i; k <= LIMIT; k += i) s[k] = 0;
    size_t n = 0;
    for (size_t i = 0; i < LIMIT + 1; i++) if (s[i] == 1) n++;
    printf("%zu\n", n);
    return 0;
}
