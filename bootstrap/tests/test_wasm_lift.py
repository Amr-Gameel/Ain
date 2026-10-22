"""WebAssembly as an *input*: ``عين ارفع`` and ``عين ابني وحدة.wasm`` (``مترجم/رفع_واسم.عين``).

The lifter reads a ``.wasm`` module and writes it as Ain source over the runtime
``مكتبة/واسم_مرفوع.عين`` (linear memory with a bounds check per access, wasm's
traps, the float edge cases, WASI preview 1 over ``نظام.مضيف``).  That source goes
through the normal pipeline, so a module reaches every target Ain has.

What is judged, and by whom:

* **The round trip.**  Every program of ``tests/programs/`` and ``مترجم/اختبارات/``
  that builds for ``واسم٣٢`` is run under node (``c32/wasi_host.mjs``), then the same
  ``.wasm`` is lifted and built natively for the host, at ``-O1``, and at ``-O0`` too
  when node runs it in under two seconds (``-O0`` code over a bounds-checked memory
  is slow: the float-formatting suite takes minutes there).  Same stdout, same
  stderr, same exit code.  Node's V8 is the oracle; the lifter
  and Ain's wasm backend share no code, so a bug in either shows up as a difference.
* **A module Ain did not write.**  When clang can target ``wasm32``, a freestanding C
  program built by clang (``br_table`` from a ``switch``, ``call_indirect``, bulk
  memory, saturating truncation, sign extension, every float rounding) agrees with
  the same C built natively by clang and with node.
* **Traps.**  Divide by zero, ``INT_MIN / -1``, an access past the memory,
  ``unreachable`` and a bad indirect call each stop with exit code 134 and a
  ``فخ واسم:`` line, like node's host.
* **Libraries for a host.**  A module with no ``_start``, or one that imports
  anything but WASI, becomes a library that a host drives over a channel (Awwam
  on Owais; ``c32/wasm_native_host.mjs`` here).  ``c32/wasm_host_check.mjs`` runs
  the same calls against node's own ``WebAssembly`` and the lifted image: exports
  of every value type, imports back into JavaScript (nested calls included),
  memory read and written from JavaScript, ``externref``, imported globals and
  tables, every element-segment form, ``table.*``, ``ref.*``, ``call_indirect`` on
  a second table, and the traps.
* **SIMD.**  Every ``0xFD`` instruction (relaxed ones on inputs where they are
  deterministic) in one module, called on random and edge-case inputs, against
  node; and the C program again with clang's loop vectoriser on.
* **Refusals.**  What the lifter does not do (GC here) is refused with a reason,
  and no file is written.
"""

from __future__ import annotations

import concurrent.futures
import hashlib
import os
import platform
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
BOOTSTRAP = os.path.dirname(HERE)
PROJECT = os.path.dirname(BOOTSTRAP)
for path in (BOOTSTRAP, HERE):
    if path not in sys.path:
        sys.path.insert(0, path)

from test_spec_samples import stage0_build  # noqa: E402
from test_c_corpus import golden, suite_programs  # noqa: E402

ENTRY = os.path.join(PROJECT, "مترجم", "عين.عين")
LIBRARY = os.path.join(PROJECT, "مكتبة")
HOST = os.path.join(HERE, "c32", "wasi_host.mjs")
ROW = "واسم٣٢"
BUILD_TIMEOUT = 600.0
RUN_TIMEOUT = 120.0
#: البرنامج المرفوع بياخد أكتر من node (فحص حدود في كل وصول، والقسمة على ثابت لسه `div`).
LIFTED_TIMEOUT = 600.0
#: ‎-O0‎ بس للبرامج اللي node بيخلّصها في أقل من كده.
QUICK = 2.0
#: ‎-O0‎ هو الافتراضي ومالوش راية.
LEVEL = {"-O0": (), "-O1": ("-O1",)}

if sys.platform == "darwin":
    NATIVE = "ماك-arm64"
elif sys.platform.startswith("linux"):
    NATIVE = "لينكس-arm64" if platform.machine() in ("aarch64", "arm64") else "لينكس-x64"
else:
    NATIVE = "arm64" if platform.machine().lower() in ("arm64", "aarch64") else "x64"

#: (programs, suites) whose module must lift and agree; raise as the corpus grows.
#: Measured on Linux x64 2026-10-16: 58 and 198 build for واسم٣٢, and all of them agree.
FLOORS = (58, 198)


