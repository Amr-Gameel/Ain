"""البوابة كلها في أمر واحد — اللي لازم يعدّي قبل أي كوميت في المترجم أو المكتبة (O-2).

الطريقة:

    py -3.14 bootstrap/tests/gate/بوابة.py --بذرة مسار/مترجم.exe [--تقرير تقرير.md] [--سريع]

* **البذرة** مترجم شغّال (أي نسخة قديمة). البوابة بتبني بيه المصدر الحالي بـ‎-O0 (`مترجم/عين.عين` بمكتبة
  `bootstrap/مكتبة٠`) وبتجمّد الناتج في مجلد الشغل — **كل** اللي بعد كده بيتقاس على النسخة المتجمّدة دي،
  مش على البذرة (درس ١٧-ز: بوابة اتقاست على مترجم أقدم من التغيير ما شافتش الغلطة). ومن غير `--بذرة` المرحلة
  صفر (بايثون) هي اللي بتبني.
* **المراحل** بالترتيب، وكل واحدة بتكتب سطر في التقرير:
  1. البناء الذاتي: المتجمّد بيبني `s1` بـ‎-O1 و`s0` بـ‎-O0، و`s1` بيبني نفس المصدر تاني — `s0 == t0` و`s1 == t1`.
  2. المدوّنة بـ‎-O0 مقابل ‎-O1 على arm64 وx64 (ويندوز).
  3. صفوف ٣٢ بت الأصلية بـ‎-O1 تحت QEMU مقابل arm64 (`ريسك٣٢` و`أرم٣٢` و`أرم٣٢-م٠`).
  4. لينكس x64 على صندوق بـSSH (`AIN_LINUX_HOST`، والافتراضي `ainbox`) — بتتخطّى لو الصندوق مش بيرد.
  5. الحزم: `test_target` و`test_stage1_freestanding` و`test_kernel_qemu` و`test_board_qemu` و`test_book`
     و`test_spec_samples` والحزم الذهبية للمرحلة ١ (`GOLDEN_SUITES`) و`test_c_corpus` والمشوّش، و`test_native32`
     (بتتخطّى مع `--سريع`، ~١٢ دقيقة).
* **الخروج** صفر لو كله عدّى، وواحد لو أي مرحلة وقعت. والتقرير Markdown للمرحلة وحكمها وآخر سطور خرجها.

* **على ماك** (خطة-ماك.md، م-٥) نفس المراحل بالمترجم الأصلي: البذرة لازمة (`--بذرة` أو `AIN`، المرحلة صفر
  بتطلّع PE بس)، والبناء الذاتي بـ`--تراكب bootstrap/تراكب_ماك --هدف ماك-arm64`، والحزم كلها من `بمترجم_جاهز.py`،
  ومعاها `test_mac_selfhost`. مدوّنة x64 ما لهاش مكان تشتغل فيه فبتتخطّى بالاسم، وQEMU من الـPATH.

قاعدة: ما تعدّلش `مترجم/` ولا `مكتبة/` والبوابة شغّالة — البناء الذاتي والحزم بيقروا المصدر الحي.
"""

from __future__ import annotations

import argparse
import collections
import concurrent.futures
import datetime
import filecmp
import hashlib
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
TESTS = os.path.dirname(HERE)
BOOTSTRAP = os.path.dirname(TESTS)
PROJECT = os.path.dirname(BOOTSTRAP)
for _p in (BOOTSTRAP, TESTS):
    if _p not in sys.path:
        sys.path.insert(0, _p)

ENTRY = os.path.join(PROJECT, "مترجم", "عين.عين")
LIB0 = os.path.join(BOOTSTRAP, "مكتبة٠")
LIB = os.path.join(PROJECT, "مكتبة")
QEMU_DIR = os.environ.get("AIN_QEMU_DIR", r"C:\Program Files\qemu")
#: ماك مضيف كامل: المترجم أصلي، والمكتبة٠ بتاعة ويندوز بيبدّلها التراكب زي في الإقلاع.
MAC = sys.platform == "darwin"
HOST = ["--تراكب", os.path.join(BOOTSTRAP, "تراكب_ماك"), "--هدف", "ماك-arm64"] if MAC else []
EXE = "" if MAC else ".exe"
LINUX_HOST = os.environ.get("AIN_LINUX_HOST", "ainbox")

ENV = dict(os.environ, PYTHONIOENCODING="utf-8")


