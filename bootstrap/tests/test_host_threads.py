"""M12-ب W-5 — the host thread surface (``مترجم/خطة-الخيوط.md`` §5, S6).

The surface itself (``مضيف_اعمل_خيط`` and friends on Windows, Linux and the C
route) is judged by the golden ``اختبارات/هدف/30_خيوط_المضيف.عين``, which
``test_target.TargetGoldens`` runs on all seven rows.  This file holds what a
golden cannot say:

* :class:`TrapElection` -- two threads that trap at the same moment print
  exactly **one** whole line and exit with 3.  Both threads wait on a shared
  counter first, so they reach the trap together; one runs ``وقّف`` with a
  message and the other indexes out of range.  Without the election
  (``برنامج.فيه_خيوط`` forced false) the same program printed two lines or one
  interleaved line on five of the seven rows within 40 runs -- the oracle was
  checked before this test was trusted.
* :class:`KernelBaseImports` -- ``WaitOnAddress`` and its two wake calls come
  from ``KernelBase.dll`` and everything else the runtime and the library use
  from ``kernel32.dll``; a program that never makes a thread has no
  ``ain_elect`` (checked on the C output, where the name is visible).  Every
  program that links ``نظام.ويندوز`` imports the whole surface -- the checker's
  diagnostics pass marks the externs of dead library functions reached too --
  so the election cannot be gated on the import table.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
BOOTSTRAP = os.path.dirname(HERE)
PROJECT = os.path.dirname(BOOTSTRAP)
for path in (BOOTSTRAP, HERE):
    if path not in sys.path:
        sys.path.insert(0, path)

import pe_inspect  # noqa: E402
from test_programs import can_run_pe  # noqa: E402
import test_target  # noqa: E402
from test_target import LIBRARY, _Compiler  # noqa: E402

GOLDEN = os.path.join(PROJECT, "مترجم", "اختبارات", "هدف", "30_خيوط_المضيف.عين")
#: Runs per row. The unelected program fails well inside this on the rows that race.
RUNS = 25

#: صفوف مالهاش خيوط عند المضيف: البناء بيترفض بالاسم عند الخطّاف (W-2/R-1).
NO_HOST_THREADS = {"واسم٣٢": "«مضيف_اعمل_خيط» مش متاحة على الهدف ده (واسم٣٢)",
                   # ق-٢٨: خيوط عويس (نداءات «اعمل خيط» و«استنى عنوان») لسه ما اتوصلتش.
                   "عويس-arm64": "«مضيف_اعمل_خيط» مش متاحة على الهدف ده (عويس-arm64)",
                   "عويس-x64": "«مضيف_اعمل_خيط» مش متاحة على الهدف ده (عويس-x64)",
                   "واسم٦٤": "«مضيف_اعمل_خيط» مش متاحة على الهدف ده (واسم٦٤)"}

SOURCE = """هات من نظام.مضيف { مضيف_احجز_مكدس، مضيف_اعمل_خيط، مضيف_استنى_خيط }
هات ذرّيات

حط جاهز = ذرّيات.ذرّي[ص٦٤] { }

دالة استنى_التاني() {
    على مسؤوليتي { _ = جاهز.زوّد(١) }
    طول ما صح {
        حط ن: ص٦٤ = ٠
        على مسؤوليتي { ن = جاهز.اقرا() }
        لو ن ≥ ٢ { اخرج }
        ذرّيات.استنى_شوية()
    }
}

دالة أول(كتلة: *فاضي) {
    _ = كتلة
    استنى_التاني()
    خلي ر: ص٦٤ = ٧
    وقّف("الخيط الأول وقع ورقمه {ر} والرسالة دي طويلة شوية عشان التداخل يبان")
}

دالة تاني(كتلة: *فاضي) {
    _ = كتلة
    استنى_التاني()
    حط م: [٣]ص٦٤ = [١، ٢، ٣]
    حط ي: مقاس = ٣
    _ = م[ي]
}