class WasmLift(unittest.TestCase):
    maxDiff = None
    _tmp: "tempfile.TemporaryDirectory[str] | None" = None
    _exe: "str | None" = None

    @classmethod
    def setUpClass(cls) -> None:
        if not shutil.which("node"):
            raise unittest.SkipTest("مفيش node")
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-lift-", ignore_cleanup_errors=True)
        exe = os.path.join(cls._tmp.name, "عين١.exe")
        ok, text = stage0_build(ENTRY, exe)
        if not ok:
            raise AssertionError("المترجم مش بيتبني بالمرحلة صفر:\n%s" % text[:4000])
        cls._exe = exe

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()
            cls._tmp = None

    def ain(self, *args: str) -> subprocess.CompletedProcess:
        assert self._exe
        return subprocess.run([self._exe, *args], capture_output=True, timeout=BUILD_TIMEOUT)

    @staticmethod
    def run_in(cmd: "list[str]", workdir: str, timeout: float = RUN_TIMEOUT) -> "tuple[object, bytes, bytes]":
        os.makedirs(workdir, exist_ok=True)
        try:
            done = subprocess.run(cmd, capture_output=True, timeout=timeout, cwd=workdir)
        except subprocess.TimeoutExpired:
            return "مهلة", b"", b""
        return done.returncode & 255, done.stdout.replace(b"\r\n", b"\n"), done.stderr.replace(b"\r\n", b"\n")

    def one(self, name: str, entry: str) -> "tuple[str, str]":
        assert self._tmp
        base = os.path.join(self._tmp.name, "p%s" % hashlib.sha1(name.encode("utf-8")).hexdigest()[:12])
        module = base + ".wasm"
        if self.ain("ابني", entry, "--مكتبة", LIBRARY, "--هدف", ROW, "--ناتج", module).returncode != 0:
            return "skip", ""
        started = time.monotonic()
        ref = self.run_in(["node", "--no-warnings", HOST, module], base + ".w")
        levels = ("-O1", "-O0") if time.monotonic() - started < QUICK else ("-O1",)
        for level in levels:
            image = base + level + ".exe"
            done = self.ain("ابني", module, "--مكتبة", LIBRARY, "--هدف", NATIVE, *LEVEL[level], "--ناتج", image)
            if done.returncode != 0:
                return "differs", "%s: الرفع ما اتبناش: %s" % (level, done.stderr.decode("utf-8", "replace")[-600:])
            got = self.run_in([image], base + level + ".d", LIFTED_TIMEOUT)
            if got != ref:
                return "differs", "%s: node %r / مرفوع %r" % (level, (ref[0], ref[1][-200:], ref[2][-200:]),
                                                          (got[0], got[1][-200:], got[2][-200:]))
        return "agrees", ""

    def sweep(self, items: "list[tuple[str, str]]") -> "dict[str, list[str]]":
        tally: "dict[str, list[str]]" = {"agrees": [], "differs": [], "skip": []}
        with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
            for (name, _), (kind, detail) in zip(items, pool.map(lambda it: self.one(*it), items)):
                tally[kind].append(name if not detail else "%s: %s" % (name, detail))
        return tally

    def test_the_golden_corpus_round_trips(self) -> None:
        tally = self.sweep(golden())
        print("\nرفع واسم على المدوّنة (%s): اتفق %d، اختلف %d" % (NATIVE, len(tally["agrees"]), len(tally["differs"])))
        self.assertEqual(tally["differs"], [], "\n".join(tally["differs"]))
        self.assertGreaterEqual(len(tally["agrees"]), FLOORS[0])

    def test_the_feature_suites_round_trip(self) -> None:
        tally = self.sweep(suite_programs())
        print("\nرفع واسم على الحزم (%s): اتفق %d، اختلف %d" % (NATIVE, len(tally["agrees"]), len(tally["differs"])))
        self.assertEqual(tally["differs"], [], "\n".join(tally["differs"]))
        self.assertGreaterEqual(len(tally["agrees"]), FLOORS[1])

    def test_lift_writes_source_next_to_the_module(self) -> None:
        """`ارفع` من غير `--ناتج` بيكتب `<الوحدة>.عين`، والمصدر بيستورد بيئة التشغيل بس."""
        assert self._tmp
        work = os.path.join(self._tmp.name, "ارفع")
        os.makedirs(work, exist_ok=True)
        source = os.path.join(work, "أهلا.عين")
        with open(source, "w", encoding="utf-8") as handle:
            handle.write('دالة ابدأ() {\n    اطبع("أهلا من وحدة مرفوعة")\n}\n')
        module = os.path.join(work, "أهلا.wasm")
        done = self.ain("ابني", source, "--مكتبة", LIBRARY, "--هدف", ROW, "--ناتج", module)
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace"))
        os.remove(source)
        done = self.ain("ارفع", module)
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace"))
        with open(source, encoding="utf-8") as handle:
            text = handle.read()
        self.assertIn("هات واسم_مرفوع باسم ر", text)
        self.assertIn("دالة ابدأ()", text)
        # و«ابني» على الوحدة نفسها: الناتج جنبها باسمها، والملف المؤقت اتمسح.
        done = self.ain("ابني", module, "--مكتبة", LIBRARY, "--هدف", NATIVE)
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace"))
        image = os.path.join(work, "أهلا" if NATIVE.startswith(("لينكس", "ماك")) else "أهلا.exe")
        ran = self.run_in([image], work)
        self.assertEqual(ran, (0, "أهلا من وحدة مرفوعة\n".encode("utf-8"), b""))

    def test_a_gc_module_is_refused(self) -> None:
        assert self._tmp
        # ‏(type (struct)) — نوع GC في قسم الأنواع.
        module = os.path.join(self._tmp.name, "gc.wasm")
        with open(module, "wb") as handle:
            handle.write(b"\0asm\1\0\0\0" + bytes([1, 3, 1, 0x5F, 0]))
        out = os.path.join(self._tmp.name, "gc.عين")
        done = self.ain("ارفع", module, "--ناتج", out)
        self.assertEqual(done.returncode, 1)
        self.assertIn("GC", done.stderr.decode("utf-8", "replace"))
        self.assertFalse(os.path.exists(out))