class Report:
    def __init__(self) -> None:
        self.rows: list[tuple[str, bool | None, str]] = []

    def add(self, stage: str, ok: bool | None, detail: str) -> None:
        mark = {True: "تمام", False: "وقع", None: "اتخطّى"}[ok]
        print(f"## {stage}: {mark}", flush=True)
        if detail:
            print(detail.rstrip(), flush=True)
        self.rows.append((stage, ok, detail))

    @property
    def ok(self) -> bool:
        return all(r[1] is not False for r in self.rows)

    def markdown(self, compiler: str, took: float) -> str:
        out = [f"# البوابة — {datetime.datetime.now():%Y-%m-%d %H:%M}", "",
               f"المترجم المتجمّد: `{compiler}`، والمدة {took / 60:.1f} دقيقة. "
               f"**{'كله عدّى' if self.ok else 'فيه حاجة وقعت'}.**", "",
               "| المرحلة | الحكم |", "|---|---|"]
        for stage, ok, _ in self.rows:
            out.append(f"| {stage} | {'✅' if ok else ('⏭' if ok is None else '❌')} |")
        for stage, ok, detail in self.rows:
            if detail.strip():
                out += ["", f"## {stage}", "", "```", detail.strip()[-4000:], "```"]
        return "\n".join(out) + "\n"


def run(argv: list[str], timeout: float, cwd: str = PROJECT) -> subprocess.CompletedProcess:
    return subprocess.run(argv, capture_output=True, timeout=timeout, cwd=cwd, env=ENV)


def build(compiler: str, entry: str, out: str, lib: str, *flags: str, timeout: float = 900) -> tuple[bool, str]:
    if os.path.exists(out):
        os.remove(out)
    d = run([compiler, "ابني", entry, "--مكتبة", lib, *flags, "--ناتج", out], timeout)
    return d.returncode == 0 and os.path.isfile(out), d.stderr.decode("utf-8", "replace")


# ───────────────────────── ١. البناء والبناء الذاتي ─────────────────────────

def freeze(seed: str | None, work: str, report: Report) -> str | None:
    frozen = os.path.join(work, "متجمّد" + EXE)
    seed = seed or (os.environ.get("AIN") if MAC else None)
    if seed:
        ok, err = build(os.path.abspath(seed), ENTRY, frozen, LIB0, *HOST)
    elif MAC:
        ok, err = False, "على ماك البوابة محتاجة بذرة أصلية: «--بذرة» أو «AIN» (المرحلة صفر بتطلّع PE بس)"
    else:
        from test_spec_samples import stage0_build  # noqa: E402
        ok, err = stage0_build(ENTRY, frozen)
    report.add("بناء المصدر الحالي", ok, "" if ok else err[-3000:])
    return frozen if ok else None


def selfhost(frozen: str, work: str, report: Report) -> None:
    # على ماك كل صورة في مجلد لوحدها باسم واحد: التوقيع شايل الاسم، فالبايتات تتقارن كلها.
    p = (lambda n: os.path.join(work, n, "عين")) if MAC else (lambda n: os.path.join(work, n + ".exe"))  # noqa: E731
    for n in ("s0", "s1", "t0", "t1"):
        os.makedirs(os.path.dirname(p(n)), exist_ok=True)
    lines = []
    ok_s1, e1 = build(frozen, ENTRY, p("s1"), LIB0, *HOST, "--اطبع_التحسين")
    ok_s0, e0 = build(frozen, ENTRY, p("s0"), LIB0, *HOST)
    if not (ok_s1 and ok_s0):
        report.add("البناء الذاتي", False, (e1 + e0)[-3000:])
        return
    ok_t0, _ = build(p("s1"), ENTRY, p("t0"), LIB0, *HOST, timeout=600)
    ok_t1, _ = build(p("s1"), ENTRY, p("t1"), LIB0, *HOST, "--اطبع_التحسين", timeout=600)
    same0 = ok_t0 and filecmp.cmp(p("s0"), p("t0"), shallow=False)
    same1 = ok_t1 and filecmp.cmp(p("s1"), p("t1"), shallow=False)
    lines.append("O0: " + ("نفس البايتات" if same0 else "اختلفوا"))
    lines.append("O1: " + ("نقطة ثابتة" if same1 else "اختلفوا"))
    report.add("البناء الذاتي", same0 and same1, "\n".join(lines))


