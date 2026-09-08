"""Package-root discovery (Part 4 §18) -- the ``عين.حزمة`` manifest.

Regression test for the stage-0 gap found while writing the stage-1 compiler:
``load_modules`` and the driver used to take the *entry file's own directory* as
the package root unconditionally, so a program in ``مترجم/اختبارات/`` could not
say ``هات رموز`` and reach ``مترجم/رموز.عين``.  Part 4 §18 says the root is the
nearest ancestor directory of the root file that contains ``عين.حزمة``, and only
failing that the root file's own directory.
"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from ain import prelude  # noqa: E402
from ain.diagnostics import DiagnosticBag  # noqa: E402
from ain.source import SourceMap  # noqa: E402

MANIFEST = "عين.حزمة"


def write(path: str, text: str) -> str:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)
    return path


class PackageRoot(unittest.TestCase):
    def test_no_manifest_uses_the_entry_directory(self) -> None:
        with tempfile.TemporaryDirectory(prefix="ain-pkg-") as base:
            entry = write(os.path.join(base, "sub", "main.عين"), "دالة ابدأ() {}\n")
            self.assertEqual(
                os.path.normcase(prelude.package_root(entry)),
                os.path.normcase(os.path.join(base, "sub")),
            )

    def test_nearest_ancestor_manifest_wins(self) -> None:
        with tempfile.TemporaryDirectory(prefix="ain-pkg-") as base:
            write(os.path.join(base, MANIFEST), "اسم = \"بره\"\n")
            write(os.path.join(base, "حزمة", MANIFEST), "اسم = \"جوه\"\n")
            entry = write(
                os.path.join(base, "حزمة", "اختبارات", "main.عين"), "دالة ابدأ() {}\n"
            )
            self.assertEqual(
                os.path.normcase(prelude.package_root(entry)),
                os.path.normcase(os.path.join(base, "حزمة")),
            )

    def test_import_resolves_from_the_package_root(self) -> None:
        """``مترجم/اختبارات/x.عين`` reaches ``مترجم/أدوات.عين`` through the manifest."""
        with tempfile.TemporaryDirectory(prefix="ain-pkg-") as base:
            pkg = os.path.join(base, "مترجم")
            write(os.path.join(pkg, MANIFEST), "اسم = \"مترجم\"\n")
            write(
                os.path.join(pkg, "أدوات.عين"),
                "عام دالة اتنين(): ص٦٤ { رجّع ٢ }\n",
            )
            entry = write(
                os.path.join(pkg, "اختبارات", "لمة.عين"),
                "هات أدوات\n\nدالة ابدأ() { اطبع(\"{أدوات.اتنين()}\") }\n",
            )
            modules, _smap, bag = prelude.load_modules(
                entry, source_map=SourceMap(), diags=DiagnosticBag(), with_prelude=False
            )
            paths = [module.path for module in modules]
            # The file is spelled «أدوات.عين» but ``هات أدوات`` folds to «ادوات»
            # (Part 2 §2.1), so the module registers under the folded key.
            self.assertIn("ادوات", paths)
            self.assertIn("اختبارات.لمة", paths)
            self.assertFalse(bag.has_errors, bag.render_all(_smap))

    def test_explicit_root_still_wins(self) -> None:
        with tempfile.TemporaryDirectory(prefix="ain-pkg-") as base:
            pkg = os.path.join(base, "مترجم")
            write(os.path.join(pkg, MANIFEST), "اسم = \"مترجم\"\n")
            entry = write(os.path.join(pkg, "اختبارات", "لمة.عين"), "دالة ابدأ() {}\n")
            modules, _smap, _bag = prelude.load_modules(
                entry,
                root=os.path.join(pkg, "اختبارات"),
                source_map=SourceMap(),
                diags=DiagnosticBag(),
                with_prelude=False,
            )
            self.assertEqual([module.path for module in modules], ["لمة"])


if __name__ == "__main__":
    unittest.main()