CLANG_C = r"""
typedef unsigned long size_t; typedef unsigned long long u64; typedef long long i64; typedef unsigned u32;
#ifdef __wasm__
typedef struct { const void *b; size_t n; } iov;
__attribute__((import_module("wasi_snapshot_preview1"),import_name("fd_write"))) int fd_write(int,const iov*,int,int*);
__attribute__((import_module("wasi_snapshot_preview1"),import_name("proc_exit"))) void proc_exit(int);
static void out(const char*s,size_t n){iov v={s,n};int w;fd_write(1,&v,1,&w);}
#define GROW(n) __builtin_wasm_memory_grow(0,n)
#define SIZE() __builtin_wasm_memory_size(0)
#else
#include <unistd.h>
static void out(const char*s,size_t n){write(1,s,n);}
static long pages=2; static long GROW(long n){long o=pages;pages+=n;return o;} static long SIZE(void){return pages;}
#endif
static char buf[256]; static int bl;
static void flush(void){out(buf,bl);bl=0;}
static void pc(char c){buf[bl++]=c;if(bl==256)flush();}
static void pu(u64 v){char t[24];int n=0;do{t[n++]='0'+v%10;v/=10;}while(v);while(n)pc(t[--n]);}
static void pi(i64 v){if(v<0){pc('-');pu(-(u64)v);}else pu(v);}
static void px(u64 v){for(int i=60;i>=0;i-=4)pc("0123456789abcdef"[(v>>i)&15]);}
static void pd(double d){ union{double d;u64 u;}x={d}; px(x.u);}
static void pf(float f){ union{float f;u32 u;}x={f}; px(x.u);}
__attribute__((noinline)) static int classify(int x){switch(x){case 0:return 10;case 1:return 21;case 2:return 33;
  case 3:return 47;case 5:return 52;case 8:return 99;default:return -1;}}
typedef i64 (*op)(i64,i64);
static i64 add(i64 a,i64 b){return a+b;} static i64 mul(i64 a,i64 b){return a*b;}
static i64 sdiv(i64 a,i64 b){return a/b;} static i64 urem(i64 a,i64 b){return (u64)a%(u64)b;}
static op ops[4]={add,mul,sdiv,urem};
__attribute__((noinline)) static u64 fib(int n){return n<2?n:fib(n-1)+fib(n-2);}
volatile double vd[]={0.0,-0.0,1.5,-2.5,3.7,1e300,-1e-300,4294967296.0,9.3e18,-9.2e18,0.49999999999999994,2.5,-3.5};
volatile float vf[]={0.0f,-1.25f,3.5f,1e30f,-7.75f,16777217.0f,2.5f};
volatile u64 vu[]={0,1,0x7fffffffffffffffULL,0x8000000000000000ULL,0xffffffffffffffffULL,12345678901234567ULL,
  0x1fffffffffffffULL,0x20000000000001ULL};
volatile int vi[]={0,1,-1,2147483647,-2147483647-1,123456,-98765};
static unsigned char big[100000];
int main(void){
  i64 h=0;
  for(int i=0;i<12;i++){pi(classify(i));pc(' ');} pc('\n');
  for(int i=0;i<4;i++){pi(ops[i](1000003,-7));pc(' ');pi(ops[i](-1000003,13));pc(' ');} pc('\n');
  pu(fib(27));pc('\n');
  for(unsigned i=0;i<sizeof vd/sizeof vd[0];i++){double d=vd[i];
    pd(__builtin_sqrt(d<0?-d:d));pc(' ');pd(__builtin_floor(d));pc(' ');pd(__builtin_ceil(d));pc(' ');
    pd(__builtin_trunc(d));pc(' ');pd(__builtin_nearbyint(d));pc(' ');pd(__builtin_copysign(3.0,d));pc(' ');
    pf((float)d);pc(' ');
    if(d>-9.2e18&&d<9.2e18){pi((i64)d);pc(' ');} if(d>=0&&d<1.8e19){pu((u64)d);pc(' ');}
    if(d>-2147483649.0&&d<2147483648.0){pi((int)d);pc(' ');} if(d>-1&&d<4294967296.0){pu((u32)d);}
    pc('\n');}
  for(unsigned i=0;i<sizeof vu/sizeof vu[0];i++){u64 u=vu[i];pd((double)u);pc(' ');pf((float)u);pc(' ');
    pd((double)(i64)u);pc(' ');pf((float)(i64)u);pc(' ');
    pu(__builtin_clzll(u|1));pc(' ');pu(__builtin_ctzll(u|0x8000000000000000ULL));pc(' ');pu(__builtin_popcountll(u));
    pc(' ');px((u<<13)|(u>>51));pc(' ');pi((i64)u>>7);pc(' ');pu(u>>7);pc(' ');pu((u32)u*(u32)2654435761u);pc('\n');}
  for(unsigned i=0;i<sizeof vi/sizeof vi[0];i++){int x=vi[i];pi((signed char)x);pc(' ');pi((short)x);pc(' ');
    pi((i64)x);pc(' ');pu((u32)x);pc(' ');pf((float)x);pc(' ');pd((double)x);pc(' ');pd((double)(u32)x);pc(' ');
    pi(x/7);pc(' ');pi(x%7);pc(' ');pu((u32)x/7u);pc(' ');pi(x<0);pc('\n');}
  for(unsigned i=0;i<sizeof vf/sizeof vf[0];i++){float f=vf[i];pf(__builtin_sqrtf(f<0?-f:f));pc(' ');
    pf(__builtin_floorf(f));pc(' ');pf(__builtin_nearbyintf(f));pc(' ');pd(f);pc('\n');}
  for(int i=0;i<100000;i++)big[i]=(unsigned char)(i*31+7);
  for(int i=0;i<100000;i++)h=h*1099511628211LL+big[i];
  __builtin_memmove(big+10,big,50000); __builtin_memset(big+70000,0xAB,1000);
  for(int i=0;i<100000;i+=97)h^=big[i]*(i64)i;
  pi(h);pc('\n');
  long s0=SIZE(); long g=GROW(3); pi(SIZE()-s0);pc(' ');pi(g==s0);pc('\n');
  flush(); return 3;
}
#ifdef __wasm__
void _start(void){int r=main();flush();proc_exit(r);}
#endif
"""

#: كل فخ: جسم `main` ورسالته.
TRAPS = (
    ("volatile int z=0; return 5/z;", "قسمة صحيحة على صفر"),
    ("volatile int m=-2147483647-1, n=-1; return m/n;", "فيض في القسمة الصحيحة"),
    ("volatile int *p=(int*)0x7ffffff0; return *p;", "وصول برّه الذاكرة"),
    ("__builtin_trap(); return 0;", "unreachable"),
    ("typedef int(*f)(void); volatile f g=(f)7; return g();", "نداء غير مباشر"),
)

THREADS_C = r"""
// ‏wasi-threads: أربع خيوط بتزوّد عدّادات ذرّية، و`_start` بيستنى بـ`wait32` لحد ما يخلصوا.
#define N 4
#define M 20000
__attribute__((import_module("wasi"), import_name("thread-spawn"))) int thread_spawn(void *arg);
__attribute__((import_module("wasi_snapshot_preview1"), import_name("proc_exit"))) _Noreturn void proc_exit(int);
static int counter, done, ids[N + 1];
static long long sum;
static const char tag[] = "data segment";
__attribute__((export_name("wasi_thread_start"))) void wasi_thread_start(int tid, void *arg) {
  int k = (int)(long)arg;
  ids[k] = tid;
  for (int i = 0; i < M; i++) {
    __atomic_fetch_add(&counter, 1, __ATOMIC_SEQ_CST);
    __atomic_fetch_add(&sum, (long long)k * tag[k], __ATOMIC_SEQ_CST);
  }
  __atomic_fetch_add(&done, 1, __ATOMIC_SEQ_CST);
  __builtin_wasm_memory_atomic_notify(&done, 1);
}
void _start(void) {
  for (int k = 1; k <= N; k++)
    if (thread_spawn((void *)(long)k) <= 0) proc_exit(10);
  int d;
  while ((d = __atomic_load_n(&done, __ATOMIC_SEQ_CST)) < N) __builtin_wasm_memory_atomic_wait32(&done, d, -1);
  if (counter != N * M) proc_exit(11);
  long long want = 0;
  for (int k = 1; k <= N; k++) want += (long long)M * k * tag[k];
  if (sum != want) proc_exit(12);
  for (int k = 1; k <= N; k++)
    for (int j = 1; j < k; j++)
      if (ids[k] <= 0 || ids[k] == ids[j]) proc_exit(13);
  if (__builtin_wasm_memory_atomic_wait32(&done, N + 1, -1) != 1) proc_exit(14);
  if (__builtin_wasm_memory_atomic_wait32(&done, N, 2000000) != 2) proc_exit(15);
  proc_exit(42);
}
"""


WASM_FLAGS = ("--target=wasm32", "-nostdlib", "-mbulk-memory", "-mnontrapping-fptoint", "-msign-ext",
              "-Wl,--no-entry", "-Wl,--export=_start")


def clang_for_wasm() -> "str | None":
    """clang بيعرف wasm32 ومعاه wasm-ld، والا مفيش."""
    for name in ("clang", "/opt/homebrew/opt/llvm/bin/clang"):
        found = shutil.which(name)
        if not found:
            continue
        probe = subprocess.run([found, "--print-targets"], capture_output=True, timeout=60)
        if b"wasm32" in probe.stdout and (shutil.which("wasm-ld") or os.path.exists(os.path.join(os.path.dirname(found), "wasm-ld"))):
            return found
    return None


