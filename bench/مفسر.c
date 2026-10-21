#include <stdio.h>
#include <stdint.h>
#include <stdlib.h>
enum { T_NUM = 1, T_BOOL = 2 };
typedef struct { uint8_t t; double n; } Value;
typedef struct { uint8_t op; int64_t a; } Insn;
typedef struct { Insn *code; size_t ncode; Value stack[64]; size_t sp; Value slots[8]; } Vm;
static void push(Vm *v, Value x) { v->stack[v->sp++] = x; }
static Value pop(Vm *v) { return v->stack[--v->sp]; }
static double num(Vm *v) { Value x = pop(v); if (x.t != T_NUM) return 0.0; return x.n; }
static double run(Vm *v) {
    size_t pc = 0;
    while (pc < v->ncode) {
        Insn t = v->code[pc++];
        switch (t.op) {
        case 0: push(v, (Value){T_NUM, (double)t.a}); break;
        case 1: push(v, v->slots[t.a]); break;
        case 2: v->slots[t.a] = pop(v); break;
        case 3: { double b = num(v), a = num(v); push(v, (Value){T_NUM, a + b}); break; }
        case 4: { double b = num(v), a = num(v); push(v, (Value){T_NUM, a - b}); break; }
        case 5: { double b = num(v), a = num(v); push(v, (Value){T_NUM, a * b}); break; }
        case 6: { double b = num(v), a = num(v); push(v, (Value){T_BOOL, a < b ? 1.0 : 0.0}); break; }
        case 7: { Value q = pop(v); if (q.n == 0.0) pc = (size_t)t.a; break; }
        case 8: pc = (size_t)t.a; break;
        case 9: { double b = num(v), a = num(v); int64_t r = (int64_t)a % (int64_t)b; push(v, (Value){T_NUM, (double)r}); break; }
        default: return num(v);
        }
    }
    return 0.0;
}
int main(void) {
    static const Insn prog[23] = {
        {0,0},{2,0},{0,0},{2,1},{1,0},{1,2},{6,0},{7,21},{1,1},{1,0},{1,0},{5,0},
        {0,7},{9,0},{3,0},{2,1},{1,0},{0,1},{3,0},{2,0},{8,4},{1,1},{10,0}};
    Vm *v = calloc(1, sizeof(Vm));
    v->code = malloc(sizeof prog); v->ncode = 0;
    for (int i = 0; i < 23; i++) v->code[v->ncode++] = prog[i];
    v->slots[2] = (Value){T_NUM, 20000000.0};
    double n = run(v);
    printf("%lld\n", (long long)n);
    return 0;
}
