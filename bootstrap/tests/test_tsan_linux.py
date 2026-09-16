"""M12-ب W-9 — شاهد TSan على ``ainbox`` (مش بوّابة؛ الشاهد الرابع بعد المدوّنة والضغط والتوائم).

طريق سي بيعمل الخيوط بـ``clone`` خام في كتلة ``__asm__``، وThreadSanitizer ما بيعرفش الخيط
غير من اعتراضه لـ``pthread_create``. فالشاهد بيبدّل **تعريف ``ain_clone`` المولّد بس** بواحد
فوق pthreads بنفس العقد — نفس المعاملات، و``ctid`` بتتصفّر وبيتصحّى عليها زي
``CLONE_CHILD_CLEARTID`` — وبيسيب باقي الصورة زي ما هي، وبيترجم بـ``clang -fsanitize=thread``.

**الشاهد بيثبت نفسه الأول** (سياسة «اتأكد من العرّاف»): التوأم العطلان لازم يطلّع تقرير سباق،
والسليم لازم يعدّي نضيف. لو الاتنين نضاف يبقى الشاهد أعمى والاختبار بيفشل.

اللي مسكه فعلا لما اشتغل أول مرة (٢٠٢٦-٠٩-١٦):

* ``@ذرّي_اقرا`` على طريق سي كانت بتطلع ``*(T*)p`` خام — مش ذرّية ولا حتى ``volatile``؛
  فـ``C`` ليها حق تطلّعها بره اللفّة. بقت ``__atomic_load_n(…, __ATOMIC_SEQ_CST)``.
* ``نظام.علم_الخيوط`` كان بايت عادي بيتكتب من خيط وبيتقرا من غيره. بقى ذرّي مرتاح.

``@محلي_للخيط`` بره الشاهد: ``CLONE_SETTLS`` مالوش مقابل في pthread من غير ما نكسر TLS بتاع
libc، والشيم بيرجّع ``ENOSYS`` لو اتطلب.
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

from test_spec_samples import ENTRY, stage0_build  # noqa: E402

LIBRARY = os.path.join(PROJECT, "مكتبة")
STRESS = os.path.join(PROJECT, "مترجم", "اختبارات", "خيوط", "ضغط")
HOST = "ainbox"
REMOTE = "/tmp/ain-tsan"

#: ``ain_clone`` فوق pthreads: نفس التوقيع والعقد بتاع النسخة المولّدة.
SHIM = r"""
#include <pthread.h>
#include <stdint.h>
#include <linux/futex.h>
#include <sys/syscall.h>
#include <unistd.h>

struct ain_tsan_arg { void (*entry)(void*); void* arg; int32_t* ctid; };

static void* ain_tsan_trampoline(void* p) {
    struct ain_tsan_arg a = *(struct ain_tsan_arg*)p;
    __builtin_free(p);
    a.entry(a.arg);
    if (a.ctid) {
        __atomic_store_n(a.ctid, 0, __ATOMIC_SEQ_CST);
        syscall(SYS_futex, a.ctid, FUTEX_WAKE, 1, 0, 0, 0);
    }
    return 0;
}

int64_t ain_clone(int64_t flags, int64_t stack_top, int64_t tls, int64_t ctid,
                  int64_t entry, int64_t arg) {
    (void)flags; (void)stack_top;
    if (tls) return -38;                      /* ENOSYS: TLS مش مدعوم في الشاهد */
    struct ain_tsan_arg* a = __builtin_malloc(sizeof *a);
    if (!a) return -12;
    a->entry = (void (*)(void*))(uintptr_t)entry;
    a->arg = (void*)(uintptr_t)arg;
    a->ctid = (int32_t*)(uintptr_t)ctid;
    if (a->ctid) __atomic_store_n(a->ctid, 1, __ATOMIC_SEQ_CST);
    pthread_t t;
    if (pthread_create(&t, 0, ain_tsan_trampoline, a) != 0) { __builtin_free(a); return -11; }
    pthread_detach(t);
    return 1;
}
"""

CLONE_ASM = '__asm__(\n    ".text\\n.globl ain_clone'
START_ASM = '".globl _start\\n_start:\\n xor %rbp, %rbp\\n call ain_entry\\n hlt\\n"'


def ssh(*command: str) -> subprocess.CompletedProcess:
    # من غير pty أبدا (بيحوّل LF لـCRLF).
    return subprocess.run(["ssh", "-T", "-o", "BatchMode=yes", HOST, " ".join(command)],
                          capture_output=True)


def reachable() -> bool:
    if not shutil.which("ssh"):
        return False
    return ssh("command -v clang >/dev/null && echo نعم").stdout.strip() == b"\xd9\x86\xd8\xb9\xd9\x85"


@unittest.skipUnless(reachable(), "مفيش ainbox بـclang")
class TsanWitness(unittest.TestCase):

    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-tsan-", ignore_cleanup_errors=True)
        cls._exe = os.environ.get("AIN") or os.path.join(cls._tmp.name, "عين١.exe")
        if not os.environ.get("AIN"):
            ok, text = stage0_build(ENTRY, cls._exe)
            if not ok:
                raise AssertionError("المترجم مش بيتبني بالمرحلة صفر:\n%s" % text[:4000])
        ssh("mkdir", "-p", REMOTE)

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmp.cleanup()

    def ain(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run([self._exe, *args], capture_output=True)

    def _races(self, name: str, source: str) -> int:
        """بيبني البرنامج لطريق سي-لينكس-x64، يبدّل الـclone، ويشغّله تحت TSan."""
        local = os.path.join(self._tmp.name, name + ".c")
        done = self.ain("ابني", source, "--مكتبة", LIBRARY, "--هدف", "سي-لينكس-x64",
                        "--ناتج", local)
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace")[:1500])

        text = open(local, encoding="utf-8").read()
        start = text.index(CLONE_ASM)
        end = text.index(");\n", start) + 3
        text = text[:start] + SHIM + text[end:]
        self.assertEqual(text.count(START_ASM), 1, "شكل «_start» اتغيّر")
        text = text.replace(START_ASM, '""') + "\nint main(void) { ain_entry(); return 0; }\n"
        with open(local, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)

        subprocess.run(["scp", "-q", local, "%s:%s/%s.c" % (HOST, REMOTE, name)], check=True)
        built = ssh("cd", REMOTE, "&&", "clang -fsanitize=thread -g -O1 -pthread",
                    "-fno-sanitize=undefined", "-o", name, name + ".c")
        self.assertEqual(built.returncode, 0, built.stderr.decode("utf-8", "replace")[:1500])
        run = ssh("cd", REMOTE, "&&", "TSAN_OPTIONS=halt_on_error=0", "./" + name, "2>&1")
        self.report = run.stdout.decode("utf-8", "replace")
        return self.report.count("WARNING: ThreadSanitizer: data race")

    def test_the_broken_twins_are_caught(self) -> None:
        """العرّاف بيشوف: التوأمين العطلانين لازم يطلّعوا سباق."""
        for name in ("01_زوّد_من_خيوط", "04_قفل_قايمة"):
            with self.subTest(name):
                races = self._races("توأم_" + name, os.path.join(STRESS, "توائم", name + ".عين"))
                self.assertGreater(races, 0, "التوأم العطلان عدّى نضيف — الشاهد أعمى")

    def test_the_stress_programs_are_clean(self) -> None:
        for name in ("01_زوّد_من_خيوط", "04_قفل_قايمة"):
            with self.subTest(name):
                races = self._races(name, os.path.join(STRESS, name + ".عين"))
                self.assertEqual(races, 0, self.report[:3000])


if __name__ == "__main__":
    unittest.main()