class ClangModules(unittest.TestCase):
    """وحدات من clang: الرافع بيقرا اللي ما كتبناهوش."""

    _tmp: "tempfile.TemporaryDirectory[str] | None" = None
    _exe: "str | None" = None
    _clang: "str | None" = None

    @classmethod
    def setUpClass(cls) -> None:
        if not shutil.which("node"):
            raise unittest.SkipTest("مفيش node")
        cls._clang = clang_for_wasm()
        if not cls._clang:
            raise unittest.SkipTest("مفيش clang بيطلّع wasm32 (ومعاه wasm-ld)")
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-lift-c-", ignore_cleanup_errors=True)
        exe = os.path.join(cls._tmp.name, "عين١.exe")
        ok, text = stage0_build(ENTRY, exe)
        if not ok:
            raise AssertionError("المترجم مش بيتبني بالمرحلة صفر:\n%s" % text[:4000])
        cls._exe = exe

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()
            cls._tmp = None

    def module(self, name: str, text: str, *flags: str) -> str:
        assert self._tmp and self._clang
        source = os.path.join(self._tmp.name, name + ".c")
        with open(source, "w", encoding="utf-8") as handle:
            handle.write(text)
        out = os.path.join(self._tmp.name, name + ".wasm")
        done = subprocess.run([self._clang, *WASM_FLAGS, "-O2", *flags, "-o", out, source], capture_output=True, timeout=120)
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace"))
        return out

    def lifted(self, module: str, level: str) -> subprocess.CompletedProcess:
        assert self._exe
        image = module + level + ".exe"
        done = subprocess.run([self._exe, "ابني", module, "--مكتبة", LIBRARY, "--هدف", NATIVE, *LEVEL[level], "--ناتج", image],
                              capture_output=True, timeout=BUILD_TIMEOUT)
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace"))
        return subprocess.run([image], capture_output=True, timeout=RUN_TIMEOUT)

    def test_a_c_program_agrees_with_node(self) -> None:
        module = self.module("برنامج", CLANG_C)
        ref = subprocess.run(["node", "--no-warnings", HOST, module], capture_output=True, timeout=RUN_TIMEOUT)
        self.assertEqual(ref.returncode, 3, ref.stderr.decode("utf-8", "replace"))
        for level in ("-O0", "-O1"):
            got = self.lifted(module, level)
            self.assertEqual((got.returncode, got.stdout), (3, ref.stdout), level)

    def test_a_vectorised_c_program_agrees_with_node(self) -> None:
        # نفس البرنامج والـclang بيحوّل اللفات لـSIMD.
        module = self.module("متجه", CLANG_C, "-O3", "-msimd128", "-mrelaxed-simd")
        with open(module, "rb") as handle:
            self.assertIn(b"\xfd", handle.read())
        ref = subprocess.run(["node", "--no-warnings", HOST, module], capture_output=True, timeout=RUN_TIMEOUT)
        self.assertEqual(ref.returncode, 3, ref.stderr.decode("utf-8", "replace"))
        for level in ("-O0", "-O1"):
            got = self.lifted(module, level)
            self.assertEqual((got.returncode, got.stdout), (3, ref.stdout), level)

    def test_a_wasi_threads_program(self) -> None:
        # ذاكرة مشتركة و`__wasm_init_memory` في قسم البداية، وخيوط حقيقية: الخروج ٤٢ معناه إن كل العدّادات مظبوطة
        # وإن `wait` رجّعت ١ لقيمة غلط و٢ بعد المهلة. node ما عندوش `thread-spawn` فمفيش مرجع غير ده.
        module = self.module("خيوط", THREADS_C, "-matomics", "-Wl,--shared-memory,--max-memory=1048576,--export-memory")
        for level in ("-O0", "-O1"):
            for _ in range(5):
                got = self.lifted(module, level)
                self.assertEqual(got.returncode, 42, level + got.stderr.decode("utf-8", "replace"))

    def test_threads_with_exceptions_are_refused(self) -> None:
        # ‏`thread-spawn` وعلامة: الاستثناء المعلّق في بيئة التشغيل مش لكل خيط، فبيترفض بالاسم.
        assert self._tmp
        module = self.module("خيوط_واستثناء", THREADS_C, "-matomics", "-Wl,--shared-memory,--max-memory=1048576,--export-memory")
        with open(module, "rb") as handle:
            data = handle.read()
        with open(module, "wb") as handle:
            # نوع ‎() -> ()‎ في آخر قسم الأنواع، وقسم علامات (١٣) فيه علامة منه قبل قسم العوام أو التصديرات.
            sections, at = [], 8
            while at < len(data):
                size, width = 0, 0
                while True:
                    size |= (data[at + 1 + width] & 0x7F) << (7 * width)
                    width += 1
                    if data[at + width] < 0x80:
                        break
                sections.append((data[at], data[at + 1 + width:at + 1 + width + size]))
                at += 1 + width + size
            assert sections[0][0] == 1 and sections[0][1][0] < 0x80
            types = sections[0][1][0]
            sections[0] = (1, bytes([types + 1]) + sections[0][1][1:] + b"\x60\x00\x00")
            place = next(i for i, (kind, _) in enumerate(sections) if kind in (6, 7))
            sections.insert(place, (13, _vec([b"\x00" + _u(types)])))
            handle.write(data[:8] + b"".join(_sec(kind, body) for kind, body in sections))
        assert self._exe
        done = subprocess.run([self._exe, "ارفع", module, "--ناتج", module + ".عين"], capture_output=True, timeout=BUILD_TIMEOUT)
        self.assertEqual(done.returncode, 1)
        self.assertIn("الاستثناءات جوّه الخيوط", done.stderr.decode("utf-8", "replace"))

    def test_traps(self) -> None:
        for i, (body, message) in enumerate(TRAPS):
            text = ('__attribute__((import_module("wasi_snapshot_preview1"),import_name("proc_exit"))) '
                    "void proc_exit(int); int main(void){ %s } void _start(void){proc_exit(main());}\n" % body)
            module = self.module("فخ%d" % i, text)
            ref = subprocess.run(["node", "--no-warnings", HOST, module], capture_output=True, timeout=RUN_TIMEOUT)
            got = self.lifted(module, "-O1")
            self.assertEqual((ref.returncode & 255, got.returncode & 255), (134, 134), body)
            self.assertIn(message, got.stderr.decode("utf-8", "replace"), body)


# ═══════════════════ مكتبات بيشغّلها مضيف ═══════════════════