دالة ابدأ() {
    حط كلمة١: ط٣٢ = ٠
    حط كلمة٢: ط٣٢ = ٠
    خلي حجم: مقاس = ١٠٤٨٥٧٦
    حط فاضي_: [١]بايت = [٠]
    خلي مكدس١ = مضيف_احجز_مكدس(حجم) والا فاضي_[..٠]
    خلي مكدس٢ = مضيف_احجز_مكدس(حجم) والا فاضي_[..٠]
    على مسؤوليتي {
        خلي كتلة = ٠ زي *فاضي
        خلي م١ = مضيف_اعمل_خيط(أول، كتلة، مكدس١، حجم، مفيش، &كلمة١) والا |غ| { اطبع("غلط {غ}") ؛ رجّع }
        خلي م٢ = مضيف_اعمل_خيط(تاني، كتلة، مكدس٢، حجم، مفيش، &كلمة٢) والا |غ| { اطبع("غلط {غ}") ؛ رجّع }
        مضيف_استنى_خيط(م١، &كلمة١)
        مضيف_استنى_خيط(م٢، &كلمة٢)
    }
    اطبع("مفروض ما نوصلش هنا")
}
"""

#: One run's report from a remote loop: exit code, then stderr, then a separator.
LOOP = 'for i in $(seq %d); do ./h 2>e >o; echo "@rc=$? out=$(wc -c <o)"; cat e; echo "@@"; done'


def split_runs(text: str) -> "list[tuple[str, str]]":
    """``[(status line, stderr)]`` from the output of :data:`LOOP`."""
    runs = []
    for chunk in text.split("@@\n"):
        if not chunk.strip():
            continue
        head, _, err = chunk.partition("\n")
        runs.append((head, err))
    return runs


class TrapElection(_Compiler):

    def _expected(self, entry: str) -> "set[str]":
        lines = SOURCE.splitlines()
        panic = next(i for i, ln in enumerate(lines) if "وقّف(" in ln) + 1
        index = next(i for i, ln in enumerate(lines) if "_ = م[ي]" in ln) + 1
        message = "الخيط الأول وقع ورقمه 7 والرسالة دي طويلة شوية عشان التداخل يبان"
        return {"%s:%d:5: %s\n" % (entry, panic, message), "%s:%d:9: فهرس بره المدى\n" % (entry, index)}

    def _judge(self, target: str, runs: "list[tuple[str, str]]", allowed: "set[str]") -> None:
        self.assertEqual(len(runs), RUNS, "%s: %r" % (target, runs[:3]))
        for head, err in runs:
            self.assertEqual(head, "@rc=3 out=0", "%s: %r" % (target, err))
            self.assertIn(err.replace("\r\n", "\n"), allowed, target)

    def _windows(self, image: str) -> "list[tuple[str, str]]":
        runs = []
        for _ in range(RUNS):
            done = subprocess.run([image], capture_output=True, timeout=60)
            runs.append(("@rc=%d out=%d" % (done.returncode, len(done.stdout)), done.stderr.decode("utf-8", "replace")))
        return runs

    def _linux(self, image: str, arm: bool) -> "list[tuple[str, str]] | None":
        from test_elf_smoke import wsl, wsl_available, wsl_path
        from test_linux_corpus import X64_HOST, ssh_available
        if arm:
            if not wsl_available():
                return None
            done = wsl("d=$(mktemp -d) && cp '%s' \"$d/h\" && chmod +x \"$d/h\" && cd \"$d\" && %s; cd / && rm -rf \"$d\""
                       % (wsl_path(image), LOOP % RUNS))
            return split_runs(done.stdout.decode("utf-8", "replace"))
        if not ssh_available(X64_HOST):
            return None
        with open(image, "rb") as handle:
            data = handle.read()
        # من غير pty أبداً: الـpty بيحوّل LF لـCRLF.
        done = subprocess.run(["ssh", "-T", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", X64_HOST,
                               'd=$(mktemp -d) && cat > "$d/h" && chmod +x "$d/h" && cd "$d" && %s; cd / && rm -rf "$d"'
                               % (LOOP % RUNS)], input=data, capture_output=True, timeout=300)
        return split_runs(done.stdout.decode("utf-8", "replace"))

    def test_two_threads_trapping_together_print_one_line(self) -> None:
        assert self._tmp
        entry = os.path.join(self._tmp.name, "انتخاب.عين")
        with open(entry, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(SOURCE)
        allowed = self._expected(os.path.basename(entry))   # ق-٣٢: الفخ بيقول الملف نسبي لجذر الحزمة
        from test_linux_selfhost import CLANG_LINUX
        from test_c_corpus import STACK_COMMIT
        clang = shutil.which("clang")
        for target in test_target.BUILT_IN:
            with self.subTest(target):
                out = os.path.join(self._tmp.name, "انتخاب_" + target)
                out += ".exe" if target in ("arm64", "x64") else ".c" if target.startswith("سي") else ""
                done = self.ain("ابني", entry, "--مكتبة", LIBRARY, "--هدف", target, "--ناتج", out)
                # WASI preview 1 مفيهوش خيوط: الرفض بالاسم عند الخطّاف، مش صورة بتعلّق وقت التشغيل.
                if target in NO_HOST_THREADS:
                    err = done.stderr.decode("utf-8", "replace")
                    self.assertNotEqual(done.returncode, 0, "الصف ده مالوش خيوط والبناء نجح")
                    self.assertIn(NO_HOST_THREADS[target], err)
                    continue
                self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace")[:2000])
                image = out
                if target in ("ماك-arm64", "سي-ماك-arm64"):
                    # ماك (خطة-ماك.md، م-٥): أصلي على طول، وطريق سي بـclang الجهاز.
                    if sys.platform != "darwin":
                        self.skipTest("مش على ماك")
                    if target == "سي-ماك-arm64":
                        with open(out, encoding="utf-8") as handle:
                            self.assertEqual(handle.read().count("ain_elect()"), 2)
                        image = out + ".mac"
                        built = subprocess.run([clang, *test_target.CLANG_MAC, out, "-o", image],
                                               capture_output=True, timeout=300)
                        self.assertEqual(built.returncode, 0, built.stderr.decode("utf-8", "replace")[:2000])
                    self._judge(target, self._windows(image), allowed)
                    continue
                if target in ("arm64", "x64", "سي") and not can_run_pe():
                    self.skipTest("صورة ويندوز — بتشتغل على ويندوز بس")
                if target.startswith("سي"):
                    if not clang:
                        self.skipTest("مفيش clang")
                    with open(out, encoding="utf-8") as handle:
                        self.assertEqual(handle.read().count("ain_elect()"), 2)   # الفخ و«وقّف»
                    if target == "سي":
                        image = out + ".exe"
                        flags = ["--target=aarch64-pc-windows-msvc", "-nostdlib", "-fno-sanitize=undefined",
                                 "-mno-stack-arg-probe", "-fuse-ld=lld", "-Wl,/entry:ain_entry",
                                 "-Wl,/subsystem:console", "-Xlinker", STACK_COMMIT, out, "-lkernel32"]
                    else:
                        # `-fuse-ld=lld` (CLANG_LINUX): مش موجود على ماك من غير LLVM كامل.
                        if not shutil.which("ld.lld"):
                            self.skipTest("مفيش ld.lld")
                        image = out + ".elf"
                        triple = "aarch64-linux-gnu" if target.endswith("arm64") else "x86_64-linux-gnu"
                        flags = ["--target=" + triple, *CLANG_LINUX, out]
                    built = subprocess.run([clang, *flags, "-o", image], capture_output=True, timeout=300)
                    self.assertEqual(built.returncode, 0, built.stderr.decode("utf-8", "replace")[:2000])
                if target in ("arm64", "x64", "سي"):
                    runs = self._windows(image)
                else:
                    got = self._linux(image, target.endswith("arm64"))
                    if got is None:
                        self.skipTest("مفيش مكان يشغّل %s" % target)
                    runs = got
                self._judge(target, runs, allowed)


class KernelBaseImports(_Compiler):

    def _imports(self, source: str, target: str) -> "dict[str, set[str]]":
        image = pe_inspect.parse_pe(self.build_bytes(source, LIBRARY, "--هدف", target))
        return {(d.dll or "").lower(): {f.name or "" for f in d.functions} for d in image.imports}

    def test_wait_on_address_comes_from_kernelbase(self) -> None:
        for target in ("arm64", "x64"):
            with self.subTest(target):
                imports = self._imports(GOLDEN, target)
                self.assertEqual(sorted(imports), ["kernel32.dll", "kernelbase.dll"])
                self.assertEqual(imports["kernelbase.dll"], {"WaitOnAddress", "WakeByAddressSingle", "WakeByAddressAll"})
                for name in ("CreateThread", "WaitForSingleObject", "GetActiveProcessorCount", "SwitchToThread",
                             "SetThreadDescription", "ExitProcess", "WriteFile"):
                    self.assertIn(name, imports["kernel32.dll"])

    def test_no_threads_no_election(self) -> None:
        self.assertNotIn(b"ain_elect", self.build_bytes(test_target.HELLO, LIBRARY, "--هدف", "سي"))
        self.assertIn(b"ain_elect", self.build_bytes(GOLDEN, LIBRARY, "--هدف", "سي"))


if __name__ == "__main__":
    unittest.main()
