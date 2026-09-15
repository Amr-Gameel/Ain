#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#define N 700
int main(void) {
    double *a = malloc(sizeof(double) * N * N), *b = malloc(sizeof(double) * N * N), *c = malloc(sizeof(double) * N * N);
    for (size_t i = 0; i < N; i++)
        for (size_t k = 0; k < N; k++) {
            a[i * N + k] = (double)((i * k) % 7) + 0.5;
            b[i * N + k] = (double)((i + k) % 5) - 1.25;
            c[i * N + k] = 0.0;
        }
    for (size_t i = 0; i < N; i++)
        for (size_t k = 0; k < N; k++) {
            double q = a[i * N + k];
            for (size_t l = 0; l < N; l++) c[i * N + l] = c[i * N + l] + q * b[k * N + l];
        }
    double s = 0.0;
    for (size_t i = 0; i < N * N; i++) s = s + c[i];
    printf("%lld\n", (long long)(s * 1000.0));
    return 0;
}