CHECK = os.path.join(HERE, "c32", "wasm_host_check.mjs")
SIMD_CHECK = os.path.join(HERE, "c32", "wasm_simd_check.mjs")
ATOMIC_CHECK = os.path.join(HERE, "c32", "wasm_atomic_check.mjs")

HOST_CALLS_C = r"""
#include <stdint.h>
#define IMP(n) __attribute__((import_module("env"), import_name(#n)))
#define EXP(n) __attribute__((export_name(#n)))
IMP(log_i32) void log_i32(int32_t);
IMP(add_f64) double add_f64(double, double);
IMP(get_i64) int64_t get_i64(int64_t);
static int counter = 0;
char buf[256];
EXP(add) int32_t add(int32_t a, int32_t b) { return a + b; }
EXP(bump) int32_t bump(void) { log_i32(counter); return ++counter; }
EXP(mix) double mix(float a, double b) { return add_f64(a, b) * 2; }
EXP(big) int64_t big(int64_t x) { return get_i64(x * 3) + 1; }
EXP(fill) char* fill(int n) { for (int i = 0; i < n && i < 255; i++) buf[i] = 'a' + i % 26; buf[n<255?n:255]=0; return buf; }
EXP(sum) int32_t sum(const unsigned char* p, int n) { int s = 0; for (int i = 0; i < n; i++) s += p[i]; return s; }
typedef int (*fn)(int);
static int dbl(int x) { return 2*x; }
static int sq(int x) { return x*x; }
fn tbl[] = { dbl, sq };
EXP(apply) int apply(int which, int x) { return tbl[which & 1](x); }
EXP(div) int dv(int a, int b) { return a / b; }
EXP(recurse) int recurse(int n);
IMP(back) int back(int);
int recurse(int n) { return n <= 0 ? 0 : 1 + back(n - 1); }
"""

HOST_EXTERNREF_C = r"""
#define IMP(n) __attribute__((import_module("env"), import_name(#n)))
#define EXP(n) __attribute__((export_name(#n)))
static __externref_t ext[0];
IMP(use) int use(__externref_t, int);
IMP(make) __externref_t make(int);
EXP(keep) int keep(__externref_t r) { int n = __builtin_wasm_table_grow(ext, r, 1); return n; }
EXP(get) __externref_t get(int i) { return __builtin_wasm_table_get(ext, i); }
EXP(size) int size(void) { return __builtin_wasm_table_size(ext); }
EXP(nul) __externref_t nul(void) { return __builtin_wasm_ref_null_extern(); }
EXP(touse) int touse(int i, int x) { return use(__builtin_wasm_table_get(ext, i), x); }
EXP(mk) int mk(int x) { __externref_t r = make(x); __builtin_wasm_table_grow(ext, r, 1); return __builtin_wasm_table_size(ext); }
EXP(fillnull) void fillnull(int i, int n) { __builtin_wasm_table_fill(ext, i, __builtin_wasm_ref_null_extern(), n); }
static int tw(int x) { return x * 2; }
static int th(int x) { return x * 3; }
EXP(oob) __externref_t oob(int i) { return __builtin_wasm_table_get(ext, i); }
"""

def _u(n: int) -> bytes:
    out = bytearray()
    while True:
        b, n = n & 0x7F, n >> 7
        if not n:
            out.append(b)
            return bytes(out)
        out.append(b | 0x80)


def _s(n: int) -> bytes:
    out = bytearray()
    while True:
        b, n = n & 0x7F, n >> 7
        if (n == 0 and not b & 0x40) or (n == -1 and b & 0x40):
            out.append(b)
            return bytes(out)
        out.append(b | 0x80)


def _vec(items: "list[bytes]") -> bytes:
    return _u(len(items)) + b"".join(items)


def _name(text: str) -> bytes:
    raw = text.encode()
    return _u(len(raw)) + raw


def _sec(i: int, body: bytes) -> bytes:
    return bytes([i]) + _u(len(body)) + body


W_I32, W_I64, W_F32, W_F64, W_FUNCREF, W_EXTERNREF = 0x7F, 0x7E, 0x7D, 0x7C, 0x70, 0x6F


def _ft(params: "list[int]", results: "list[int]") -> bytes:
    return b"\x60" + _vec([bytes([x]) for x in params]) + _vec([bytes([x]) for x in results])


