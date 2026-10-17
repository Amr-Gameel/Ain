"""M10-B -- packages: ``اعتمادية`` in ``عين.حزمة``, ``عين.قفل``, ``عين نزّل`` and ``عين زوّد``.

A throwaway workspace with three packages:

* ``حساب`` -- a path dependency that imports its own module through its package name
  (``هات حساب.مساعد``), so the same source builds standalone and as a dependency;
* ``تكرار`` -- a git dependency in a local repository (``file://``, no network) with a tag ``v1``
  and a later commit on ``main`` that changes what it prints;
* ``تطبيق`` -- depends on both.

The checks: ``نزّل`` clones the git dependency at the tag and writes its commit to the lock; the
build imports ``حساب.جمع`` and ``تكرار.كرر``; after the dependency's ``main`` moves, deleting the clone
and fetching again still checks out the locked commit (the old output); removing the lock and fetching
picks the tag again; ``زوّد`` appends a dependency line and fetches; an unknown source form is refused.

Ghait packages (غ-١، غ-٤، غ-٥ from the Ghait project): ``مطلوب اسم = "قيد"`` resolves to
``<root>/.غيط-حزم/<اسم>`` with no ghait involved in the build, nested requirements resolve flat under the
root, ``اسم`` names the package like ``الاسم``, a missing download is one clear error, ``نزّل``/``زوّد`` hand
over to ``غيط`` (a stand-in script here, from ``عين_غيط``), and ``شغّل`` keeps ``--اعتمادية``.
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

ENTRY = os.path.join(PROJECT, "مترجم", "عين.عين")
LIBRARY = os.path.join(PROJECT, "مكتبة")


def write(path: str, text: str) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)


def rmtree(path: str) -> None:
    """git بيعمل ملفات للقراية بس على ويندوز؛ ``shutil.rmtree`` لوحده بيسيب ‎.git‎ نصّه."""
    def unlock(func, target, _info):  # type: ignore[no-untyped-def]
        os.chmod(target, 0o700)
        func(target)
    if os.path.exists(path):
        shutil.rmtree(path, onerror=unlock)


def git(cwd: str, *args: str) -> str:
    done = subprocess.run(["git", "-c", "user.name=ain", "-c", "user.email=ain@example.org", *args],
                          cwd=cwd, capture_output=True, timeout=120)
    if done.returncode != 0:
        raise AssertionError(done.stderr.decode("utf-8", "replace"))
    return done.stdout.decode("utf-8", "replace").strip()


class Packages(unittest.TestCase):
    _tmp: "tempfile.TemporaryDirectory[str] | None" = None
    _exe: "str | None" = None

    @classmethod
    def setUpClass(cls) -> None:
        if shutil.which("git") is None:
            raise unittest.SkipTest("مفيش git")
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-pkgs-", ignore_cleanup_errors=True)
        # على ماك `/var` رابط لـ`/private/var`، و`..` بيتحل في النظام بعد الرابط — المسار الحقيقي من الأول.
        cls._tmp.name = os.path.realpath(cls._tmp.name)
        cls._exe = os.environ.get("AIN") or os.path.join(cls._tmp.name, "عين١.exe")
        if not os.environ.get("AIN"):
            ok, text = stage0_build(ENTRY, cls._exe)
            if not ok:
                raise AssertionError("المترجم مش بيتبني بالمرحلة صفر:\n%s" % text[:4000])

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()

    def ain(self, *args: str, cwd: "str | None" = None) -> subprocess.CompletedProcess:
        assert self._exe
        return subprocess.run([self._exe, *args], capture_output=True, timeout=600, cwd=cwd)

    def build_run(self, app: str) -> str:
        assert self._tmp
        exe = os.path.join(self._tmp.name, "تطبيق.exe")
        done = self.ain("ابني", os.path.join(app, "ابدأ.عين"), "--مكتبة", LIBRARY, "--ناتج", exe)
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace"))
        return subprocess.run([exe], capture_output=True, timeout=60).stdout.decode("utf-8").replace("\r\n", "\n")

    def test_path_and_git_dependencies_with_a_lock(self) -> None:
        assert self._tmp
        base = os.path.join(self._tmp.name, "مساحة")
        # حساب: اعتمادية مسار بتستورد نفسها باسمها.
        write(os.path.join(base, "حساب", "عين.حزمة"), 'الاسم = "حساب"\n')
        write(os.path.join(base, "حساب", "مساعد.عين"), "عام دالة ضعف(ن: ص٦٤): ص٦٤ = ن * ٢\n")
        write(os.path.join(base, "حساب", "جمع.عين"),
              "هات حساب.مساعد\n\nعام دالة اجمع_ضعف(أ: ص٦٤، ب: ص٦٤): ص٦٤ = مساعد.ضعف(أ + ب)\n")
        # تكرار: مستودع git محلي، v1 وبعدها commit تاني.
        repo = os.path.join(base, "مستودع_تكرار")
        write(os.path.join(repo, "عين.حزمة"), 'الاسم = "تكرار"\n')
        write(os.path.join(repo, "كرر.عين"), 'عام دالة نسخة(): نص = "واحد"\n')
        git(repo, "init", "--quiet", "-b", "main")
        git(repo, "add", "-A")
        git(repo, "commit", "--quiet", "-m", "v1")
        git(repo, "tag", "v1")
        v1 = git(repo, "rev-parse", "HEAD")
        write(os.path.join(repo, "كرر.عين"), 'عام دالة نسخة(): نص = "اتنين"\n')
        git(repo, "commit", "--quiet", "-am", "v2")
        url = "file:///" + repo.replace("\\", "/")
        # التطبيق.
        app = os.path.join(base, "تطبيق")
        write(os.path.join(app, "عين.حزمة"),
              'الاسم = "تطبيق"\nاعتمادية حساب = "مسار ../حساب"\nاعتمادية تكرار = "git %s#v1"\n' % url)
        write(os.path.join(app, "ابدأ.عين"),
              'هات حساب.جمع\nهات تكرار.كرر\n\ndالة ابدأ() {\n    اطبع("{جمع.اجمع_ضعف(٢، ٣)} {كرر.نسخة()}")\n}\n'
              .replace("dالة", "دالة"))

        done = self.ain("نزّل", app)
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace"))
        with open(os.path.join(app, "عين.قفل"), encoding="utf-8") as handle:
            lock = handle.read()
        self.assertIn("اعتمادية تكرار = \"git %s %s\"" % (url, v1), lock)
        self.assertIn("اعتمادية حساب = \"مسار ../حساب\"", lock)
        self.assertEqual(self.build_run(app), "10 واحد\n")

        # القفل بيكسب: نسخة جديدة بعد ما main اتحرك بترجع لنفس الـcommit.
        rmtree(os.path.join(app, ".عين"))
        write(os.path.join(app, "عين.حزمة"),
              'الاسم = "تطبيق"\nاعتمادية حساب = "مسار ../حساب"\nاعتمادية تكرار = "git %s#main"\n' % url)
        done = self.ain("نزّل", app)
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace"))
        self.assertEqual(self.build_run(app), "10 واحد\n")

        # من غير قفل المرجع هو اللي بيتاخد.
        os.remove(os.path.join(app, "عين.قفل"))
        rmtree(os.path.join(app, ".عين"))
        done = self.ain("نزّل", app)
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace"))
        self.assertEqual(self.build_run(app), "10 اتنين\n")

        # «زوّد»: سطر جديد في المانيفست ونزّل.
        write(os.path.join(base, "زيادة", "عين.حزمة"), 'الاسم = "زيادة"\n')
        write(os.path.join(base, "زيادة", "زيادة.عين"), "عام دالة واحد(): ص٦٤ = ١\n")
        done = self.ain("زوّد", "زيادة", "مسار ../زيادة", app)
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace"))
        with open(os.path.join(app, "عين.حزمة"), encoding="utf-8") as handle:
            self.assertIn('اعتمادية زيادة = "مسار ../زيادة"', handle.read())
        write(os.path.join(app, "ابدأ.عين"), 'هات زيادة\n\nدالة ابدأ() {\n    اطبع("{زيادة.واحد()}")\n}\n')
        self.assertEqual(self.build_run(app), "1\n")

        done = self.ain("زوّد", "غلط", "ftp://x", app)
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("مصدر الاعتمادية", done.stderr.decode("utf-8", "replace"))

    def test_dependency_modules_resolve_from_their_own_root(self) -> None:
        """ط-٥ (محرر عين): وحدة جوه اعتمادية بتستورد جيرانها بأسمائهم المحلية (`هات مصدر`) — زي
        المترجم نفسه لما المحرر يستورد `مترجم.محلل_لفظي`. قبل كده «هات» دي كانت بتدوّر في جذر
        التطبيق، فتفشل، أو تلاقي وحدة التطبيق اللي بنفس الاسم. والملف ما بيتحمّلش بمفتاحين: النوع
        اللي التطبيق بيوصله بـ`لغة.مصدر` هو هو اللي `محلل` شايفه بـ`مصدر`."""
        assert self._tmp
        base = os.path.join(self._tmp.name, "ط٥")
        lang = os.path.join(base, "لغة")
        write(os.path.join(lang, "عين.حزمة"), 'الاسم = "لغة"\n')
        write(os.path.join(lang, "مصدر.عين"),
              "عام نوع ملف {\n    عام النص: نص\n}\n\nعام دالة من_نص(ن: نص): ملف = ملف { النص: ن }\n")
        write(os.path.join(lang, "أدوات", "عد.عين"),
              "عام دالة طوله(ن: نص): مقاس = ن.طول\n")
        write(os.path.join(lang, "محلل.عين"),
              "هات مصدر\nهات أدوات.عد\n\n"
              "عام دالة حلل(م: مصدر.ملف): مقاس = عد.طوله(م.النص)\n")
        app = os.path.join(base, "محرر")
        write(os.path.join(app, "عين.حزمة"), 'الاسم = "محرر"\nاعتمادية لغة = "مسار ../لغة"\n')
        # وحدة في التطبيق بنفس اسم وحدة الاعتمادية: كل واحدة تفضل في حزمتها.
        write(os.path.join(app, "مصدر.عين"), 'عام دالة اسمه(): نص = "مصدر المحرر"\n')
        write(os.path.join(app, "وسيط.عين"),
              'هات لغة.مصدر\n\nعام دالة اعمل(): مصدر.ملف = مصدر.من_نص("سلام")\n')
        write(os.path.join(app, "ابدأ.عين"),
              "هات لغة.محلل\nهات وسيط\nهات مصدر\n\n"
              "دالة ابدأ() {\n"
              '    اطبع("{محلل.حلل(وسيط.اعمل())} {مصدر.اسمه()}")\n'
              "}\n")
        self.assertEqual(self.build_run(app), "8 مصدر المحرر\n")

    def test_the_compiler_front_end_runs_in_process_on_the_growing_library(self) -> None:
        """ط-٦ (محرر عين): الواجهة (المحلل اللفظي والنحوي والمدقق) مكتوبة على `مكتبة٠`، فحزمة بتستوردها
        كانت بتقع على `مكتبة` بـ«مش عارف الاسم «مخصص»» و`فيض`/`اقسم_مرة` اللي شكلهم مختلف. دلوقتي
        `أي_مخصص` اسم في المكتبتين، والمحلل اللفظي مابيستعملش `@…_بفيض`، و`حزم`/`وصف_الهدف` بيقسموا بـ
        `رموز.اقسم_عند` — فبرنامج بيعدّ رموز وعقد ملف في نفس العملية بيتبني ويشتغل، والمدقق بيتفحص."""
        assert self._tmp
        base = os.path.join(self._tmp.name, "ط٦")
        app = os.path.join(base, "محرر")
        compiler = os.path.relpath(os.path.join(PROJECT, "مترجم"), app).replace("\\", "/")
        write(os.path.join(app, "عين.حزمة"), 'الاسم = "محرر"\nاعتمادية مترجم = "مسار %s"\n' % compiler)
        write(os.path.join(app, "ابدأ.عين"),
              "هات نظام\nهات مترجم.مصدر\nهات مترجم.تشخيص\nهات مترجم.محلل_لفظي\nهات مترجم.محلل_نحوي\n"
              "هات مترجم.شجرة\n\n"
              "دالة ابدأ() {\n"
              "    حط مخ = نظام.مخصص_عام {}\n"
              '    خلي نصه = "دالة ضعف(س: ص٦٤): ص٦٤ = س * ٢\\n\\nدالة ابدأ() {{\\n    خلي ن = ضعف(٢١\\n'
              '    اطبع(ن)\\n}}\\n"\n'
              '    حط ملف = مصدر.ملف_مصدر.جديد("تجربة.عين"، نصه، ٠، "تجربة"، &مخ) والا { رجّع }\n'
              "    حط كيس = تشخيص.كيس_تشخيصات.جديد(&مخ)\n"
              "    خلي رموزه = محلل_لفظي.حلل(&ملف، &كيس، &مخ) والا { رجّع }\n"
              "    حط ش = شجرة.شجرة.جديد(&مخ)\n"
              "    خلي جذر = محلل_نحوي.حلل_البرنامج(رموزه، &ملف، &كيس، &ش، &مخ)\n"
              '    اطبع("{رموزه.عدد()} {ش.العقد.طول} {جذر ≠ ٠} {كيس.عدد()}")\n'
              "}\n")
        write(os.path.join(app, "فحص.عين"), "هات مترجم.مدقق\n\nدالة ابدأ() {\n}\n")
        done = self.ain("نزّل", app)
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace"))
        # السطر فيه قوس مقفلش: رموز وعقد والتعافي كمّل، وتشخيص للقوس.
        self.assertEqual(self.build_run(app), "32 17 صح 2\n")
        done = self.ain("افحص", os.path.join(app, "فحص.عين"), "--مكتبة", LIBRARY)
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace")[-3000:])

    def test_a_dependency_folder_from_the_command_line_or_the_environment(self) -> None:
        """ط-٢٢ (محرر عين): حَكَم المحرر بيبني على نسخة `git archive` في مجلد مؤقت، فالمسار اللي في `عين.حزمة`
        غلط هناك. `--اعتمادية اسم=مجلد` (أو `عين_اعتماديات=اسم=مجلد;…`) بيكسب على المانيفست والقفل — ومن غيره
        البناء بيقع لأن المسار المكتوب مش موجود."""
        assert self._tmp
        app = os.path.join(self._tmp.name, "ط٢٢", "محرر")
        write(os.path.join(app, "عين.حزمة"), 'الاسم = "محرر"\nاعتمادية مترجم = "مسار ../مش_هنا/مترجم"\n')
        write(os.path.join(app, "ابدأ.عين"),
              "هات نظام\nهات مترجم.مصدر\nهات مترجم.تشخيص\nهات مترجم.محلل_لفظي\n\n"
              "دالة ابدأ() {\n"
              "    حط مخ = نظام.مخصص_عام {}\n"
              '    حط ملف = مصدر.ملف_مصدر.جديد("ت.عين"، "خلي س = ١"، ٠، "ت"، &مخ) والا { رجّع }\n'
              "    حط كيس = تشخيص.كيس_تشخيصات.جديد(&مخ)\n"
              "    خلي رموزه = محلل_لفظي.حلل(&ملف، &كيس، &مخ) والا { رجّع }\n"
              '    اطبع("{رموزه.عدد()}")\n'
              "}\n")
        exe = os.path.join(self._tmp.name, "ط٢٢.exe")
        entry = os.path.join(app, "ابدأ.عين")
        compiler = os.path.join(PROJECT, "مترجم")
        done = self.ain("ابني", entry, "--مكتبة", LIBRARY, "--ناتج", exe)
        self.assertNotEqual(done.returncode, 0, "المسار المكتوب غلط والبناء عدّى؟")
        done = self.ain("ابني", entry, "--مكتبة", LIBRARY, "--اعتمادية", "مترجم=" + compiler, "--ناتج", exe)
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace")[-3000:])
        ran = subprocess.run([exe], capture_output=True, timeout=60).stdout.decode("utf-8").strip()
        self.assertEqual(ran, "5")
        os.remove(exe)
        assert self._exe
        env = dict(os.environ, **{"عين_اعتماديات": "غيرها=C:/x;مترجم=" + compiler})
        done = subprocess.run([self._exe, "ابني", entry, "--مكتبة", LIBRARY, "--ناتج", exe],
                              capture_output=True, timeout=600, env=env)
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace")[-3000:])


    def test_ghait_packages_resolve_from_the_ghait_folder(self) -> None:
        """غ-٥ و غ-٤: «مطلوب» بيتقرا من `.غيط-حزم/<اسم>` تحت جذر البناء — حتى لو اللي طالبه حزمة تانية
        (غيط بيطلّعهم مسطّحين) — و«اسم» بيسمّي الحزمة زي «الاسم» (`هات حساب.مساعد` جوه حساب)."""
        assert self._tmp
        app = os.path.join(self._tmp.name, "غيط", "تطبيق")
        write(os.path.join(app, "عين.حزمة"),
              'اسم = "تطبيق"\nمخزن = "غيط://127.0.0.1:7070"\nمطلوب حساب = "^1.0"\n')
        write(os.path.join(app, "ابدأ.عين"), 'هات حساب\n\nدالة ابدأ() {\n    اطبع("{حساب.أربعة(٥)}")\n}\n')
        pkgs = os.path.join(app, ".غيط-حزم")
        write(os.path.join(pkgs, "حساب", "عين.حزمة"), 'اسم = "حساب"\nنسخة = "1.0.0"\nمطلوب جبر = "^1"\n')
        write(os.path.join(pkgs, "حساب", "حساب.عين"),
              "هات حساب.مساعد\n\nعام دالة أربعة(ن: ص٦٤): ص٦٤ = مساعد.ضعف(مساعد.ضعف(ن))\n")
        write(os.path.join(pkgs, "حساب", "مساعد.عين"), "هات جبر\n\nعام دالة ضعف(ن: ص٦٤): ص٦٤ = جبر.ضعف(ن)\n")
        write(os.path.join(pkgs, "جبر", "عين.حزمة"), 'اسم = "جبر"\nنسخة = "1.2.0"\n')
        write(os.path.join(pkgs, "جبر", "جبر.عين"), "عام دالة ضعف(ن: ص٦٤): ص٦٤ = ن * ٢\n")
        self.assertEqual(self.build_run(app), "20\n")
        # غيط ما نزّلش «جبر»: غلطة واحدة بتقول تعمل إيه، مش «مش عارف الاسم».
        rmtree(os.path.join(pkgs, "جبر"))
        done = self.ain("ابني", os.path.join(app, "ابدأ.عين"), "--مكتبة", LIBRARY,
                        "--ناتج", os.path.join(self._tmp.name, "غيط.exe"))
        self.assertNotEqual(done.returncode, 0)
        err = done.stderr.decode("utf-8", "replace")
        self.assertIn("«جبر» مطلوبة في عين.حزمة بس مش نازلة", err)
        self.assertIn("غيط نزّل", err)

    @unittest.skipIf(os.name == "nt", "غيط بديل بسكريبت شل")
    def test_fetch_and_add_hand_over_to_ghait(self) -> None:
        """`عين نزّل` في مشروع فيه «مطلوب» بيشغّل `غيط نزّل` (ومش بيكتب «عين.قفل»)، و`عين زوّد اسم [قيد]`
        بيشغّل `غيط زوّد` وبعده `غيط نزّل`. ومن غير غيط الغلطة بتقول يتحط فين."""
        assert self._tmp
        base = os.path.join(self._tmp.name, "غيط_بديل")
        app = os.path.join(base, "تطبيق")
        write(os.path.join(app, "عين.حزمة"), 'اسم = "تطبيق"\nمطلوب جبر = "^1"\n')
        log = os.path.join(base, "سجل.txt")
        fake = os.path.join(base, "غيط")
        write(fake, '#!/bin/sh\necho "$@" >> "%s"\n' % log)
        os.chmod(fake, 0o755)
        env = dict(os.environ, **{"عين_غيط": fake})
        assert self._exe
        for args in (["نزّل"], ["زوّد", "حساب", "~0.3"], ["زوّد", "عدّاد"]):
            done = subprocess.run([self._exe, *args], capture_output=True, timeout=120, cwd=app, env=env)
            self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace"))
        with open(log, encoding="utf-8") as handle:
            calls = handle.read().splitlines()
        self.assertEqual(calls, ["--في %s %s" % (app, verb) for verb in
                                 ("نزّل", "زوّد حساب ~0.3", "نزّل", "زوّد عدّاد", "نزّل")])
        self.assertFalse(os.path.exists(os.path.join(app, "عين.قفل")))
        # من بره المجلد: الجذر بيوصل لغيط بـ«--في».
        done = subprocess.run([self._exe, "نزّل", app], capture_output=True, timeout=120, cwd=base, env=env)
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace"))
        with open(log, encoding="utf-8") as handle:
            self.assertEqual(handle.read().splitlines()[-1], "--في %s نزّل" % app)
        env = dict(os.environ, PATH=os.path.dirname(shutil.which("sh") or "/bin"))
        env.pop("عين_غيط", None)
        done = subprocess.run([self._exe, "نزّل"], capture_output=True, timeout=120, cwd=app, env=env)
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("مش لاقي «غيط»", done.stderr.decode("utf-8", "replace"))

    def test_run_keeps_command_line_dependencies(self) -> None:
        """غ-١: `عين شغّل` و`عين اختبر` بيبنوا بخيارات جديدة وكانوا بيرموا `--اعتمادية` — «ابني» بيلاقي
        `هات جبر` و«شغّل» بنفس الوسيطات لأ."""
        assert self._tmp
        base = os.path.join(self._tmp.name, "غ١")
        write(os.path.join(base, "جبر", "جبر.عين"), "عام دالة ضعف(ن: ص٦٤): ص٦٤ = ن * ٢\n")
        entry = os.path.join(base, "تطبيق", "ابدأ.عين")
        write(entry, 'هات جبر\n\nدالة ابدأ() {\n    اطبع("{جبر.ضعف(٢١)}")\n}\n')
        tests = os.path.join(base, "تطبيق", "اختبار.عين")
        write(tests, 'هات جبر\n\n@اختبار\nدالة الضعف_صح() {\n    اتأكد(جبر.ضعف(٢) == ٤، "ضعف")\n}\n')
        dep = "جبر=" + os.path.join(base, "جبر")
        done = self.ain("شغّل", entry, "--مكتبة", LIBRARY, "--اعتمادية", dep)
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace"))
        self.assertEqual(done.stdout.decode("utf-8").strip(), "42")
        done = self.ain("اختبر", tests, "--مكتبة", LIBRARY, "--اعتمادية", dep)
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace") + done.stdout.decode("utf-8"))


if __name__ == "__main__":
    unittest.main()
