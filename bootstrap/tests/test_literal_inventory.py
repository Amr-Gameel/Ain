"""The 32-bit literal inventory stays registered (``مترجم/سجل-جرد-القيم-الحرفية.md``, plan W-1 ب).

Byte-identical arm64/x64 images cannot see a forgotten word-size ``٨``: it builds the same 64-bit bytes.
So every ``٨``/``١٦``/``٦٤`` in the code of the files that compute sizes and layouts has a row in the
register saying what it is.  The comparison is by the text of the line, not its number -- moving code
does not fail this; a *new* literal does, until whoever added it says whether it is a word size.

    python3 bootstrap/tests/literal_inventory.py          # the table as it would be now
"""

from __future__ import annotations

import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import literal_inventory  # noqa: E402


class LiteralInventory(unittest.TestCase):
    def test_every_literal_is_registered(self) -> None:
        missing = literal_inventory.unregistered()
        self.assertEqual(missing, [], "قيم حرفية ٨/١٦/٦٤ مش في السجل — راجعها وسجّلها:\n" + "\n".join(
            "  %s: %d: %s" % row for row in missing))

    def test_nothing_is_left_unjudged(self) -> None:
        kinds = {literal_inventory.CONVERTED, literal_inventory.ABI64, literal_inventory.BITS,
                 literal_inventory.ALIGN, literal_inventory.COUNT, literal_inventory.ENUM}
        rows = literal_inventory.rows()
        self.assertGreater(len(rows), 150)
        self.assertEqual({kind for _, _, _, kind, _ in rows} - kinds, set())
        # كل صف «٦٤-بس» أو «كلمة» لازم يقول ليه: دول اللي الجرد معمول عشانهم.
        for rel, value, code, kind, note in rows:
            if kind in (literal_inventory.CONVERTED, literal_inventory.ABI64):
                self.assertTrue(note, "%s: %d: %s" % (rel, value, code))

    def test_the_scanner_sees_a_new_literal(self) -> None:
        """The oracle: a line the register has never seen is reported, a comment and a string are not."""
        self.assertEqual(literal_inventory.code_part('    خلي س = ص * ٨ // مش ١٦'), "خلي س = ص * ٨")
        self.assertEqual(literal_inventory.code_part('    اطبع("٦٤ بت") ؛ ن += ١'), "اطبع() ؛ ن += ١")
        have = literal_inventory.registered()
        self.assertNotIn(("مترجم/أنواع.عين", 8, "خلي حجم_جديد = عدد * ٨"), have)


if __name__ == "__main__":
    unittest.main()