def tables_module() -> bytes:
    """الوحدة بتاعة سيناريو «tables» في `c32/wasm_host_check.mjs` (مفيش wat2wasm، فبالبايتات)."""
    types = [_ft([W_I32], [W_I32]), _ft([], [W_I32]), _ft([W_I32], [W_FUNCREF]), _ft([W_FUNCREF], [W_I32]),
             _ft([W_I32, W_I32], [W_I32]), _ft([], []), _ft([W_I32], []), _ft([W_F64], [W_F64])]
    imports = [_name("env") + _name("g_base") + b"\x03" + bytes([W_I32, 0]),
               _name("env") + _name("g_add") + b"\x03" + bytes([W_I32, 0]),
               _name("env") + _name("g_f") + b"\x03" + bytes([W_F64, 0]),
               _name("env") + _name("tbl") + b"\x01" + bytes([W_FUNCREF, 0]) + _u(4),
               _name("env") + _name("cb") + b"\x00" + _u(0)]
    # الدوال المعرّفة من ١: dbl sq one getf callt call0 isnull grow size init drop copy bump gf loc sel gref bad start
    F = ["dbl", "sq", "one", "getf", "callt", "call0", "isnull", "grow", "size", "init", "drop", "copy",
         "bump", "gf", "loc", "sel", "gref", "bad", "start"]
    ix = {n: i + 1 for i, n in enumerate(F)}
    sig = {"dbl": 0, "sq": 0, "one": 1, "getf": 2, "callt": 4, "call0": 4, "isnull": 3, "grow": 0, "size": 1,
           "init": 6, "drop": 5, "copy": 5, "bump": 1, "gf": 7, "loc": 1, "sel": 2, "gref": 1, "bad": 1, "start": 5}
    E = 0x0B
    def L(i): return b"\x20" + _u(i)
    def c32(v): return b"\x41" + _s(v)
    def rf(n): return b"\xD2" + _u(ix[n])
    body = {
        "dbl": L(0) + c32(2) + b"\x6C",
        "sq": L(0) + L(0) + b"\x6C",
        "one": c32(1),
        "getf": L(0) + b"\x25" + _u(1),
        "callt": L(0) + L(1) + b"\x11" + _u(0) + _u(1),
        "call0": L(0) + L(1) + b"\x11" + _u(0) + _u(0),
        "isnull": L(0) + b"\xD1",
        "grow": rf("sq") + L(0) + b"\xFC" + _u(15) + _u(1),
        "size": b"\xFC" + _u(16) + _u(1),
        "init": L(0) + c32(0) + c32(2) + b"\xFC" + _u(12) + _u(1) + _u(1),
        "drop": b"\xFC" + _u(13) + _u(1),
        "copy": c32(0) + c32(1) + c32(1) + b"\xFC" + _u(14) + _u(1) + _u(0),
        "bump": b"\x23" + _u(3) + c32(1) + b"\x6A" + b"\x24" + _u(3) + b"\x23" + _u(3) + b"\x23" + _u(1) + b"\x6A" + b"\x10" + _u(0),
        "gf": L(0) + b"\x23" + _u(2) + b"\xA0",
        "sel": rf("dbl") + b"\xD0\x70" + L(0) + b"\x1C" + _u(1) + bytes([W_FUNCREF]),
        "gref": c32(0) + b"\x23" + _u(4) + b"\x26" + _u(1) + c32(5) + c32(0) + b"\x11" + _u(0) + _u(1),
        "bad": c32(0) + b"\x11" + _u(1) + _u(1),
        "start": b"\x23" + _u(3) + c32(1) + b"\x6A" + b"\x24" + _u(3),
    }
    codes = []
    for n in F:
        locs = _vec([_u(1) + bytes([W_FUNCREF])]) if n == "loc" else _vec([])
        b = body.get(n, L(0) + b"\xD1")
        f = locs + b + bytes([E])
        codes.append(_u(len(f)) + f)
    globals_ = [bytes([W_I32, 1]) + c32(100) + bytes([E]),
                bytes([W_FUNCREF, 0]) + rf("dbl") + bytes([E])]
    exports = [_name(n) + b"\x00" + _u(ix[n]) for n in F if n not in ("dbl", "sq", "one", "start")]
    exports += [_name("counter") + b"\x03" + _u(3), _name("base") + b"\x03" + _u(0),
                _name("t1") + b"\x01" + _u(1), _name("t0") + b"\x01" + _u(0)]
    elems = [b"\x00" + b"\x23" + _u(0) + bytes([E]) + _vec([_u(ix["dbl"]), _u(ix["sq"])]),
             b"\x01\x00" + _vec([_u(ix["sq"]), _u(ix["one"])]),
             b"\x03\x00" + _vec([_u(ix["dbl"]), _u(ix["sq"])]),
             b"\x02" + _u(1) + c32(0) + bytes([E]) + b"\x00" + _vec([_u(ix["dbl"])]),
             b"\x06" + _u(1) + c32(1) + bytes([E]) + bytes([W_FUNCREF]) + _vec([b"\xD0\x70" + bytes([E])])]
    m = b"\0asm\1\0\0\0"
    m += _sec(1, _vec(types)) + _sec(2, _vec(imports))
    m += _sec(3, _vec([_u(sig[n]) for n in F]))
    m += _sec(4, _vec([bytes([W_FUNCREF, 1]) + _u(2) + _u(10)]))
    m += _sec(6, _vec(globals_)) + _sec(7, _vec(exports)) + _sec(8, _u(ix["start"]))
    m += _sec(9, _vec(elems)) + _sec(10, _vec(codes))
    return m


W_V128, W_EXNREF = 0x7B, 0x69


#: الدوال اللي فيها الاستثناءات القديمة (`try`/`catch`/`delegate`/`rethrow`). node ٢٦ (V8) بيرفض وحدة فيها القديمة والجديدة
#: (`try_table`/`throw_ref`) مع بعض، فكل نوع في وحدة لوحده وجسم التانية فيها `unreachable`.
EH_LEGACY = ("legacy", "deleg", "legloop")
EH_PLAIN = ("escape", "through", "thrower", "mid")


