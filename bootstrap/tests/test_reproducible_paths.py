"""ق-٣٢ (عويس): الصورة ما بتشيلش مسار المصدر المطلق — نفس المصدر من أي مجلد بيطلّع نفس البايتات.

رسايل الفخاخ (`فيض` و`فهرس بره المدى` و…) وجدول سطور صيغة عويس كانوا بيشيلوا المسار المطلق للملف، فالبناء
ما كانش بيتكرر بالبايت لو المستودع اتنقل، والصورة كانت شايلة اسم المستخدم ومجلده. دلوقتي الملف بيتسمّى نسبي
لجذره: ملف الحزمة من جذر الحزمة (`أدوات/حساب.عين`)، والمكتبة بـ`مكتبة/…`، والتراكب بـ`تراكب/…`، والاعتمادية
باسمها. والتشخيصات وقت الترجمة و`DWARF` لسه بالمسار الحقيقي (المصحّح محتاجه يلاقي الملف). الحَكَم: نفس
الحزمة في مجلدين مختلفين، مرة بمسار نسبي ومرة بمطلق، والصورتين بالبايت واحد ومن غير المجلد جوّاهم.
"""

from __future__ import annotations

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

HOSTED = {
    "ب.عين": """\
هات أدوات.حساب

دالة ابدأ() {
    حط أ: [٣]ط٦٤ = [١، ٢، ٣]
    حط ي: مقاس = حساب.فهرس()
    اطبع("{أ[ي]} {حساب.زود(ي زي ط٨)}")
}
""",
    "أدوات/حساب.عين": """\
عام دالة فهرس(): مقاس {
    رجّع ١
}

عام دالة زود(ن: ط٨): ط٨ {
    رجّع ن + ٢٥٠
}
""",
}

OWAIS = {
    "ب.عين": """\
هات أدوات.حساب

@تصدير @اسم("_start")
دالة ابدأ() {
    حط أ: [٣]ط٦٤ = [١، ٢، ٣]
    أ[حساب.فهرس()] = ٧
}
""",
    "أدوات/حساب.عين": HOSTED["أدوات/حساب.عين"],
}

FORMS = {
    "مضيف": (HOSTED, []),
    "عويس": (OWAIS, ["--هدف", "arm64", "--من_غير_نظام", "--صيغة", "عويس", "--أساس_الصورة", "0x80000000"]),
}


class ReproduciblePaths(unittest.TestCase):
    _tmp: "tempfile.TemporaryDirectory[str] | None" = None
    _exe = ""

    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-repro-", ignore_cleanup_errors=True)
        cls._exe = os.path.join(cls._tmp.name, "عين")
        ok, text = stage0_build(ENTRY, cls._exe)
        if not ok:
            raise AssertionError("المترجم مش بيتبني:\n%s" % text[:3000])

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()

    def build_in(self, where: str, files: "dict[str, str]", flags: "list[str]", absolute: bool) -> bytes:
        assert self._tmp
        package = os.path.join(self._tmp.name, where, "مشروع")
        for name, text in files.items():
            path = os.path.join(package, name)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(text)
        with open(os.path.join(package, "عين.حزمة"), "w", encoding="utf-8") as handle:
            handle.write('الاسم = "مشروع"\n')
        entry = os.path.join(package, "ب.عين") if absolute else "ب.عين"
        out = os.path.join(package, "ناتج", "ب")      # نفس اسم الناتج: توقيع ماك بياخد اسمه منه
        os.makedirs(os.path.dirname(out), exist_ok=True)
        done = subprocess.run([self._exe, "ابني", entry, "--مكتبة", LIBRARY, "--من_غير_مخزن", *flags, "--ناتج", out],
                              cwd=package, capture_output=True, timeout=300)
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace")[-3000:])
        with open(out, "rb") as handle:
            return handle.read()

    def test_same_bytes_from_any_directory(self) -> None:
        assert self._tmp
        for tag, (files, flags) in FORMS.items():
            with self.subTest(tag):
                first = self.build_in("أ_" + tag, files, flags, absolute=False)
                second = self.build_in(os.path.join("ب_" + tag, "مكان", "تاني"), files, flags, absolute=True)
                self.assertFalse(self._tmp.name.encode("utf-8") in first, "المجلد جوّه الصورة")
                self.assertTrue("أدوات/حساب.عين".encode("utf-8") in first, "اسم الملف النسبي مش في الصورة")
                self.assertTrue(first == second, "نفس المصدر من مجلدين طلّع بايتات مختلفة")


if __name__ == "__main__":
    unittest.main()