# ───────────────────────── ٢. المدوّنة ‎-O0 مقابل ‎-O1 ─────────────────────────

def corpus_items() -> list[tuple[str, str]]:
    from test_c_corpus import golden, suite_programs  # noqa: E402
    return list(golden()) + list(suite_programs())


def run_exe(exe: str, timeout: float = 60):
    try:
        r = subprocess.run([exe], capture_output=True, timeout=timeout, stdin=subprocess.DEVNULL)
        n = lambda b: b.replace(b"\r\n", b"\n")  # noqa: E731
        return r.returncode & 0xFFFFFFFF, n(r.stdout), n(r.stderr)
    except subprocess.TimeoutExpired:
        return "timeout", b"", b""


def o1_corpus(frozen: str, work: str, target: str | None, report: Report) -> None:
    if MAC and target == "x64":
        report.add("المدوّنة ‎-O1 على x64", None, "صور ويندوز x64 ما لهاش مكان تشتغل فيه على ماك")
        return
    out = os.path.join(work, "corpus_" + (target or "arm64"))
    os.makedirs(out, exist_ok=True)
    extra = ["--هدف", target] if target else []

    def one(item):
        name, entry = item
        base = os.path.join(out, "p" + hashlib.sha1(name.encode()).hexdigest()[:10])
        ok0, _ = build(frozen, entry, base + ".o0" + EXE, LIB, *extra, timeout=600)
        if not ok0:
            return name, "skip", ""
        ok1, err = build(frozen, entry, base + ".o1" + EXE, LIB, *extra, "--اطبع_التحسين", timeout=600)
        if not ok1:
            return name, "differs", "‎-O1 ما اتبناش: " + err[-400:]
        a, b = run_exe(base + ".o0" + EXE), run_exe(base + ".o1" + EXE)
        return (name, "agrees", "") if a == b else (name, "differs", f"rc {a[0]!r}/{b[0]!r}")

    tally = collections.defaultdict(list)
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
        for name, kind, detail in pool.map(one, corpus_items()):
            tally[kind].append((name, detail))
    lines = [f"agrees {len(tally['agrees'])}, differs {len(tally['differs'])}, skip {len(tally['skip'])}"]
    lines += [f"DIFF {n}: {d}" for n, d in tally["differs"]]
    report.add("المدوّنة ‎-O1 على " + (target or "arm64"), not tally["differs"], "\n".join(lines))


# ───────────────────────── ٣. صفوف ٣٢ بت تحت QEMU ─────────────────────────