def eh_module(legacy: bool = False) -> bytes:
    """الوحدة بتاعة سيناريو «exceptions»: ‏`try_table` بكل المسكات، و`exnref`، واستثناءات رايحة جاية مع JS (‏`JSTag`،
    وعلامة مستوردة، ونداء جوّه نداء) — أو مع `legacy` سيناريو «exceptions_legacy»: ‏`try`/`catch`/`delegate`/`rethrow`."""
    types = [_ft([W_I32], [W_I32]), _ft([W_I32], []), _ft([W_I32, W_I64], []), _ft([], []),
             _ft([W_EXTERNREF], []), _ft([W_V128, W_F64], []), _ft([W_I32], [W_EXTERNREF]),
             _ft([], [W_I32, W_I64]), _ft([], [W_I32, W_I64, W_EXNREF]), _ft([], [W_V128, W_F64])]
    imports = [_name("env") + _name("jsthrow") + b"\x00" + _u(1),
               _name("env") + _name("wasmthrow") + b"\x00" + _u(1),
               _name("env") + _name("cb") + b"\x00" + _u(0),
               _name("env") + _name("tagE") + b"\x04\x00" + _u(1),
               _name("env") + _name("jstag") + b"\x04\x00" + _u(4)]
    F = ["basic", "ref", "all", "nomatch", "legacy", "deleg", "escape", "jscatch", "jstag", "jswasm", "through",
         "rethrowout", "thrower", "mid", "stress", "vpay", "trapin", "nested", "jsref", "legloop"]
    ix = {n: i + 3 for i, n in enumerate(F)}
    sig = {n: 0 for n in F}
    sig["jstag"], sig["thrower"] = 6, 1
    E, UNR, RET, DROP = b"\x0B", b"\x00", b"\x0F", b"\x1A"
    def L(i): return b"\x20" + _u(i)
    def S(i): return b"\x21" + _u(i)
    def c32(v): return b"\x41" + _s(v)
    def c64(v): return b"\x42" + _s(v)
    def blk(bt): return b"\x02" + bt
    def T(i): return _s(i)
    def tt(bt, *catches): return b"\x1F" + bt + _vec(list(catches))
    def catch(tag, l): return b"\x00" + _u(tag) + _u(l)
    def catch_ref(tag, l): return b"\x01" + _u(tag) + _u(l)
    def catch_all(l): return b"\x02" + _u(l)
    def catch_all_ref(l): return b"\x03" + _u(l)
    def throw(t): return b"\x08" + _u(t)
    def call(n): return b"\x10" + _u(ix[n] if isinstance(n, str) else n)
    V, I32, X64, NEXN = b"\x40", bytes([W_I32]), b"\xAC", bytes([W_EXNREF])
    ADD, WRAP = b"\x6A", b"\xA7"
    body = {
        "basic": blk(T(7)) + tt(I32, catch(2, 0)) + L(0) + b"\x04\x40" + L(0) + L(0) + X64 + c64(2) + b"\x7E" + throw(2) + E
                 + c32(100) + E + RET + E + WRAP + ADD + c32(7) + ADD,
        "ref": blk(T(7)) + tt(V, catch(2, 0)) + blk(T(8)) + tt(V, catch_ref(2, 0)) + L(0) + L(0) + X64 + throw(2) + E + UNR + E
               + S(1) + DROP + DROP + L(1) + b"\x0A" + E + UNR + E + WRAP + ADD + c32(1) + ADD,
        "all": blk(V) + tt(V, catch_all(0)) + L(0) + call("mid") + RET + E + E + c32(-1),
        "nomatch": blk(T(7)) + tt(V, catch(2, 0)) + blk(V) + tt(V, catch(3, 0)) + L(0) + c64(5) + throw(2) + E + E
                   + c32(55) + RET + E + UNR + E + WRAP + ADD,
        "legacy": b"\x06" + I32 + b"\x06" + I32 + L(0) + c64(9) + throw(2) + b"\x07" + _u(2) + DROP
                  + L(0) + c32(1) + b"\x4A" + b"\x04\x40" + b"\x09" + _u(1) + E + c32(1000) + ADD
                  + b"\x19" + c32(-5) + E + b"\x07" + _u(2) + DROP + c32(2000) + ADD + E,
        "deleg": b"\x06" + I32 + b"\x06" + I32 + L(0) + b"\x04\x40" + L(0) + c64(30) + throw(2) + E + c32(7)
                 + b"\x18" + _u(0) + b"\x07" + _u(2) + WRAP + ADD + b"\x19" + c32(-1) + E,
        "escape": L(0) + c64(77) + throw(2),
        "jscatch": blk(V) + tt(V, catch_all(0)) + L(0) + call(0) + c32(1) + RET + E + E + c32(0),
        "jstag": blk(bytes([W_EXTERNREF])) + tt(V, catch(1, 0)) + L(0) + call(0) + b"\xD0\x6F" + RET + E + UNR + E,
        "jswasm": blk(I32) + tt(V, catch(0, 0)) + L(0) + call(1) + c32(-1) + RET + E + UNR + E + c32(1) + ADD,
        "through": L(0) + call(0) + c32(9),
        "rethrowout": blk(NEXN) + tt(V, catch_all_ref(0)) + L(0) + c64(8) + throw(2) + E + UNR + E + b"\x0A",
        "thrower": L(0) + c32(5) + b"\x4A" + b"\x04\x40" + L(0) + c64(0) + throw(2) + E,
        "mid": L(0) + call("thrower") + L(0) + c32(3) + b"\x6C",
        "stress": b"\x03\x40" + blk(T(7)) + tt(V, catch(2, 0)) + L(1) + L(1) + X64 + throw(2) + E + UNR + E
                  + WRAP + ADD + L(2) + ADD + S(2) + L(1) + c32(1) + ADD + b"\x22" + _u(1) + L(0) + b"\x48"
                  + b"\x0D" + _u(0) + E + L(2),
        "vpay": blk(T(9)) + tt(V, catch(4, 0)) + L(0) + b"\xFD" + _u(17) + b"\x44" + struct.pack("<d", 1.5) + throw(4)
                + E + UNR + E + b"\xAA" + S(1) + b"\xFD" + _u(27) + b"\x02" + L(1) + ADD,
        "trapin": blk(V) + tt(V, catch_all(0)) + UNR + E + E + c32(0),
        "nested": blk(T(7)) + tt(V, catch(2, 0)) + L(0) + call(2) + RET + E + UNR + E + WRAP + ADD,
        "jsref": blk(NEXN) + tt(V, catch_all_ref(0)) + L(0) + call(0) + c32(0) + RET + E + UNR + E + b"\x0A",
        "legloop": b"\x03\x40" + b"\x06\x40" + throw(3) + b"\x07" + _u(3) + L(1) + c32(1) + ADD + b"\x22" + _u(1)
                   + L(0) + b"\x48" + b"\x0D" + _u(1) + E + E + L(1),
    }
    local_decls = {"ref": [(1, W_EXNREF)], "stress": [(2, W_I32)], "vpay": [(1, W_I32)], "legloop": [(1, W_I32)]}
    codes = []
    for n in F:
        kept = n in EH_PLAIN or (n in EH_LEGACY) == legacy
        locals_ = _vec([_u(k) + bytes([t]) for k, t in local_decls.get(n, [])] if kept else [])
        b = locals_ + (body[n] if kept else UNR) + E
        codes.append(_u(len(b)) + b)
    exports = [_name(n) + b"\x00" + _u(ix[n]) for n in F if n not in ("thrower", "mid")]
    exports.append(_name("t0") + b"\x04" + _u(2))
    tags = [b"\x00" + _u(2), b"\x00" + _u(3), b"\x00" + _u(5)]
    m = b"\0asm\1\0\0\0" + _sec(1, _vec(types)) + _sec(2, _vec(imports)) + _sec(3, _vec([_u(sig[n]) for n in F]))
    m += _sec(13, _vec(tags)) + _sec(7, _vec(exports)) + _sec(10, _vec(codes))
    return m


