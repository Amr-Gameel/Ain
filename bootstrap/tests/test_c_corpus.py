"""The C backend against the golden program corpus (M8, the third judge).

``test_x64_corpus`` compares arm64 against x64 -- two backends that *share*
the selector, the frame layout and the calling-convention rules.  This file
compares arm64 against **C**, and that comparison is worth more per program,
because the C backend shares almost nothing with the native path: no encoder,
no register allocation, no frame layout, no ABI of ours.  ``zig cc`` supplies
all of it.  D-16 is explicit that this is the point -- the C backend earns its
place as an *oracle*, not as a portability story:

    خلفية `C` بتدّي مولّد كود تاني مستقل تماماً

Same three outcomes as its siblings, and the same one that matters:

* **agrees** -- same stdout, **same stderr**, same exit code.  Counted.
* **refuses** -- the C backend said "not supported" and emitted no file.  A
  known gap, not a bug; the refusals are loud by construction.
* **differs** -- it emitted C, the C compiled, it ran, and it behaved
  differently from the arm64 build.  **Only this is a defect.**

``AGREED_AT_LEAST`` is a ratchet, not a target.  Raise it as slices land;
never lower it without a reason written down.

stderr is part of the comparison
--------------------------------
It was not, for a while, and that left a whole class of observable
behaviour outside the oracle.  عين writes its trap diagnostic
(``<path>:<line>:<col>: <reason>``) to stderr and nothing else, so a
backend could drop the message entirely and still score as agreeing: the
exit code is 3 either way and stdout is untouched.  That is exactly what
the C backend did -- ``ain_trap()`` was a bare ``ExitProcess(3)``, and
``38_trap_add``/``38_trap_div``/``38_trap_index`` all "agreed" while
writing 0 bytes where arm64 wrote 109.

The lesson generalises past this one bug: a differential oracle only sees
the channels it reads.  Both builds are given the same entry path, so the
path in the diagnostic is the same on both sides and the comparison is
byte-for-byte.

clang, not zig, and why that changed
-----------------------------------
This suite used ``zig cc`` for a long time, for one reason: the laptop was
believed to have no C compiler.  That premise was simply false -- there is a
full LLVM (clang + lld-link) in the Swift toolchain, plus Visual Studio 2022
and two Windows SDKs, so ``kernel32.lib`` and a linker were there all along.

zig 0.16.0 on aarch64-windows segfaults constantly, *often after having
already written a valid artifact*, which forced an elaborate protocol: a
private cache, "treat the artifact as the signal rather than the exit code",
and a retry loop.  Measured head to head on the same emitted file, same flags:
**clang 12/12 artifacts with no crashes; zig 10/12 with six segfaults.**  On a
bad day zig failed the whole corpus 3 runs out of 3 while an unmodified tree
passed nothing -- an oracle that unreliable teaches you to ignore it, which is
worse than not having one.

The crashes were in *zig's own driver*, not in clang: same compiler underneath,
one fewer flaky wrapper.  ``zig cc`` stays as a fallback for a host where clang
is absent, and the retry loop stays for its sake -- with clang it simply never
fires.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
BOOTSTRAP = os.path.dirname(HERE)
PROJECT = os.path.dirname(BOOTSTRAP)
for path in (BOOTSTRAP, HERE):
    if path not in sys.path:
        sys.path.insert(0, path)

from test_spec_samples import stage0_build  # noqa: E402
from target_refusal import refusal_reasons  # noqa: E402

ENTRY = os.path.join(PROJECT, "مترجم", "عين.عين")
PROGRAMS = os.path.join(PROJECT, "bootstrap", "tests", "programs")
#: الحَكَم على المضيف ده (خطة-ماك.md، م-٥): على ماك الأصلي `ماك-arm64` مقابل `سي-ماك-arm64` بـclang الجهاز،
#: وعلى ويندوز `arm64` مقابل `سي` زي الأول. نفس الأسئلة ونفس الحد.
ON_MAC = sys.platform == "darwin"
NATIVE_ROW = "ماك-arm64" if ON_MAC else "arm64"
C_ROW = "سي-ماك-arm64" if ON_MAC else "سي"
MAC_OVERLAY = os.path.join(PROJECT, "bootstrap", "تراكب_ماك")
LIBRARY = os.path.join(PROJECT, "bootstrap", "مكتبة٠")
BUILD_TIMEOUT = 600.0
ZIG_TIMEOUT = 180.0
#: Catches a hang, does not measure speed.  ``كسور/فرق_الكسور`` runs 17-19 s natively at -O0 and went
#: past 60 s through the C route on a loaded machine (gate 39) -- the old bound judged the load.
RUN_TIMEOUT = 180.0

#: A floor, not a target.  The C backend currently reaches control flow,
#: constants, virtual registers, scalar locals, loads/stores of whole scalar
#: slots, and comparisons.  Arithmetic is deliberately absent until it carries
#: its overflow checks (signed overflow is undefined in C and عين traps on it).
#:
#: Printing has landed (``اطبع`` with literal chunks), which is what unblocked
#: the corpus at all: 56 of the 57 top-level golden programs call ``اطبع``, so
#: before it *nothing* could agree and this floor was 0.  ``01_hello`` now
#: agrees -- same bytes on stdout, same exit code as the arm64 build.
#:
#: `؟` (error propagation) has landed, taking this to 31.  It was cheap for
#: a structural reason: `ابن_تمرير` already builds the test/branch/return and
#: the defer path in the IR, so `ع_ارفع_غلط` is a *value* node -- emitting any
#: control flow there would have duplicated what the IR already has.  Error
#: widening (`جاي_من`) refuses by name at zero cost: nothing in the corpus or
#: the library defines such a conversion.
#:
#: `تمام`/`مشكلة` (result construction) landed before it, taking this to 30.
#: With them came a guard the store path's own comment already described but
#: did not implement: `ع_خزّن`/`ع_حمّل` checked `ت_مفيش` ("no type") but not
#: `مفيش_قيمة` ("a type carrying no value"), so a `فاضي` payload emitted
#: `v2 = (void)(...)` against a local the declaration pass correctly skips.
#: Measured rather than assumed: that path was unreachable until this slice.
#:
#: Niche optionals landed before it, taking this to 29 --
#: half the corpus.  That was 633 of 701 "unmapped type" refusals, and it was
#: not a missing feature: `في_رجيستر_` recurses *through* a niche optional to
#: its payload, so `*ت؟` is register-shaped, `هو_تجميعة` is false for it, and
#: it reached `نوع_سي` which had no case for it.  Three lines.
#:
#: `أكيد` landed before it, taking this to 28 -- and with it a correction: the
#: whole `نداء مدمج` op was written off as unreachable on the strength of
#: one path (the message-carrying one).  Splitting that refusal per kind
#: showed five programs blocked on three different kinds, and an IR dump of
#: a lone `أكيد` call showed its operand sitting in `العيال` after all.
#:
#: Optionals landed before it -- presence, payload, and lifting into `ت؟`.  `ت؟` has two in-memory shapes and no corpus program
#: exercises both: pointer-shaped payloads are niche-encoded (the null
#: pointer *is* "مفيش"), everything else carries a tag byte.  The fixture
#: to_opt covers both deliberately; 33_sort_search alone used only the
#: tagged path.  Note tallies move both ways: function pointers *raised*
#: "نوع مش متغطّى" 480 -> 651 by letting the emitter walk further into
#: expressions it used to refuse early.  What still refuses: result
#: lifting, aggregate patterns, error propagation, intrinsics that take
#: operands, floats, and external calls.
#:
#: Note what did *not* turn out to be needed: composite constant blocks
#: (`ث_هيكل`/`ث_مصفوفة`/`ث_اتحاد`).  Default field values are assembled at
#: run time from scalar constants, so `قيمة_ثابتة` left the profile entirely
#: without that tier ever being written.
#:
#: A second lesson on picking slices, to sit beside the first: `نوع مش متغطّى`
#: fell 3770 -> 480 when pointers and references were mapped.  Raw frequency
#: had it at the top the whole time; per-program ranking pointed elsewhere
#: because pointers and aggregate returns *shared one refusal message*.  A
#: message covering several distinct causes defeats per-program ranking, so
#: keep refusal messages narrow enough to name one cause each.
#:
#: How that slice got picked is worth recording: ranking refusal reasons by
#: raw frequency put this one *14th*, yet it was the only thing standing
#: between `06_bitwise` and passing.  Counting occurrences answers "what is
#: most common"; it does not answer "what finishes a program".  Rank the
#: distinct blockers *per program* and work the short lists.
AGREED_AT_LEAST = 62

#: The compiler's own feature suites (``مترجم/اختبارات/<suite>/``), built against
#: the **stage-1** library.  The golden corpus above was written for عين-٠ and
#: never formats a float, pads a field, compares a derived ``ترتيب`` or calls
#: through a trait object; these do little else.  Every one of the C backend's
#: formatting routines, trait objects, trait comparisons and ``جاي_من`` widening
#: arrived with no golden program touching it -- this is what holds them.
STAGE1_LIBRARY = os.path.join(PROJECT, "مكتبة")
SUITES = os.path.join(PROJECT, "مترجم", "اختبارات")
#:
#: 76 -> 73 (M11 W-6): ``تصدير/01``, ``تصدير/02`` and ``بدون_نظام/15_قسم_بمؤشرات``
#: used to "agree" because the C backend dropped ``@تصدير`` and ``@قسم`` on the floor --
#: no export directory, no named section, and the exported name ``ain_add`` even
#: collided with the backend's own helper.  They now refuse by name at check time
#: (``not-on-target``); agreeing on stdout while silently losing the attribute was
#: never coverage.
SUITES_AGREED_AT_LEAST = 73


def suite_programs() -> "list[tuple[str, str]]":
    """``(suite/name, entry)`` for every file in every suite directory."""
    found = []
    if os.path.isdir(SUITES):
        for suite in sorted(os.listdir(SUITES)):
            root = os.path.join(SUITES, suite)
            if not os.path.isdir(root):
                continue
            # «هدف» برامجها بتطبع هدفها، فبتختلف بين الأهداف عن قصد؛
            # `test_target.py` بيحكم عليها بخرج لكل هدف.
            if suite == "هدف":
                continue
            for name in sorted(os.listdir(root)):
                if name.endswith(".عين"):
                    found.append((suite + "/" + name[: -len(".عين")], os.path.join(root, name)))
    return found

#: ``/stack:reserve,commit`` for a C build: the whole stack committed up front.
#:
#: A function with more than a page of locals makes clang emit a call to
#: ``__chkstk`` (the Windows stack probe), and under ``-nostdlib`` nothing
#: provides it -- ``41_file_io`` failed to link the moment it got past its other
#: refusals, and so did the compiler itself.  The native backends never call it:
#: ``مولّد`` walks the guard page with its own inline probe loop.  The C analogue
#: of "no CRT" is ``-mno-stack-arg-probe`` plus a stack committed up front, so
#: there is no guard page to skip over.  8 MiB matches the native reserve
#: (``حجز_المكدس_الافتراضي``).  ``-Xlinker`` and not ``-Wl,`` because ``-Wl``
#: splits on the comma.
STACK_COMMIT = "/stack:8388608,8388608"

#: Only the zig fallback needs this: it writes a good artifact and then
#: sometimes crashes on the way out, so retry while the artifact is missing.
#: clang has never needed a second attempt.
ZIG_ATTEMPTS = 8


def find_cc() -> "tuple[str, str] | None":
    """``(kind, path)`` for a usable C compiler -- clang preferred.

    ``kind`` is ``"clang"`` or ``"zig"``; the two need different flag spellings
    for the same freestanding contract, so the caller branches on it.
    """
    found = shutil.which("clang")
    if found:
        return ("clang", found)
    found = find_zig()
    return ("zig", found) if found else None


def find_zig() -> "str | None":
    """zig on PATH, else the winget package location.  Fallback only."""
    found = shutil.which("zig")
    if found:
        return found
    local = os.environ.get("LOCALAPPDATA", "")
    if not local:
        return None
    root = os.path.join(local, "Microsoft", "WinGet", "Packages")
    if not os.path.isdir(root):
        return None
    for dirpath, _dirnames, filenames in os.walk(root):
        if "zig.exe" in filenames and "zig.zig" in dirpath:
            return os.path.join(dirpath, "zig.exe")
    return None


def golden() -> "list[tuple[str, str]]":
    """``(name, entry)`` for every behavioural program under ``programs/``."""
    found = []
    if os.path.isdir(PROGRAMS):
        for name in sorted(os.listdir(PROGRAMS)):
            path = os.path.join(PROGRAMS, name)
            if os.path.isdir(path):
                main = os.path.join(path, "main.عين")
                if os.path.isfile(main):
                    found.append((name, main))
            elif name.endswith(".عين"):
                found.append((name[: -len(".عين")], path))
    return found


class CCorpus(unittest.TestCase):
    """arm64 vs C, program by program: agree, refuse loudly, or (never) differ."""

    maxDiff = None
    _tmp: "tempfile.TemporaryDirectory[str] | None" = None
    _exe: "str | None" = None
    _zig: "str | None" = None
    _cc_kind: str = "zig"

    @classmethod
    def setUpClass(cls) -> None:
        if not os.path.isfile(ENTRY):
            raise unittest.SkipTest("مفيش %s" % ENTRY)
        found = find_cc()
        if found is None:
            raise unittest.SkipTest(
                "مفيش مترجم C — خلفية سي محتاجة واحد عشان تتقاس")
        cls._cc_kind, cls._zig = found
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-c-corpus-",
                                               ignore_cleanup_errors=True)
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

    def _build(self, entry: str, target: str, name: str, suffix: str, library: str = LIBRARY):
        """Build ``entry`` for ``target``; returns (path or None, stderr)."""
        assert self._exe and self._tmp
        out = os.path.join(self._tmp.name, "%s.%s" % (name.replace("/", "__"), suffix))
        if os.path.exists(out):
            os.remove(out)
        # `مكتبة٠` نظامها ويندوز: على ماك التراكب بيبدّله (زي المترجم نفسه).
        host = ["--تراكب", MAC_OVERLAY] if ON_MAC and library == LIBRARY else []
        done = subprocess.run(
            [self._exe, "ابني", entry, "--مكتبة", library, *host, "--هدف", target,
             "--ناتج", out], capture_output=True, timeout=BUILD_TIMEOUT)
        return (out if os.path.exists(out) else None,
                done.stderr.decode("utf-8", "replace"))

    def _zig_cc(self, source: str, out: str) -> "str | None":
        """Compile generated C, freestanding, kernel32 only.

        The artifact is the signal, not the exit code -- see the module
        docstring.  A private cache keeps the flakiness down.

        ``-fno-sanitize=undefined`` is not optional.  ``zig cc`` turns UBSan on
        by default, which emits calls to ``__ubsan_handle_*``; under
        ``-nostdlib`` nothing provides those symbols and the *link* fails.  It
        stayed invisible until the runtime's write loop introduced the first
        pointer arithmetic and subtraction in generated code -- programs made
        only of constants and comparisons gave UBSan nothing to instrument.
        """
        assert self._zig and self._tmp
        env = dict(os.environ)
        # **الكاش مش جوه مجلد التشغيل المؤقت (ولا تحت %TEMP% خالص).**
        #
        # اتقاس: نفس السواق ونفس المصادر، الكاش في السكراتشباد بيقع
        # أحيانا و**إعادة المحاولة بترجّعه** (0xC0000409)؛ والكاش تحت
        # %TEMP% بيقع و**عمره ما بيرجع** — لا بإعادة محاولة ولا بمسح
        # الكاش (0xC0000005).  عشان كده المدوّنة كانت بتعدّي عشرين
        # برنامج وبعدين تموت، وكل تشغيلة عند برنامج مختلف، وبخمس
        # محاولات كلهم بسجل فاضي.  و`zigcc.sh` بكاش بره %TEMP% عدّى ٨٧
        # برنامج من غير ولا فشل.
        #
        # الحَكَم زي ما هو: لو الملف ما طلعش بعد كل المحاولات، فشل.
        cache = os.environ.get("AIN_ZIG_CACHE") or os.path.join(
            os.path.dirname(os.path.abspath(__file__)), ".zigcache")
        env["ZIG_GLOBAL_CACHE_DIR"] = os.path.join(cache, "zcache")
        env["ZIG_LOCAL_CACHE_DIR"] = os.path.join(cache, "zlocal")
        last = ""
        for _attempt in range(ZIG_ATTEMPTS):
            if os.path.exists(out):
                os.remove(out)
            if ON_MAC:
                from test_target import CLANG_MAC
                cmd = [self._zig, *CLANG_MAC, source, "-o", out]
            elif self._cc_kind == "clang":
                # نفس العقد بالظبط، بإملا `MSVC`: مفيش مكتبة قياسية،
                # ومدخل مخصوص، و`kernel32` بس. الـ`SDK` بيدّي المكتبة.
                cmd = [self._zig, "--target=aarch64-pc-windows-msvc",
                       "-nostdlib", "-fno-sanitize=undefined",
                       "-mno-stack-arg-probe", "-fuse-ld=lld",
                       "-Wl,/entry:ain_entry", "-Wl,/subsystem:console",
                       "-Xlinker", STACK_COMMIT,
                       source, "-lkernel32", "-o", out]
            else:
                cmd = [self._zig, "cc", "-target", "aarch64-windows",
                       "-nostdlib", "-fno-sanitize=undefined",
                       "-Wl,--entry=ain_entry", source, "-lkernel32",
                       "-o", out]
            done = subprocess.run(cmd, capture_output=True,
                                  timeout=ZIG_TIMEOUT, env=env)
            if os.path.exists(out):
                return out
            last = done.stderr.decode("utf-8", "replace")
            # A real diagnostic means retrying is pointless; only the crash is
            # worth another go.
            if last.strip() and "egmentation" not in last:
                return None
        self.fail("zig ما طلّعش ملف لـ%s بعد %d محاولات:\n%s" % (os.path.basename(out), ZIG_ATTEMPTS,
                   (last or done.stdout.decode("utf-8", "replace"))[:2000]))
        return None

    @staticmethod
    def _run(image: str):
        """``(exit code, stdout, stderr)`` -- all three are the comparison."""
        done = subprocess.run([image], capture_output=True, timeout=RUN_TIMEOUT)
        return done.returncode, done.stdout, done.stderr

    def test_the_feature_suites_never_differ(self) -> None:
        """Same three outcomes over ``مترجم/اختبارات``, against ``مكتبة``."""
        agreed, refused, differed = [], [], []
        reasons: "dict[str, int]" = {}
        for name, entry in suite_programs():
            arm_img, _ = self._build(entry, NATIVE_ROW, name, "arm64.exe", STAGE1_LIBRARY)
            if arm_img is None:
                continue  # fixture for a compile error, or no «ابدأ»
            c_src, c_err = self._build(entry, C_ROW, name, "c", STAGE1_LIBRARY)
            if c_src is None:
                # «سي: …» من الخلفية، أو «… (سي): …» من المدقق (M11 W-5).
                lines = refusal_reasons(c_err, "سي:", C_ROW)
                self.assertTrue(lines, "%s: خلفية سي فشلت من غير سطر رفض (كراش؟):\n%s"
                                % (name, c_err[:600]))
                why = lines[0]
                reasons[why] = reasons.get(why, 0) + 1
                refused.append(name)
                continue
            c_img = self._zig_cc(c_src, os.path.join(self._tmp.name, "%s.c.exe" % name.replace("/", "__")))
            if c_img is None:
                self.fail("%s: خلفية سي طلّعت C ما بيترجمش" % name)
            arm_out = self._run(arm_img)
            c_out = self._run(c_img)
            if c_out == arm_out:
                agreed.append(name)
            else:
                differed.append("%s (سي=%r arm64=%r)" % (name, c_out[:3], arm_out[:3]))
        print("\nسي على الحزم: اتفق %d، اترفض %d، اختلف %d" % (len(agreed), len(refused), len(differed)))
        for why, count in sorted(reasons.items(), key=lambda kv: -kv[1])[:15]:
            print("  %4d  %s" % (count, why))
        self.assertEqual(differed, [], "برامج بتتصرّف غلط من خلال سي:\n" + "\n".join(differed))
        self.assertGreaterEqual(len(agreed), SUITES_AGREED_AT_LEAST,
                                "التغطية نزلت: %d اتفقوا، والحد %d" % (len(agreed), SUITES_AGREED_AT_LEAST))

    def test_no_program_differs_and_the_ratchet_holds(self) -> None:
        programs = golden()
        self.assertGreater(len(programs), 20, "المدوّنة صغيرة على غير المتوقّع")

        agreed: "list[str]" = []
        refused: "list[str]" = []
        differed: "list[str]" = []
        # Why each program refused, tallied.  A bare count tells you coverage
        # moved; it does not tell you what to build next, and guessing that is
        # how a slice gets chosen for being interesting rather than for being
        # the thing 40 programs are waiting on.
        reasons: "dict[str, int]" = {}
        for name, entry in programs:
            arm_img, _ = self._build(entry, NATIVE_ROW, name, "arm64.exe")
            if arm_img is None:
                continue  # arm64 itself rejects it -- an error fixture, not ours
            c_src, c_err = self._build(entry, C_ROW, name, "c")
            if c_src is None:
                # A refusal is a line that *says* "سي: <cause>".  Checking for
                # the bare substring "سي" was not enough: when the emitter
                # itself traps, the diagnostic names the source file
                # ("سي.عين:736:26 ...") and so contained "سي" too.  Eleven
                # programs crashed the emitter for a whole slice and were
                # scored as refusals, because the assertion matched a
                # filename.  A crash is neither an agreement nor a refusal:
                # it is the one outcome this backend must never produce.
                refusal_lines = refusal_reasons(c_err, "سي:", C_ROW)
                self.assertTrue(
                    refusal_lines,
                    "%s: خلفية سي فشلت من غير أي سطر رفض «سي:» (كراش؟):\n%s"
                    % (name, c_err[:600]))
                for why in refusal_lines:
                    reasons[why] = reasons.get(why, 0) + 1
                refused.append(name)
                continue
            c_img = self._zig_cc(c_src, os.path.join(self._tmp.name,
                                                     "%s.c.exe" % name))
            if c_img is None:
                # The C backend emitted something a C compiler rejects.  That
                # is a defect in the emitter, not a gap -- refusals are loud
                # and never produce a file.
                self.fail("%s: خلفية سي طلّعت C ما بيترجمش" % name)
            try:
                arm_out = self._run(arm_img)
                c_out = self._run(c_img)
            except OSError:
                self.skipTest("الجهاز ده مش بيشغّل الصور")
            if c_out == arm_out:
                agreed.append(name)
            else:
                differed.append("%s (سي=%r arm64=%r)" % (name, c_out, arm_out))

        # Always report the tally.  A ratchet suite that passes silently tells
        # you nothing about where coverage actually is, so the number you would
        # raise the floor to is the number you have to guess.  Print it.
        print("\nسي: اتفق %d، اترفض %d، اختلف %d"
              % (len(agreed), len(refused), len(differed)))

        if reasons:
            print("أكتر أسباب الرفض:")
            for why, count in sorted(reasons.items(), key=lambda kv: -kv[1])[:15]:
                print("  %4d  %s" % (count, why))

        self.assertEqual(differed, [],
                         "برامج بتتصرّف غلط من خلال سي:\n" + "\n".join(differed))
        self.assertGreaterEqual(
            len(agreed), AGREED_AT_LEAST,
            "التغطية نزلت: %d اتفقوا، والحد الأدنى %d. لو ده مقصود، نزّل "
            "AGREED_AT_LEAST بسبب مكتوب. (اترفض %d)"
            % (len(agreed), AGREED_AT_LEAST, len(refused)))

    def test_sqrt_matches_fsqrt_bit_for_bit(self) -> None:
        """``رياضيات.جذر`` through C is software; on arm64 it is one ``fsqrt``.

        ``43_floats`` needs four digits of ``sqrt(2)``, and an approximate root
        would pass it and then differ in the last digit somewhere nobody looks.
        So the C root is judged against the instruction itself: three million bit
        patterns -- zeros, subnormals, normals near 1 and everywhere, infinities,
        quiet and signalling NaNs, negatives -- each root folded into a checksum,
        and the two checksums must match.  Mutation-checked when written: with
        rounding disabled the checksum changes.
        """
        assert self._tmp
        src = os.path.join(self._tmp.name, "جذر_كتير.عين")
        with open(src, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(SQRT_PROGRAM)
        arm_img, err = self._build(src, NATIVE_ROW, "sqrt", "arm64.exe")
        self.assertIsNotNone(arm_img, err[-2000:])
        c_src, err = self._build(src, C_ROW, "sqrt", "c")
        self.assertIsNotNone(c_src, err[-2000:])
        c_img = self._zig_cc(c_src, os.path.join(self._tmp.name, "sqrt.c.exe"))
        self.assertIsNotNone(c_img)
        arm_out = self._run(arm_img)
        self.assertEqual(arm_out[0], 0, arm_out)
        self.assertEqual(self._run(c_img), arm_out)


#: كل قيمة: ط٦٤ من مولّد خطّي، وبعدين قناع بيحطها في صنف (صفر وتحت-عادية،
#: لانهاية و«ليس برقم»، موجبة، قريبة من ١، …)، وجذرها بيتلف في المجموع.
SQRT_PROGRAM = """\
هات رياضيات