def rows32(frozen: str, work: str, row: str, report: Report) -> None:
    from test_c32_corpus import EXPECTED_32  # noqa: E402
    risc = row.startswith("ريسك٣٢")
    qemu = os.path.join(QEMU_DIR, "qemu-system-riscv32.exe" if risc else "qemu-system-arm.exe")
    if MAC:
        qemu = shutil.which("qemu-system-riscv32" if risc else "qemu-system-arm") or qemu
    if not os.path.isfile(qemu):
        report.add(f"صف {row}", None, "مفيش QEMU")
        return
    machine = (["-M", "virt", "-bios", "none"] + (["-cpu", "rv32e,sv32=off"] if row == "ريسك٣٢-إ" else [])) \
        if risc else ["-M", "mps2-an385"]
    slow = row in ("أرم٣٢-م٠", "ريسك٣٢-إ")
    # المهلة بتمسك التعليق، مش بتقيس السرعة. `كسور/فرق_الكسور` بياخد ٣١٠–٣٣٠ ثانية على أرم٣٢ تحت
    # QEMU (كسور برمجية على m3) — ونفس الصورة عدّت في بوابة ٣٧ تحت ٣٠٠، فالحد القديم كان بيحكم على
    # حِمل الجهاز. ٩٠٠ لسه بتمسك أي برنامج معلّق.
    # QEMU على ويندوز ما بيفتحش `-kernel` من مسار فيه عربي، فالمجلد اسمه لاتيني.
    out = os.path.join(work, "row%d" % ("ريسك٣٢", "ريسك٣٢-إ", "أرم٣٢", "أرم٣٢-م٠").index(row))
    os.makedirs(out, exist_ok=True)

    def one(item):
        name, entry = item
        base = os.path.join(out, "p" + hashlib.sha1(name.encode()).hexdigest()[:12])
        # المرجع بيشتغل على المضيف: على ماك الصف الأصلي بتاعه (صورة ويندوز هناك «Exec format error»).
        ok, _ = build(frozen, entry, base + ".exe", LIB, *([] if MAC else ["--هدف", "arm64"]), timeout=600)
        if not ok:
            return name, "skip", ""
        ok, err = build(frozen, entry, base + ".elf", LIB, "--هدف", row, "--اطبع_التحسين", timeout=600)
        if not ok:
            if re.search(r"خطأ: ((?:ريسك٣٢-إ|ريسك٣٢|أرم٣٢|أرم٣٢-م٠): |«[^»]+» مش متاحة على الهدف ده)", err):
                return name, "refuses", ""
            return name, "differs", "ما اتبناش: " + err[:300]
        ref = subprocess.run([base + ".exe"], capture_output=True, timeout=300)
        try:
            got = subprocess.run([qemu, *machine, "-kernel", base + ".elf", "-display", "none", "-serial", "null",
                                  "-monitor", "none", "-semihosting-config", "enable=on,target=native"],
                                 capture_output=True, timeout=1500 if slow else 900)
        except subprocess.TimeoutExpired:
            return name, "differs", "timeout"
        norm = lambda b: b.replace(b"\r\n", b"\n")  # noqa: E731
        want = EXPECTED_32[name][0] if name in EXPECTED_32 else norm(ref.stdout)
        if norm(got.stdout) == want and norm(got.stderr) == norm(ref.stderr) and \
                (got.returncode & 255) == (ref.returncode & 255):
            return name, "agrees", ""
        return name, "differs", f"rc {got.returncode}/{ref.returncode}"

    tally = collections.defaultdict(list)
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        for name, kind, detail in pool.map(one, corpus_items()):
            tally[kind].append((name, detail))
    lines = [f"agrees {len(tally['agrees'])} refuses {len(tally['refuses'])} differs {len(tally['differs'])} "
             f"skip {len(tally['skip'])}"]
    lines += [f"DIFF {n}: {d}" for n, d in tally["differs"]]
    report.add(f"صف {row} ‎-O1", not tally["differs"], "\n".join(lines))


# ───────────────────────── ٤. لينكس x64 على صندوق ─────────────────────────