class HostModules(unittest.TestCase):
    """الوحدة المكتبة: مضيف بينده تصديراتها على قناة، وهي بتنده استيراداته — زي عوّام في المتصفح."""

    _tmp: "tempfile.TemporaryDirectory[str] | None" = None
    _exe: "str | None" = None
    _clang: "str | None" = None

    @classmethod
    def setUpClass(cls) -> None:
        if os.name == "nt":
            raise unittest.SkipTest("كعب المضيف بيستعمل FIFO (لينكس وماك)")
        if not shutil.which("node") or not shutil.which("mkfifo"):
            raise unittest.SkipTest("مفيش node أو mkfifo")
        cls._clang = clang_for_wasm()
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-lift-host-", ignore_cleanup_errors=True)
        exe = os.path.join(cls._tmp.name, "عين١.exe")
        ok, text = stage0_build(ENTRY, exe)
        if not ok:
            raise AssertionError("المترجم مش بيتبني بالمرحلة صفر:\n%s" % text[:4000])
        cls._exe = exe

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()
            cls._tmp = None

    def clang(self, name: str, text: str, *flags: str) -> str:
        if not self._clang:
            self.skipTest("مفيش clang بيطلّع wasm32 (ومعاه wasm-ld)")
        assert self._tmp
        source = os.path.join(self._tmp.name, name + ".c")
        with open(source, "w", encoding="utf-8") as handle:
            handle.write(text)
        out = os.path.join(self._tmp.name, name + ".wasm")
        done = subprocess.run([self._clang, "--target=wasm32", "-nostdlib", "-O2", "-mexec-model=reactor",
                               "-Wl,--no-entry", *flags, "-o", out, source], capture_output=True, timeout=120)
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace"))
        return out

    def agree(self, scenario: str, module: str) -> None:
        assert self._exe
        for level in ("-O0", "-O1"):
            image = module + level + ".exe"
            done = subprocess.run([self._exe, "ابني", module, "--مكتبة", LIBRARY, "--هدف", NATIVE, *LEVEL[level],
                                   "--ناتج", image], capture_output=True, timeout=BUILD_TIMEOUT)
            self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace"))
            got = subprocess.run(["node", "--no-warnings", CHECK, scenario, module, image], capture_output=True,
                                 timeout=RUN_TIMEOUT)
            self.assertEqual(got.returncode, 0, "%s %s:\n%s%s" % (scenario, level, got.stdout.decode("utf-8", "replace"),
                                                                 got.stderr.decode("utf-8", "replace")[-2000:]))

    def test_exports_imports_and_memory_agree_with_node(self) -> None:
        self.agree("calls", self.clang("نداءات", HOST_CALLS_C, "-Wl,--export-table"))

    def test_externref_agrees_with_node(self) -> None:
        self.agree("externref", self.clang("مراجع", HOST_EXTERNREF_C, "-mreference-types"))

    def test_tables_globals_and_elements_agree_with_node(self) -> None:
        assert self._tmp
        module = os.path.join(self._tmp.name, "جداول.wasm")
        with open(module, "wb") as handle:
            handle.write(tables_module())
        self.agree("tables", module)

    def test_every_simd_instruction_agrees_with_node(self) -> None:
        assert self._exe and self._tmp
        module = os.path.join(self._tmp.name, "سمد.wasm")
        done = subprocess.run(["node", "--no-warnings", SIMD_CHECK, "gen", module], capture_output=True, timeout=RUN_TIMEOUT)
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace"))
        for level in ("-O0", "-O1"):
            image = module + level + ".exe"
            done = subprocess.run([self._exe, "ابني", module, "--مكتبة", LIBRARY, "--هدف", NATIVE, *LEVEL[level],
                                   "--ناتج", image], capture_output=True, timeout=BUILD_TIMEOUT)
            self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace"))
            got = subprocess.run(["node", "--no-warnings", SIMD_CHECK, "check", module, image, "30"], capture_output=True,
                                 timeout=RUN_TIMEOUT)
            self.assertEqual(got.returncode, 0, "%s:\n%s" % (level, got.stdout.decode("utf-8", "replace")[-3000:]))

    def test_every_atomic_instruction_agrees_with_node(self) -> None:
        assert self._exe and self._tmp
        module = os.path.join(self._tmp.name, "ذرّي.wasm")
        done = subprocess.run(["node", "--no-warnings", ATOMIC_CHECK, "gen", module], capture_output=True, timeout=RUN_TIMEOUT)
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace"))
        for level in ("-O0", "-O1"):
            image = module + level + ".exe"
            done = subprocess.run([self._exe, "ابني", module, "--مكتبة", LIBRARY, "--هدف", NATIVE, *LEVEL[level],
                                   "--ناتج", image], capture_output=True, timeout=BUILD_TIMEOUT)
            self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace"))
            got = subprocess.run(["node", "--no-warnings", ATOMIC_CHECK, "check", module, image, "30"], capture_output=True,
                                 timeout=RUN_TIMEOUT)
            self.assertEqual(got.returncode, 0, "%s:\n%s" % (level, got.stdout.decode("utf-8", "replace")[-3000:]))

    def test_exceptions_agree_with_node(self) -> None:
        assert self._tmp
        module = os.path.join(self._tmp.name, "استثناءات.wasm")
        with open(module, "wb") as handle:
            handle.write(eh_module())
        self.agree("exceptions", module)
        legacy = os.path.join(self._tmp.name, "استثناءات_قديمة.wasm")
        with open(legacy, "wb") as handle:
            handle.write(eh_module(legacy=True))
        self.agree("exceptions_legacy", legacy)

    def test_exceptions_in_a_wasi_program(self) -> None:
        # ‏`_start` بيرمي ويمسك ويطلع بالحمولة، والتانية بترمي من غير ما تمسك: فخ ١٣٤ زي node.
        assert self._exe and self._tmp
        def program(start: bytes) -> bytes:
            body = b"\x00" + start + b"\x0B"
            return (b"\0asm\1\0\0\0" + _sec(1, _vec([_ft([], []), _ft([W_I32], [])]))
                    + _sec(2, _vec([_name("wasi_snapshot_preview1") + _name("proc_exit") + b"\x00" + _u(1)]))
                    + _sec(3, _vec([_u(0)])) + _sec(13, _vec([b"\x00" + _u(1)]))
                    + _sec(7, _vec([_name("_start") + b"\x00" + _u(1)])) + _sec(10, _vec([_u(len(body)) + body])))
        caught = b"\x02\x7F\x1F\x40\x01\x00\x00\x00\x41\x2A\x08\x00\x0B\x00\x0B\x10\x00"
        for name, start, code in (("ممسوك", caught, 42), ("فالت", b"\x41\x01\x08\x00", 134)):
            module = os.path.join(self._tmp.name, name + ".wasm")
            with open(module, "wb") as handle:
                handle.write(program(start))
            ref = subprocess.run(["node", "--no-warnings", HOST, module], capture_output=True, timeout=RUN_TIMEOUT)
            self.assertEqual(ref.returncode, code, ref.stderr.decode("utf-8", "replace"))
            image = module + ".exe"
            done = subprocess.run([self._exe, "ابني", module, "--مكتبة", LIBRARY, "--هدف", NATIVE, "--ناتج", image],
                                  capture_output=True, timeout=BUILD_TIMEOUT)
            self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace"))
            got = subprocess.run([image], capture_output=True, timeout=RUN_TIMEOUT)
            self.assertEqual(got.returncode, code, got.stderr.decode("utf-8", "replace"))

    def test_a_library_without_a_host_says_so(self) -> None:
        assert self._exe and self._tmp
        module = os.path.join(self._tmp.name, "وحيدة.wasm")
        with open(module, "wb") as handle:
            handle.write(tables_module())
        image = module + ".exe"
        done = subprocess.run([self._exe, "ابني", module, "--مكتبة", LIBRARY, "--هدف", NATIVE, "--ناتج", image],
                              capture_output=True, timeout=BUILD_TIMEOUT)
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace"))
        env = {k: v for k, v in os.environ.items() if not k.startswith("AIN_WASM_")}
        env["AIN_WASM_IN"] = os.path.join(self._tmp.name, "مش_موجود")
        got = subprocess.run([image], capture_output=True, timeout=RUN_TIMEOUT, env=env)
        self.assertEqual(got.returncode, 125)
        self.assertIn("مكتبة بيشغّلها مضيف", got.stderr.decode("utf-8", "replace"))


if __name__ == "__main__":
    unittest.main()
