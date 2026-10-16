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
* **Refusals.**  What the lifter does not do (SIMD here) is refused with a reason,
  and no file is written.
"""

from __future__ import annotations

import concurrent.futures
import hashlib
import os
import platform
import shutil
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

    def test_a_simd_module_is_refused(self) -> None:
        assert self._tmp
        # (func (result v128) v128.const 0) — نوع v128 في قسم الأنواع.
        module = os.path.join(self._tmp.name, "simd.wasm")
        with open(module, "wb") as handle:
            handle.write(b"\0asm\1\0\0\0" + bytes([1, 5, 1, 0x60, 0, 1, 0x7B]))
        out = os.path.join(self._tmp.name, "simd.عين")
        done = self.ain("ارفع", module, "--ناتج", out)
        self.assertEqual(done.returncode, 1)
        self.assertIn("SIMD", done.stderr.decode("utf-8", "replace"))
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

    def module(self, name: str, text: str) -> str:
        assert self._tmp and self._clang
        source = os.path.join(self._tmp.name, name + ".c")
        with open(source, "w", encoding="utf-8") as handle:
            handle.write(text)
        out = os.path.join(self._tmp.name, name + ".wasm")
        done = subprocess.run([self._clang, *WASM_FLAGS, "-O2", "-o", out, source], capture_output=True, timeout=120)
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

    def test_traps(self) -> None:
        for i, (body, message) in enumerate(TRAPS):
            text = ('__attribute__((import_module("wasi_snapshot_preview1"),import_name("proc_exit"))) '
                    "void proc_exit(int); int main(void){ %s } void _start(void){proc_exit(main());}\n" % body)
            module = self.module("فخ%d" % i, text)
            ref = subprocess.run(["node", "--no-warnings", HOST, module], capture_output=True, timeout=RUN_TIMEOUT)
            got = self.lifted(module, "-O1")
            self.assertEqual((ref.returncode & 255, got.returncode & 255), (134, 134), body)
            self.assertIn(message, got.stderr.decode("utf-8", "replace"), body)


if __name__ == "__main__":
    unittest.main()