def linux_x64(frozen: str, work: str, report: Report) -> None:
    probe = subprocess.run(["ssh", "-T", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8", LINUX_HOST, "true"],
                           capture_output=True, timeout=30)
    if probe.returncode != 0:
        report.add("لينكس x64", None, f"«{LINUX_HOST}» مش بيرد")
        return
    out = os.path.join(work, "linx")
    shutil.rmtree(out, ignore_errors=True)
    os.makedirs(out)
    names = {}

    def one(item):
        name, entry = item
        h = hashlib.sha1(name.encode()).hexdigest()[:10]
        oks = []
        for tag, flags in (("0", []), ("1", ["--اطبع_التحسين"])):
            ok, _ = build(frozen, entry, os.path.join(out, h + "_" + tag), LIB, "--هدف", "لينكس-x64", *flags,
                          timeout=600)
            oks.append(ok)
        return name, h, oks

    failed = []
    with concurrent.futures.ThreadPoolExecutor(8) as ex:
        for name, h, (ok0, ok1) in ex.map(one, corpus_items()):
            if ok0 and not ok1:
                failed.append(name)
            if ok0 and ok1:
                names[h] = name
            else:
                for t in ("0", "1"):
                    p = os.path.join(out, h + "_" + t)
                    if os.path.exists(p):
                        os.remove(p)
    tar = os.path.join(work, "linx.tar")
    with tarfile.open(tar, "w") as t:
        t.add(out, arcname="linx")
    subprocess.run(["scp", "-q", "-o", "BatchMode=yes", tar, LINUX_HOST + ":/tmp/ain_gate_linx.tar"], check=True)
    # من غير pty: الـpty بيقلب LF لـCRLF وكل سطر بيبان مختلف.
    # الصورتين اسمهم مختلف بالضرورة (`_0` و`_1`)، فأي برنامج بيطبع مساره — أو المحمّل بيطبعه عنه —
    # كان بيبان مختلف على طول. بنبدّل اسم كل صورة بـ`IMG` قبل المقارنة، فاللي بيتقارن هو السلوك.
    script = ("cd /tmp && rm -rf ain_gate && mkdir ain_gate && cd ain_gate && tar xf ../ain_gate_linx.tar && cd linx && "
              "for f in *_0; do b=${f%_0}; for t in 0 1; do chmod +x ${b}_$t; timeout 120 ./${b}_$t > $b.$t.out "
              "2> $b.$t.err < /dev/null; echo $? > $b.$t.rc; sed -i \"s|${b}_$t|IMG|g\" $b.$t.out $b.$t.err; done; "
              "if cmp -s $b.0.out $b.1.out && cmp -s $b.0.err "
              "$b.1.err && cmp -s $b.0.rc $b.1.rc; then echo SAME $b; else echo DIFF $b; fi; done")
    r = subprocess.run(["ssh", "-T", "-o", "BatchMode=yes", LINUX_HOST, script], capture_output=True, timeout=3600)
    same, diffs = 0, []
    for line in r.stdout.decode().splitlines():
        kind, h = line.split()
        if kind == "SAME":
            same += 1
        else:
            diffs.append(names.get(h, h))
    # مفيش استثناءات هنا. `31_ffi_writefile` كان مستثنى من بوابة ٢٩ لـ٣٧ بحجة إنه «بيترفض بشكلين
    # مختلفين»: هو بينده `kernel32` فالمحمّل بيرفضه على لينكس، والرسالة فيها **اسم الصورة** — واسم
    # الصورتين مختلف بالضرورة. يعني الاختلاف كان في الحَكَم مش في البرنامج، والاستثناء كان بيخفي أي
    # اختلاف حقيقي في البرنامج ده للأبد. تبديل الاسم بـ`IMG` فوق شال السبب، فالاستثناء اتشال.
    real = diffs
    lines = [f"same {same} diff {len(diffs)} (built {len(names)})"] + [f"DIFF {d}" for d in diffs] + \
        [f"O1 BUILD FAILED {n}" for n in failed]
    report.add("لينكس x64 ‎-O1", not real and not failed, "\n".join(lines))


# ───────────────────────── ٥. الحزم ─────────────────────────

def suite(name: str, argv: list[str], frozen: str, report: Report, timeout: float = 3600) -> None:
    env = dict(ENV, AIN=frozen)
    try:
        d = subprocess.run(argv, capture_output=True, timeout=timeout, cwd=BOOTSTRAP, env=env)
    except subprocess.TimeoutExpired:
        report.add(name, False, "timeout")
        return
    text = (d.stdout + d.stderr).decode("utf-8", "replace")
    tail = "\n".join(text.strip().splitlines()[-25:])
    report.add(name, d.returncode == 0, tail if d.returncode != 0 else "\n".join(text.strip().splitlines()[-3:]))


#: الحزم اللي بتبني مترجمها بـ`stage0_build` وبتشغّل برامج `مترجم/اختبارات/<مجلد>` الذهبية (والاختبارات اللي بتسأل
#: المرحلة صفر نفسها بتتشال في `بمترجم_جاهز.py`).
GOLDEN_SUITES = (
    "test_stage1_traits", "test_stage1_const_receiver", "test_stage1_contracts", "test_contract_prover",
    "test_stage1_closures", "test_stage1_derive",
    "test_stage1_inference", "test_stage1_objects_tuples", "test_stage1_m6", "test_stage1_markers",
    "test_stage1_asm", "test_stage1_barriers", "test_stage1_binding", "test_stage1_alloc_format",
    "test_stage1_iterators", "test_stage1_floats", "test_stage1_backtrace", "test_editor_query",
    "test_vectorize", "test_ranges", "test_stage1_sockets", "test_repo_formatted", "test_sysregs",
    "test_run_timeout", "test_stage1_gui", "test_string_diagnostics", "test_reference_address", "test_owais_format", "test_owais_target", "test_owais_selfhost", "test_uefi", "test_asm_x64_kernel", "test_owais_relocations", "test_vmx", "test_stage1_diagnostics",
    "test_stage1_disasm", "test_objdump_agreement", "test_packages", "test_x64_encoder", "test_x64_image",
    "test_x64_runtime", "test_wasi_selfhost", "test_linux_selfhost", "test_x64_selector", "test_host_threads",
    "test_dwarf_linux", "test_dwarf_windows", "test_dwarf_mac", "test_mac_entitlements", "test_asm_simd", "test_asm_crypto", "test_asm_simd_math", "test_bss", "test_freestanding_routines", "test_lexer_freestanding", "test_reproducible_paths", "test_c_selfhost", "test_elf32_object", "test_c32_corpus", "test_board_rv64",
    "test_dwarf_types",
    "test_dwarf32",
    "test_dwarf_owais_rows",
    "test_dwarf_globals",
    "test_dwarf_o1",
    "test_stage1_runtime", "test_stage1_ir_corpus",
    "test_slice_equality",
    "test_atomic_ordering_twins",
    "test_native_rv64",
    "test_halt_hook",
    "test_atomics_irq",
    "test_literal_inventory",
    "test_tls_rv32",
    "test_wasm64",
    "test_stage1_library",
    "test_operator_traits",
    "test_wasm_lift",
    "test_const_division",
)


def main() -> int:
    ap = argparse.ArgumentParser(description="بوابة عين")
    ap.add_argument("--بذرة", dest="seed")
    ap.add_argument("--تقرير", dest="report")
    ap.add_argument("--شغل", dest="work")
    ap.add_argument("--سريع", dest="fast", action="store_true")
    args = ap.parse_args()

    started = time.time()
    work = os.path.abspath(args.work or tempfile.mkdtemp(prefix="ain-gate-"))
    os.makedirs(work, exist_ok=True)
    report = Report()
    frozen = freeze(args.seed, work, report)
    if frozen:
        selfhost(frozen, work, report)
        py = sys.executable
        # على ماك صورة المرحلة صفر ما بتشتغلش، فالحزمة بتاخد المترجم المتجمّد نفسه.
        target = [py, os.path.join(HERE, "بمترجم_جاهز.py"), "test_target"] if MAC else \
            [py, "-m", "unittest", "tests.test_target"]
        suite("test_target", target, frozen, report)
        o1_corpus(frozen, work, None, report)
        o1_corpus(frozen, work, "x64", report)
        for row in ("ريسك٣٢", "أرم٣٢", "أرم٣٢-م٠"):
            rows32(frozen, work, row, report)
        suite("test_stage1_freestanding", [py, "-m", "unittest", "tests.test_stage1_freestanding"], frozen, report)
        # الحزمتين دول بيبنوا مترجمهم بالمرحلة صفر (صورة PE) — على ماك بياخدوا المتجمّد زي باقي الحزم.
        ready = [py, os.path.join(HERE, "بمترجم_جاهز.py")]
        suite("test_kernel_qemu", ready + ["test_kernel_qemu"] if MAC else [py, "tests/test_kernel_qemu.py"],
              frozen, report)
        suite("test_board_qemu", ready + ["test_board_qemu"] if MAC else [py, "-m", "unittest", "tests.test_board_qemu"],
              frozen, report)
        suite("test_book", [py, "-m", "unittest", "tests.test_book"], frozen, report)
        suite("test_spec_samples", [py, os.path.join(HERE, "بمترجم_جاهز.py"), "test_spec_samples"], frozen, report)
        # الحزم الذهبية للمرحلة ١ (مترجم/اختبارات/…) واستعلام المحرر، بنفس المترجم المتجمّد.
        for golden in GOLDEN_SUITES:
            suite(golden, [py, os.path.join(HERE, "بمترجم_جاهز.py"), golden], frozen, report)
        if MAC:
            # المرحلة صفر هنا بتطلّع PE ما بيشتغلش، فالحَكَم ده بالمترجم الجاهز. والإقلاع من الصفر بيشغّل المرحلة صفر
            # الحقيقية تحت محمّل PE (وجزء التراكب بياخد `AIN`)، فبيشتغل مباشرة.
            suite("test_c_corpus", [py, os.path.join(HERE, "بمترجم_جاهز.py"), "test_c_corpus"], frozen, report)
            suite("test_mac_selfhost", [py, "-m", "unittest", "tests.test_mac_selfhost"], frozen, report)
        else:
            suite("test_c_corpus", [py, "tests/test_c_corpus.py"], frozen, report)
        suite("المشوّش", [py, "tests/fuzz_opt.py", frozen, "--seeds", "9000:9250"], frozen, report)
        linux_x64(frozen, work, report)
        if not args.fast:
            suite("test_native32", [py, "-m", "unittest", "tests.test_native32"], frozen, report, timeout=7200)
    text = report.markdown(frozen or "-", time.time() - started)
    if args.report:
        with open(args.report, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
    print("\n" + ("كله عدّى" if report.ok else "فيه حاجة وقعت"), flush=True)
    return 0 if report.ok else 1


if __name__ == "__main__":
    sys.exit(main())
