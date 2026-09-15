#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include <string.h>

typedef struct { uint8_t *d; size_t n, cap; } buf;
static void put(buf *b, uint8_t c) {
    if (b->n == b->cap) { b->cap = b->cap ? b->cap * 2 : 16; b->d = realloc(b->d, b->cap); }
    b->d[b->n++] = c;
}
static void puts_(buf *b, const char *s) { while (*s) put(b, (uint8_t)*s++); }
static void putnum(buf *b, int64_t n) {
    if (n < 0) put(b, '-');
    int64_t q = n < 0 ? -n : n;
    uint8_t dig[20]; size_t k = 0;
    for (;;) { dig[k++] = (uint8_t)('0' + q % 10); q /= 10; if (q == 0) break; }
    while (k > 0) put(b, dig[--k]);
}

typedef struct { buf out; uint64_t b; } gen;
static uint64_t rnd(gen *g, uint64_t n) { g->b = g->b * 6364136223846793005ull + 1442695040888963407ull; return (g->b >> 33) % n; }
static void genval(gen *g, size_t depth) {
    uint64_t kind = rnd(g, depth > 5 ? 3 : 5);
    if (kind == 0) {
        putnum(&g->out, (int64_t)rnd(g, 2000000) - 1000000);
    } else if (kind == 1) {
        put(&g->out, '"');
        uint64_t len = rnd(g, 12);
        for (uint64_t i = 0; i < len; i++) {
            if (rnd(g, 10) == 0) puts_(&g->out, "\\\"");
            else put(&g->out, (uint8_t)('a' + rnd(g, 26)));
        }
        put(&g->out, '"');
    } else if (kind == 2) {
        puts_(&g->out, "true");
    } else if (kind == 3) {
        put(&g->out, '[');
        uint64_t cnt = rnd(g, 6);
        for (uint64_t i = 0; i < cnt; i++) { if (i > 0) puts_(&g->out, ", "); genval(g, depth + 1); }
        put(&g->out, ']');
    } else {
        puts_(&g->out, "{\n");
        uint64_t cnt = rnd(g, 6);
        for (uint64_t i = 0; i < cnt; i++) {
            if (i > 0) puts_(&g->out, ",\n");
            puts_(&g->out, "\"k");
            putnum(&g->out, (int64_t)i);
            puts_(&g->out, "\": ");
            genval(g, depth + 1);
        }
        puts_(&g->out, "}");
    }
}

typedef struct { const uint8_t *s; size_t n, m; int64_t sum, strs, objs; } parser;
static void ws(parser *p) { while (p->m < p->n && (p->s[p->m] == ' ' || p->s[p->m] == '\n')) p->m++; }
static void pstr(parser *p) {
    p->m++;
    while (p->s[p->m] != '"') { if (p->s[p->m] == '\\') p->m++; p->m++; }
    p->m++;
    p->strs++;
}
static void pval(parser *p) {
    ws(p);
    uint8_t c = p->s[p->m];
    if (c == '{') {
        p->m++; p->objs++; ws(p);
        if (p->s[p->m] == '}') { p->m++; return; }
        for (;;) {
            ws(p); pstr(p); ws(p); p->m++; pval(p); ws(p);
            if (p->s[p->m] == ',') p->m++; else { p->m++; return; }
        }
    }
    if (c == '[') {
        p->m++; ws(p);
        if (p->s[p->m] == ']') { p->m++; return; }
        for (;;) {
            pval(p); ws(p);
            if (p->s[p->m] == ',') p->m++; else { p->m++; return; }
        }
    }
    if (c == '"') { pstr(p); return; }
    if (c == 't') { p->m += 4; return; }
    int neg = 0;
    if (c == '-') { neg = 1; p->m++; }
    int64_t n = 0;
    while (p->m < p->n && p->s[p->m] >= '0' && p->s[p->m] <= '9') { n = n * 10 + (int64_t)(p->s[p->m] - '0'); p->m++; }
    if (neg) n = -n;
    p->sum = (int64_t)((uint64_t)p->sum + (uint64_t)n);
}

int main(void) {
    gen g = {{0, 0, 0}, 2026};
    puts_(&g.out, "[");
    for (int i = 0; i < 240000; i++) { if (i > 0) puts_(&g.out, ",\n"); genval(&g, 0); }
    puts_(&g.out, "]");
    int64_t sum = 0, strs = 0, objs = 0;
    for (int r = 0; r < 10; r++) {
        parser p = {g.out.d, g.out.n, 0, 0, 0, 0};
        pval(&p);
        sum = (int64_t)((uint64_t)sum + (uint64_t)p.sum);
        strs += p.strs;
        objs += p.objs;
    }
    printf("%zu %lld %lld %lld\n", g.out.n, (long long)sum, (long long)strs, (long long)objs);
    return 0;
}
