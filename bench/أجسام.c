#include <stdio.h>
#include <math.h>
#define PI 3.141592653589793
#define DAYS 365.24
static double energy(double *s) {
    double e = 0.0;
    for (int i = 0; i < 5; i++) {
        int a = i * 7;
        e = e + 0.5 * s[a + 6] * (s[a + 3] * s[a + 3] + s[a + 4] * s[a + 4] + s[a + 5] * s[a + 5]);
        for (int k = i + 1; k < 5; k++) {
            int b = k * 7;
            double dx = s[a] - s[b], dy = s[a + 1] - s[b + 1], dz = s[a + 2] - s[b + 2];
            e = e - (s[a + 6] * s[b + 6]) / sqrt(dx * dx + dy * dy + dz * dz);
        }
    }
    return e;
}
static void step(double *s, double dt) {
    for (int i = 0; i < 5; i++) {
        int a = i * 7;
        for (int k = i + 1; k < 5; k++) {
            int b = k * 7;
            double dx = s[a] - s[b], dy = s[a + 1] - s[b + 1], dz = s[a + 2] - s[b + 2];
            double d2 = dx * dx + dy * dy + dz * dz;
            double mag = dt / (d2 * sqrt(d2));
            s[a + 3] = s[a + 3] - dx * s[b + 6] * mag;
            s[a + 4] = s[a + 4] - dy * s[b + 6] * mag;
            s[a + 5] = s[a + 5] - dz * s[b + 6] * mag;
            s[b + 3] = s[b + 3] + dx * s[a + 6] * mag;
            s[b + 4] = s[b + 4] + dy * s[a + 6] * mag;
            s[b + 5] = s[b + 5] + dz * s[a + 6] * mag;
        }
    }
    for (int i = 0; i < 5; i++) {
        int a = i * 7;
        s[a] = s[a] + dt * s[a + 3];
        s[a + 1] = s[a + 1] + dt * s[a + 4];
        s[a + 2] = s[a + 2] + dt * s[a + 5];
    }
}
int main(void) {
    double sm = 4.0 * PI * PI;
    double s[35] = {
        0, 0, 0, 0, 0, 0, 1.0,
        4.84143144246472090e+00, -1.16032004402742839e+00, -1.03622044471123109e-01, 1.66007664274403694e-03, 7.69901118419740425e-03, -6.90460016972063023e-05, 9.54791938424326609e-04,
        8.34336671824457987e+00, 4.12479856412430479e+00, -4.03523417114321381e-01, -2.76742510726862411e-03, 4.99852801234917238e-03, 2.30417297573763929e-05, 2.85885980666130812e-04,
        1.28943695621391310e+01, -1.51111514016986312e+01, -2.23307578892655734e-01, 2.96460137564761618e-03, 2.37847173959480950e-03, -2.96589568540237556e-05, 4.36624404335156298e-05,
        1.53796971148509165e+01, -2.59193146099879641e+01, 1.79258772950371181e-01, 2.68067772490389322e-03, 1.62824170038242295e-03, -9.51592254519715870e-05, 5.15138902046611451e-05};
    for (int i = 0; i < 5; i++) { int a = i * 7; s[a + 3] *= DAYS; s[a + 4] *= DAYS; s[a + 5] *= DAYS; s[a + 6] *= sm; }
    double p[3] = {0, 0, 0};
    for (int i = 0; i < 5; i++) { int a = i * 7; p[0] += s[a + 3] * s[a + 6]; p[1] += s[a + 4] * s[a + 6]; p[2] += s[a + 5] * s[a + 6]; }
    s[3] = -p[0] / sm; s[4] = -p[1] / sm; s[5] = -p[2] / sm;
    printf("%lld\n", (long long)(energy(s) * 1000000000.0));
    for (int i = 0; i < 5000000; i++) step(s, 0.01);
    printf("%lld\n", (long long)(energy(s) * 1000000000.0));
    return 0;
}
