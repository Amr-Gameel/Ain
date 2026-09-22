"""استعلام المحرر (O-3): ``عين افحص ملف.عين --عند سطر:عمود``.

إضافة VS Code (``tools/vscode-ain``) بتبني «النوع عند الوقوف» و«روح للتعريف» على السطر ده، فالاختبار بيثبّت
شكله: متغير محلي ومعامل ومتغير عام ودالة، كل واحد بنوعه ومكان تعريفه، والأعمدة بالحروف مش بالبايتات
(السطور فيها عربي بشدّة)، والموضع اللي مفيش عنده حاجة ``found: false``، والملف اللي فيه أغلاط لسه بيجاوب.
"""

from __future__ import annotations

import json
import os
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

PROGRAM = """نوع نقطة { عام س: ص٦٤ }
خلي العدد: ص٦٤ = ٤
دالة ضعّف(ن: ص٦٤): ص٦٤ = ن * ٢
دالة ابدأ() {
    خلي ن = نقطة { س: ٣ }
    خلي ك = ضعّف(ن.س) + العدد
    اطبع("{ك}")
}
"""


class EditorQuery(unittest.TestCase):
    _tmp: tempfile.TemporaryDirectory | None = None
    _exe = ""

    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-editor-query-")
        cls._exe = os.path.join(cls._tmp.name, "عين١.exe")
        ok, text = stage0_build(ENTRY, cls._exe)
        if not ok:
            raise AssertionError(f"مترجم المرحلة ١ مش بيترجم:\n{text}")

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()

    def ask(self, source: str, line: "int | str", col: "int | str") -> dict:
        assert self._tmp
        file = os.path.join(self._tmp.name, "برنامج.عين")
        with open(file, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(source)
        done = subprocess.run(
            [self._exe, "افحص", "برنامج.عين", "--مكتبة", LIBRARY, "--عند", f"{line}:{col}"],
            capture_output=True, cwd=self._tmp.name, timeout=120,
        )
        lines = [l for l in done.stdout.decode("utf-8").splitlines() if l.startswith("{")]
        self.assertEqual(len(lines), 1, done.stdout.decode("utf-8") + done.stderr.decode("utf-8"))
        return json.loads(lines[0])

    def test_local(self) -> None:
        r = self.ask(PROGRAM, 6, 18)
        self.assertTrue(r["found"])
        self.assertEqual((r["kind"], r["name"], r["type"]), ("محلي", "ن", "ص٦٤"))
        self.assertEqual((r["def"]["line"], r["def"]["col"]), (5, 9))

    def test_function_columns_are_characters(self) -> None:
        # «ضعّف» فيها شدّة: أربع حروف وتمن بايتات+٢. العمود ١٣ بالحروف.
        r = self.ask(PROGRAM, 6, 14)
        self.assertEqual((r["kind"], r["type"]), ("دالة", "دالة(ص٦٤):ص٦٤"))
        self.assertEqual((r["col"], r["endCol"]), (13, 17))
        self.assertEqual((r["def"]["line"], r["def"]["col"]), (3, 6))

    def test_parameter_and_global(self) -> None:
        r = self.ask(PROGRAM, 3, 26)
        self.assertEqual((r["kind"], r["name"]), ("معامل", "ن"))
        self.assertEqual((r["def"]["line"], r["def"]["col"]), (3, 11))
        r = self.ask(PROGRAM, 6, 26)
        self.assertEqual((r["kind"], r["name"]), ("عام", "العدد"))
        self.assertEqual(r["def"]["line"], 2)

    def test_arabic_digits(self) -> None:
        """ط-١٢: `--عند ٦:١٨` زي `--عند 6:18` بالظبط — المحرر بيكتب الأرقام اللي شايفها."""
        self.assertEqual(self.ask(PROGRAM, "٦", "١٨"), self.ask(PROGRAM, 6, 18))
        self.assertEqual(self.ask(PROGRAM, "۶", "۱۸"), self.ask(PROGRAM, 6, 18))

    def test_nothing_there(self) -> None:
        self.assertEqual(self.ask(PROGRAM, 1, 1), {"found": False})

    def test_answers_mid_edit_with_a_parse_error(self) -> None:
        """ط-٦ (محرر عين): السطر لسه بيتكتب والتحليل وقع — الاستعلام بيجاوب على الشجرة المتعافية.

        قبل كده السواق كان بيرجع قبل المدقق عند أي غلط تحليل، فالإجابة كانت ``{"found": false}``.
        """
        broken = PROGRAM.replace('اطبع("{ك}")', 'خلي ناقص = ضعّف(')
        self.assertIn("ضعّف(", broken)
        r = self.ask(broken, 6, 18)
        self.assertTrue(r["found"], r)
        self.assertEqual((r["kind"], r["name"]), ("محلي", "ن"))

    def test_answers_in_the_same_function_as_the_broken_line(self) -> None:
        """ط-١٦: السطر المكسور في **نفس** الدالة. «ن +» بيعدّي آخر السطر، والغلطة بتطلع عند «رجّع»
        اللي بعدها؛ التعافي كان بياكل «رجّع ن» كمان، فالاستعلام يقول مفيش والمدقق يشتكي من آخر الدالة."""
        broken = "دالة ابدأ(): ص٣٢ {\n    خلي ن: ص٣٢ = ٣\n    خلي م = ن +\n    رجّع ن\n}\n"
        r = self.ask(broken, 4, 10)
        self.assertTrue(r["found"], r)
        self.assertEqual((r["kind"], r["name"], r["type"]), ("محلي", "ن", "ص٣٢"))

    COMPLETING = ("هات نظام.ملفات\n\nنوع نقطة {\n    عام السين: ص٦٤\n    عام الصاد: ص٦٤\n}\n\n"
                  "طبّق على نقطة {\n    دالة طولها(ده): ص٦٤ = ده.السين + ده.الصاد\n}\n\n"
                  "ثابت حد: ص٦٤ = ١٠\n\ndالة ضعّف(ن: ص٦٤): ص٦٤ = ن * ٢\n\n"
                  "دالة ابدأ() {\n    خلي نق = نقطة { السين: ١، الصاد: ٢ }\n    خلي عدد = ضعّف(نق.طولها())\n"
                  "    خلي س = @@\n    اطبع(\"{عدد}\")\n}\n").replace("dالة", "دالة")

    def complete(self, typed: str) -> "list[dict]":
        """``--اللي_ينفع`` والمؤشر بعد ``typed`` في سطر ١٩ (السطر اللي لسه بيتكتب)."""
        assert self._tmp
        file = os.path.join(self._tmp.name, "تكملة.عين")
        with open(file, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(self.COMPLETING.replace("@@", typed))
        col = len("    خلي س = " + typed) + 1
        done = subprocess.run([self._exe, "افحص", "تكملة.عين", "--مكتبة", LIBRARY, "--اللي_ينفع", f"19:{col}"],
                              capture_output=True, cwd=self._tmp.name, timeout=120)
        lines = [l for l in done.stdout.decode("utf-8").splitlines() if l.startswith("{")]
        self.assertTrue(lines, done.stdout.decode("utf-8") + done.stderr.decode("utf-8"))
        return [json.loads(l) for l in lines]

    def test_completion_members_after_a_dot(self) -> None:
        """ط-١٧: بعد ``نق.`` (سطر مكسور) الحقول والطرق بأنواعها — من الشجرة المتعافية (ط-١٦)."""
        got = {(r["name"], r["kind"], r["type"]) for r in self.complete("نق.")}
        self.assertEqual(got, {("السين", "حقل", "ص٦٤"), ("الصاد", "حقل", "ص٦٤"),
                               ("طولها", "طريقة", "دالة(تكملة.نقطة):ص٦٤")})
        self.assertEqual({r["prefix"] for r in self.complete("نق.ال")}, {"ال"})
        self.assertEqual({r["name"] for r in self.complete("نق.ال")}, {"السين", "الصاد"})

    def test_completion_in_scope_with_a_prefix(self) -> None:
        """المدى: المحليات اللي قبل المؤشر ومش اللي بيتعرّف في نفس السطر، وعناصر الوحدة بكتابتها في المصدر
        (``ضعّف`` مش المطبّع ``ضعف``)، واللي ``هات`` جابه — والبادئة بتصفّي."""
        every = {r["name"]: r for r in self.complete("")}
        self.assertEqual(set(every), {"عدد", "نق", "نقطة", "حد", "ضعّف", "ابدأ", "ملفات"})
        self.assertEqual((every["عدد"]["kind"], every["عدد"]["type"]), ("محلي", "ص٦٤"))
        self.assertEqual((every["حد"]["kind"], every["حد"]["type"]), ("ثابت", "ص٦٤"))
        self.assertEqual((every["ضعّف"]["kind"], every["ضعّف"]["type"]), ("دالة", "دالة(ص٦٤):ص٦٤"))
        self.assertEqual(every["ضعّف"]["def"]["line"], 14)
        self.assertEqual(every["ملفات"]["kind"], "وحدة")
        self.assertEqual([r["name"] for r in self.complete("ض")], ["ضعّف"])

    def test_completion_module_members(self) -> None:
        """بعد ``ملفات.`` عناصر الوحدة العامة؛ الدالة اللي ماحدش ندهها توقيعها زي ما هو مكتوب."""
        got = {r["name"]: r["type"] for r in self.complete("ملفات.اقرا")}
        self.assertIn("اقرا_كله", got)
        self.assertTrue(got["اقرا_كله"].startswith("دالة(مسار: نص"), got["اقرا_كله"])

    def test_json_diagnostics_include_type_errors_after_a_parse_error(self) -> None:
        assert self._tmp
        source = ('دالة ابدأ() {\n    خلي س: نص = ٥\n    خلي ك = (\n}\n')
        file = os.path.join(self._tmp.name, "برنامج.عين")
        with open(file, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(source)
        done = subprocess.run([self._exe, "افحص", "برنامج.عين", "--مكتبة", LIBRARY, "--تشخيص_json"],
                              capture_output=True, cwd=self._tmp.name, timeout=120)
        # التشخيصات (JSON أو نص) على مجرى الأغلاط؛ ومجرى الخرج للاستعلام بس.
        text = (done.stdout + done.stderr).decode("utf-8")
        codes = [json.loads(l)["code"] for l in text.splitlines() if l.startswith("{")]
        self.assertIn("type-mismatch", codes, codes)
        # و«افحص» العادي زي ما هو: بيقف عند غلط التحليل، زي المرحلة صفر.
        plain = subprocess.run([self._exe, "افحص", "برنامج.عين", "--مكتبة", LIBRARY],
                               capture_output=True, cwd=self._tmp.name, timeout=120)
        self.assertNotIn("type mismatch", plain.stderr.decode("utf-8", "replace"))

    def test_token_stream_has_comments(self) -> None:
        """``--اطبع_الرموز`` بيطلّع التعليقات كرموز ``تعليق`` بعلامتها — المحرر كان بيستنتجها من الفجوات.

        المدايات بالحروف زي باقي الرموز، و``//`` جوه نص مش تعليق.
        """
        assert self._tmp
        source = ('/// دالة\nدالة ابدأ() { // تعليق\n    /* جوه /* متداخل */ */ اطبع("http://x") //! آخر\n}\n')
        file = os.path.join(self._tmp.name, "رموز.عين")
        with open(file, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(source)
        done = subprocess.run([self._exe, "افحص", "رموز.عين", "--اطبع_الرموز"],
                              capture_output=True, cwd=self._tmp.name, timeout=120)
        got = [tuple(l.split("\t")) for l in done.stdout.decode("utf-8").splitlines() if l.startswith("تعليق\t")]

        def span(text: str, mark: str) -> tuple:
            a = source.index(text)
            return ("تعليق", str(a), str(a + len(text)), mark)

        self.assertEqual(got, [span("/// دالة", "///"), span("// تعليق", "//"),
                               span("/* جوه /* متداخل */ */", "/*"), span("//! آخر", "//!")])

    def test_comment_tokens_after_a_bom(self) -> None:
        """ط-١٨: بعد الـBOM أول التعليق كان بيعدّه وآخره لأ (``تعليق 11 14`` والصح ``10 14``)."""
        assert self._tmp
        file = os.path.join(self._tmp.name, "علامة.عين")
        with open(file, "wb") as handle:
            handle.write(b"\xef\xbb\xbf" + "خلي س = ١ // ت\n".encode("utf-8"))
        done = subprocess.run([self._exe, "افحص", "علامة.عين", "--اطبع_الرموز"],
                              capture_output=True, cwd=self._tmp.name, timeout=120)
        lines = [l.split("\t")[:3] for l in done.stdout.decode("utf-8").splitlines()]
        self.assertIn(["خلي", "0", "3"], lines)
        self.assertIn(["تعليق", "10", "14"], lines)

    def test_query_diagnostics_are_json(self) -> None:
        """مع ``--عند`` التشخيصات بتطلع JSON كمان (على مجرى الأغلاط)، مش نص."""
        assert self._tmp
        broken = PROGRAM.replace('اطبع("{ك}")', 'خلي غلط_هنا: نص = ك')
        file = os.path.join(self._tmp.name, "برنامج.عين")
        with open(file, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(broken)
        done = subprocess.run([self._exe, "افحص", "برنامج.عين", "--مكتبة", LIBRARY, "--عند", "6:18"],
                              capture_output=True, cwd=self._tmp.name, timeout=120)
        err = [l for l in done.stderr.decode("utf-8").splitlines() if l.strip()]
        self.assertTrue(err, "مفيش تشخيصات")
        for line in err:
            self.assertEqual(json.loads(line)["code"], "type-mismatch")

    def test_answers_despite_errors(self) -> None:
        broken = PROGRAM.replace('اطبع("{ك}")', 'خلي غلط_هنا: نص = ك')
        r = self.ask(broken, 6, 18)
        self.assertEqual((r["kind"], r["name"]), ("محلي", "ن"))


if __name__ == "__main__":
    unittest.main()