دالة ابدأ() {
    حط س: ط٦٤ = 0x9E37_79B9_7F4A_7C15
    حط مجموع: ط٦٤ = ٠
    حط ي: ط٦٤ = ٠
    طول ما ي < ٣٠٠٠٠٠٠ {
        س = س *% 0x5851_F42D_4C95_7F2D +% 0x1405_7B7E_F767_814F
        حط بتات = س
        خلي صنف = ي % ٨
        لو صنف == ٠ { بتات = بتات & 0x000F_FFFF_FFFF_FFFF }
        والا لو صنف == ١ { بتات = بتات | 0x7FF0_0000_0000_0000 }
        والا لو صنف == ٢ { بتات = بتات & 0x7FFF_FFFF_FFFF_FFFF }
        والا لو صنف == ٣ { بتات = (بتات & 0x000F_FFFF_FFFF_FFFF) | 0x3FF0_0000_0000_0000 }
        والا لو صنف == ٤ { بتات = بتات & 0x001F_FFFF_FFFF_FFFF }
        والا لو صنف == ٥ { بتات = بتات & 0x0000_0000_0000_FFFF }
        خلي ج = على مسؤوليتي { رياضيات.جذر(@فسّر(ع٦٤، بتات)) }
        خلي ن = على مسؤوليتي { @فسّر(ط٦٤، ج) }
        مجموع = @لف_شمال(مجموع، ٥) ^ ن
        ي += ١
    }
    اطبع("{مجموع:x}")
}
"""


if __name__ == "__main__":
    unittest.main(verbosity=2)
