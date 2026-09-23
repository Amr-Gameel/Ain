"""صلاحيات في توقيع Mach-O (ط-٢٤ عند محرر عين): `get-task-allow` عشان مصحح يقدر يمسك البرنامج على ماك.

الماك بيدّي `task_for_pid` على برنامج بس لو توقيعه فيه `com.apple.security.get-task-allow` (وDeveloper Mode مفتوح).
التوقيع ad-hoc اللي `ملف_ماخ.عين` بيكتبه كان `CodeDirectory` لوحده. دلوقتي مع `--معلومات_تصحيح` على `ماك-arm64`
بيتحط `get-task-allow`، و`--صلاحيات <ملف.plist>` بيحط أي صلاحيات — زي `codesign` بالظبط: متطلبات فاضية (الخانة ٢)،
والـXML (٥)، والـDER (٧)، وخلاصاتهم في الخانات الخاصة، ومن غير «linker-signed». الحَكَم أدوات آبل:

1. `codesign -d --entitlements -` بيقرا الصلاحيات، و`codesign --verify --strict` بيقبل التوقيع، والكيرنل بيشغّل البرنامج.
2. **الـDER بالبايت زي `codesign`**: نفس الـplist بيتوقّع بـ`codesign` على نسخة، وجسم خانة ٧ بيتقارن.
3. من غير الخيارين التوقيع زي ما كان (من غير صلاحيات).
"""

from __future__ import annotations

import os
import re
import shutil
import struct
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
PROGRAM = "دالة ابدأ() {\n    اطبع(\"أهلا\")\n}\n"
CUSTOM = """<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
	<key>com.apple.security.get-task-allow</key>
	<true/>
	<key>com.apple.security.cs.disable-library-validation</key>
	<false/>
	<key>com.apple.application-identifier</key>
	<string>عين.تجربة</string>
</dict>
</plist>
"""


def blobs(image: str) -> "dict[int, bytes]":
    """خانات الـSuperBlob (رقم الخانة ← الكتلة كلها) من `LC_CODE_SIGNATURE`."""
    data = open(image, "rb").read()
    ncmds = struct.unpack_from("<I", data, 16)[0]
    off = 32
    where = None
    for _ in range(ncmds):
        cmd, size = struct.unpack_from("<II", data, off)
        if cmd == 0x1D:
            where = struct.unpack_from("<II", data, off + 8)
        off += size
    assert where, "مفيش LC_CODE_SIGNATURE"
    sig = data[where[0]:where[0] + where[1]]
    count = struct.unpack_from(">I", sig, 8)[0]
    found = {}
    for i in range(count):
        slot, boff = struct.unpack_from(">II", sig, 12 + 8 * i)
        length = struct.unpack_from(">I", sig, boff + 4)[0]
        found[slot] = sig[boff:boff + length]
    return found


@unittest.skipUnless(sys.platform == "darwin" and shutil.which("codesign"), "ماك بس")
class Entitlements(unittest.TestCase):
    _tmp: "tempfile.TemporaryDirectory[str] | None" = None

    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-entitlements-", ignore_cleanup_errors=True)
        d = cls._tmp.name
        cls.native = os.path.join(d, "عين")
        ok, text = stage0_build(ENTRY, cls.native)
        if not ok:
            raise AssertionError("المترجم مش بيتبني:\n%s" % text[:4000])
        with open(os.path.join(d, "t.عين"), "w", encoding="utf-8", newline="\n") as handle:
            handle.write(PROGRAM)
        with open(os.path.join(d, "صلاحيات.plist"), "w", encoding="utf-8", newline="\n") as handle:
            handle.write(CUSTOM)
        for folder, extra in (("debug", ["--معلومات_تصحيح"]), ("custom", ["--صلاحيات", "صلاحيات.plist"]),
                              ("bare", [])):
            os.makedirs(os.path.join(d, folder))
            done = subprocess.run([cls.native, "ابني", "t.عين", "--مكتبة", LIBRARY, "--هدف", "ماك-arm64",
                                   "--من_غير_مخزن", *extra, "--ناتج", os.path.join(folder, "t")],
                                  capture_output=True, timeout=600, cwd=d)
            if done.returncode != 0:
                raise AssertionError(done.stderr.decode("utf-8", "replace")[-3000:])

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()

    def path(self, *names: str) -> str:
        assert self._tmp
        return os.path.join(self._tmp.name, *names)

    def codesign(self, *args: str) -> "tuple[int, str]":
        done = subprocess.run(["codesign", *args], capture_output=True, timeout=60)
        return done.returncode, (done.stdout + done.stderr).decode("utf-8", "replace")

    def test_debug_build_allows_get_task_and_runs(self) -> None:
        rc, text = self.codesign("-d", "--entitlements", "-", self.path("debug", "t"))
        self.assertEqual(rc, 0, text)
        self.assertRegex(text, r"\[Key\] com\.apple\.security\.get-task-allow\s+\[Value\]\s+\[Bool\] true", text)
        rc, text = self.codesign("--verify", "--strict", "-v", self.path("debug", "t"))
        self.assertEqual(rc, 0, text)
        done = subprocess.run([self.path("debug", "t")], capture_output=True, timeout=60)
        self.assertEqual((done.returncode, done.stdout.decode("utf-8")), (0, "أهلا\n"))

    def test_custom_plist_matches_codesign_byte_for_byte(self) -> None:
        rc, text = self.codesign("--verify", "--strict", "-v", self.path("custom", "t"))
        self.assertEqual(rc, 0, text)
        rc, text = self.codesign("-d", "--entitlements", "-", self.path("custom", "t"))
        self.assertIn("عين.تجربة", text)
        self.assertIn("disable-library-validation", text)
        # نفس الـplist بـcodesign على نسخة: الـXML والـDER بالبايت.
        ref = self.path("custom", "ref")
        shutil.copy(self.path("bare", "t"), ref)
        rc, text = self.codesign("-s", "-", "-f", "--entitlements", self.path("صلاحيات.plist"), ref)
        self.assertEqual(rc, 0, text)
        ours, theirs = blobs(self.path("custom", "t")), blobs(ref)
        self.assertEqual(ours[5], theirs[5])
        self.assertEqual(ours[7].hex(), theirs[7].hex())
        self.assertEqual(ours[2], theirs[2])
        done = subprocess.run([self.path("custom", "t")], capture_output=True, timeout=60)
        self.assertEqual(done.returncode, 0)

    def test_without_the_flags_there_are_no_entitlements(self) -> None:
        found = blobs(self.path("bare", "t"))
        self.assertEqual(sorted(found), [0])
        rc, text = self.codesign("--verify", "--strict", "-v", self.path("bare", "t"))
        self.assertEqual(rc, 0, text)
        rc, text = self.codesign("-d", "-v", self.path("bare", "t"))
        self.assertRegex(text, r"flags=0x20002\(adhoc,linker-signed\)", text)


if __name__ == "__main__":
    unittest.main()
