#include <stdio.h>
#include <stdint.h>
#include <stdlib.h>
typedef struct { uint32_t tag, id, cls[4], ncls; int32_t parent; } Elem;
typedef struct { uint8_t kind; uint32_t value, anc, spec; } Rule;
typedef struct { Elem *el; size_t nel; Rule *ru; size_t nru; } Matcher;
static int simple(const Matcher *m, const Rule *r, size_t e) {
    if (r->kind == 0) return m->el[e].tag == r->value;
    if (r->kind == 1) return m->el[e].id == r->value;
    for (uint32_t i = 0; i < m->el[e].ncls; i++) if (m->el[e].cls[i] == r->value) return 1;
    return 0;
}
static int matches(const Matcher *m, size_t ri, size_t e) {
    const Rule *r = &m->ru[ri];
    if (!simple(m, r, e)) return 0;
    if (r->anc == 0) return 1;
    int32_t p = m->el[e].parent;
    while (p >= 0) { if (m->el[p].tag == r->anc) return 1; p = m->el[p].parent; }
    return 0;
}
static uint32_t next(uint64_t *s) { *s = (*s * 1103515245ull + 12345) % 2147483648ull; return (uint32_t)((*s >> 16) & 0x7FFF); }
int main(void) {
    Matcher m = { malloc(2000 * sizeof(Elem)), 0, malloc(300 * sizeof(Rule)), 0 };
    uint64_t seed = 42;
    for (size_t i = 0; i < 2000; i++) {
        Elem e; e.tag = 1 + next(&seed) % 20; e.id = next(&seed) % 500; e.ncls = next(&seed) % 5; e.parent = -1;
        for (int k = 0; k < 4; k++) e.cls[k] = next(&seed) % 40;
        if (i > 0) e.parent = (int32_t)((size_t)next(&seed) % i);
        m.el[m.nel++] = e;
    }
    for (size_t i = 0; i < 300; i++) {
        uint8_t kind = (uint8_t)(next(&seed) % 3); uint32_t v;
        if (kind == 0) v = 1 + next(&seed) % 20; else if (kind == 1) v = next(&seed) % 500; else v = next(&seed) % 40;
        uint32_t anc = 0; if (next(&seed) % 2 == 0) anc = 1 + next(&seed) % 20;
        Rule r = { kind, v, anc, next(&seed) % 1000 }; m.ru[m.nru++] = r;
    }
    size_t cap = 16, n = 0; uint64_t *matched = malloc(cap * 8); uint64_t sum = 0; size_t pass;
    for (pass = 0; pass < 200; pass++) {
        for (size_t e = 0; e < m.nel; e++) {
            n = 0;
            for (size_t r = 0; r < m.nru; r++) if (matches(&m, r, e)) {
                if (n == cap) { cap *= 2; matched = realloc(matched, cap * 8); }
                matched[n++] = ((uint64_t)m.ru[r].spec << 16) | r;
            }
            for (size_t a = 1; a < n; a++) { uint64_t k = matched[a]; size_t b = a; while (b > 0 && matched[b - 1] > k) { matched[b] = matched[b - 1]; b--; } matched[b] = k; }
            for (size_t i = 0; i < n; i++) sum = (sum * 31 + matched[i]) % 1000000007ull;
        }
    }
    printf("%zu %zu %zu\n%llu\n", m.nel, m.nru, pass, (unsigned long long)sum);
    return 0;
}
