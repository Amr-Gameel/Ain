"""M10-B -- ``عين وثّق``: Markdown from ``//!`` and ``///`` comments.

One package with two modules, checked against the exact expected page: the module text, public items
in source order with the signature as written (no body, attributes kept, continuation lines dedented),
the ``///`` lines under it, private items and private fields left out, methods of ``طبّق على X`` as
``X.name``, and the heading using the spelling from the source (``١٦``, not the normalized ``16``).
Library modules are not documented unless the entry file is itself a library module.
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

from test_spec_samples import stage0_build  # noqa: E402

ENTRY = os.path.join(PROJECT, "مترجم", "عين.عين")
LIBRARY = os.path.join(PROJECT, "مكتبة")

MAIN = """\
//! تطبيق: مثال للتوثيق.
//!
//! السطر التالت.

هات أدوات

/// نقطة البداية.
دالة ابدأ() {
    اطبع("{أدوات.ضعف(٢)}")
}
"""

TOOLS = """\
‏//! أدوات: حاجات صغيرة.

/// الحد الأعلى.
عام ثابت حد_١٦: ص٦٤ = ١٦

/// بيضاعف.
///
/// والسطر ده بعد سطر فاضي جوه التعليق.
@ضمّن
عام دالة ضعف(ن: ص٦٤): ص٦٤ = ن * ٢

// تعليق عادي مش توثيق.
عام دالة طويلة(أ: ص٦٤،
        ب: ص٦٤): ص٦٤ {
    رجّع أ + ب
}

/// خاصة، مش هتبان.
دالة سر(): ص٦٤ = ٧

/// نقطة.
عام نوع نقطة {
    /// الأفقي.
    عام س: ص٦٤
    مخفي: ص٦٤
}

طبّق على نقطة {
    /// من الأصل.
    عام دالة جديدة(): نقطة = نقطة { س: ٠، مخفي: ٠ }
    دالة داخلية(ده): ص٦٤ = ده.مخفي
}
"""

EXPECTED = """\
# التوثيق

- `تطبيق` — تطبيق: مثال للتوثيق.
- `ادوات` — أدوات: حاجات صغيرة.

---

## `تطبيق`

تطبيق: مثال للتوثيق.

السطر التالت.

---

## `ادوات`

أدوات: حاجات صغيرة.

### ثابت `حد_١٦`

```عين
عام ثابت حد_١٦: ص٦٤ = ١٦
```

الحد الأعلى.

### دالة `ضعف`

```عين
@ضمّن
عام دالة ضعف(ن: ص٦٤): ص٦٤
```

بيضاعف.

والسطر ده بعد سطر فاضي جوه التعليق.

### دالة `طويلة`

```عين
عام دالة طويلة(أ: ص٦٤،
    ب: ص٦٤): ص٦٤
```

### نوع `نقطة`

```عين
عام نوع نقطة {
    /// الأفقي.
    عام س: ص٦٤
    // … وحقول خاصة
}
```

نقطة.

### دالة `نقطة.جديدة`

```عين
عام دالة جديدة(): نقطة
```

من الأصل.

"""


class Docs(unittest.TestCase):
    _tmp: "tempfile.TemporaryDirectory[str] | None" = None
    _exe: "str | None" = None

    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-docs-", ignore_cleanup_errors=True)
        cls._exe = os.environ.get("AIN") or os.path.join(cls._tmp.name, "عين١.exe")
        if not os.environ.get("AIN"):
            ok, text = stage0_build(ENTRY, cls._exe)
            if not ok:
                raise AssertionError("المترجم مش بيتبني بالمرحلة صفر:\n%s" % text[:4000])

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()

    def test_page(self) -> None:
        assert self._tmp and self._exe
        pkg = os.path.join(self._tmp.name, "تطبيق")
        os.makedirs(pkg, exist_ok=True)
        for name, text in (("عين.حزمة", 'الاسم = "تطبيق"\n'), ("تطبيق.عين", MAIN), ("أدوات.عين", TOOLS)):
            with open(os.path.join(pkg, name), "w", encoding="utf-8", newline="\n") as handle:
                handle.write(text)
        out = os.path.join(self._tmp.name, "توثيق.md")
        done = subprocess.run([self._exe, "وثّق", os.path.join(pkg, "تطبيق.عين"), "--مكتبة", LIBRARY,
                               "--ناتج", out], capture_output=True, timeout=300)
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace"))
        with open(out, encoding="utf-8") as handle:
            page = handle.read()
        self.maxDiff = None
        self.assertEqual(page, EXPECTED)

    def test_library_entry_documents_the_library(self) -> None:
        assert self._exe
        done = subprocess.run([self._exe, "وثّق", os.path.join(LIBRARY, "قايمة.عين"), "--مكتبة", LIBRARY],
                              capture_output=True, timeout=300)
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace"))
        page = done.stdout.decode("utf-8")
        self.assertIn("\n## `قايمة`\n", page)
        self.assertIn("### دالة `قايمة.ضيف`", page)
        self.assertIn("\n## `نص`\n", page)


if __name__ == "__main__":
    unittest.main()
