"""ق-٣٦ (عويس): ``--صيغة uefi`` — تطبيق UEFI من غير تجميع بالإيد.

الفرموير ما بيقراش غير ``PE32+`` نظامها الفرعي ١٠ (``EFI_APPLICATION``)، وبينده المدخل
``efi_main(مقبض_الصورة، جدول_النظام)`` باصطلاح المنصة. قبل الراية دي عويس كان بيبني بـ``--بدون_نظام``
وبيصلّح خانة النظام الفرعي بأداة عنده، وبياخد الوسيطين من ``x0``/``x1`` بتجميع في ``_start``.

الحَكَم هنا قارئين مستقلين:

* ``pe_inspect`` (قارئ PE مكتوب من غير ما يبص على الكاتب): النظام الفرعي ١٠، ومفيش استيراد، وفيه
  جدول تموضع — على arm64 وx64.
* **فرموير حقيقي** (edk2 تحت QEMU، لو موجودين): التطبيق بيتحط في ``EFI/BOOT`` على قسم FAT، والفرموير
  بيشغّله، والسطر اللي بيكتبه على ``ConOut`` بيطلع على السيريال. ونفس الصورة بنظام فرعي ٣ الفرموير
  بيرفضها — ده اللي بيثبت إن الحَكَم شايف الخانة.

ومعاه ``bic`` بقيمة مباشرة في ``@تجميع`` (نفس الطلب): الكلمات لازم تبقى كلمات ``and`` بالقناع المقلوب،
زي ما ``llvm-mc`` بيجمّعها.
"""

from __future__ import annotations

import os
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
BOOTSTRAP = os.path.dirname(HERE)
PROJECT = os.path.dirname(BOOTSTRAP)
for path in (BOOTSTRAP, HERE):
    if path not in sys.path:
        sys.path.insert(0, path)

import pe_inspect  # noqa: E402
from test_programs import can_run  # noqa: E402
from test_spec_samples import stage0_build  # noqa: E402

ENTRY = os.path.join(PROJECT, "مترجم", "عين.عين")
LIBRARY = os.path.join(PROJECT, "مكتبة")
BUILD_TIMEOUT = 600.0
BOOT_TIMEOUT = 90.0

EFI_APPLICATION = 10
CONSOLE = 3

#: السطر اللي التطبيق بيكتبه على ConOut (UTF-16 في المصدر).
BANNER = b"AIN UEFI"

#: ``llvm-mc -triple aarch64 -show-encoding``:
#: ``bic x9, x9, #0xfff`` = ``and x9, x9, #0xfffffffffffff000`` و``bic w3, w4, #0xff00`` = ``and w3, w4, #0xffff00ff``.
BIC_WORDS = struct.pack("<II", 0x9274CD29, 0x12105C83)

PROGRAM = """//! تطبيق UEFI صغير: بيكتب سطر على طرفية الفرموير ويرجع.

حط الصورة_دي: ط٦٤ = ٠

دالة نادي٢(د: ط٦٤، أ: ط٦٤، ب: ط٦٤): ط٦٤ {
    على مسؤوليتي { خلي ف = د زي مقاس زي دالة(ط٦٤، ط٦٤): ط٦٤ ؛ رجّع ف(أ، ب) }
}

دالة كلمة(عنوان: ط٦٤): ط٦٤ {
    على مسؤوليتي { رجّع *(عنوان زي مقاس زي *ط٦٤) }
}

/// `EFI_SYSTEM_TABLE.ConOut` عند ٦٤، و`OutputString` تاني مؤشر في البروتوكول.
@تصدير @اسم("efi_main")
دالة مدخل(صورة: ط٦٤، جدول_النظام: ط٦٤): ط٦٤ {
    الصورة_دي = صورة
    حط رسالة: [١٢]ط١٦ = [0x0041، 0x0049، 0x004E، 0x0020، 0x0055، 0x0045، 0x0046، 0x0049، 0x000D، 0x000A، ٠، ٠]
    // مقبض الصورة عمره ما بيبقى صفر: لو الوسيطين ما وصلوش، السطر ما يتكتبش.
    لو الصورة_دي == ٠ { رجّع ١ }
    خلي خرج = كلمة(جدول_النظام + ٦٤)
    حط مكانها: ط٦٤ = ٠
    على مسؤوليتي { مكانها = (&رسالة[٠] زي *ط١٦) زي مقاس زي ط٦٤ }
    _ = نادي٢(كلمة(خرج + ٨)، خرج، مكانها)
    رجّع ٠
}
"""

BIC = """@تصدير @اسم("efi_main")
دالة مدخل(صورة: ط٦٤، جدول_النظام: ط٦٤): ط٦٤ {
    _ = صورة
    _ = جدول_النظام
    على مسؤوليتي {
        @تجميع(\"\"\"
            bic x9, x9, #0xfff
            bic w3, w4, #0xff00
        \"\"\"، يبوظ: ["x9"، "x3"])
    }
    رجّع ٠
}
"""

NO_ENTRY = """@تصدير @اسم("حاجة_تانية")
دالة حاجة(): ط٦٤ { رجّع ٠ }
"""

FIRMWARE_DIRS = (
    "/opt/homebrew/share/qemu",
    "/usr/local/share/qemu",
    "/usr/share/qemu",
    "/usr/share/AAVMF",
    "/usr/share/OVMF",
)


def firmware(*names: str) -> str | None:
    for folder in FIRMWARE_DIRS:
        for name in names:
            path = os.path.join(folder, name)
            if os.path.isfile(path):
                return path
    return None


def qemu(arch: str) -> list[str] | None:
    """سطر QEMU للمعمارية دي من غير القرص، أو ``None`` لو مفيش QEMU أو فرموير."""
    if arch == "arm64":
        exe = shutil.which("qemu-system-aarch64")
        code = firmware("edk2-aarch64-code.fd", "AAVMF_CODE.fd")
        if not exe or not code:
            return None
        return [exe, "-M", "virt", "-cpu", "cortex-a57", "-m", "256", "-bios", code]
    exe = shutil.which("qemu-system-x86_64")
    code = firmware("edk2-x86_64-code.fd", "OVMF_CODE.fd", "OVMF_CODE_4M.fd")
    if not exe or not code:
        return None
    return [exe, "-M", "q35", "-m", "256", "-drive", "if=pflash,format=raw,readonly=on,file=" + code]


def set_subsystem(image: bytes, value: int) -> bytes:
    data = bytearray(image)
    pe = struct.unpack_from("<I", data, 0x3C)[0]
    struct.pack_into("<H", data, pe + 24 + 68, value)
    return bytes(data)


class Uefi(unittest.TestCase):
    _tmp: "tempfile.TemporaryDirectory[str] | None" = None
    _exe: "str | None" = None

    @classmethod
    def setUpClass(cls) -> None:
        if not can_run():
            raise unittest.SkipTest("المترجم المبني بالمرحلة صفر صورة PE لـarm64")
        cls._tmp = tempfile.TemporaryDirectory(prefix="ain-uefi-", ignore_cleanup_errors=True)
        cls._exe = os.environ.get("AIN") or os.path.join(cls._tmp.name, "عين١.exe")
        if not os.environ.get("AIN"):
            ok, text = stage0_build(ENTRY, cls._exe)
            if not ok:
                raise AssertionError("المترجم مش بيتبني بالمرحلة صفر:\n%s" % text[:4000])

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._tmp is not None:
            cls._tmp.cleanup()

    def compile(self, text: str, name: str, *flags: str) -> tuple[subprocess.CompletedProcess, str]:
        assert self._tmp and self._exe
        source = os.path.join(self._tmp.name, name + ".عين")
        with open(source, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
        out = os.path.join(self._tmp.name, name + ".efi")
        done = subprocess.run(
            [self._exe, "ابني", source, "--مكتبة", LIBRARY, "--ناتج", out, *flags],
            capture_output=True, timeout=BUILD_TIMEOUT)
        return done, out

    def build(self, text: str, name: str, target: str) -> bytes:
        done, out = self.compile(text, name, "--هدف", target, "--صيغة", "uefi")
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace"))
        with open(out, "rb") as handle:
            return handle.read()

    def check_headers(self, target: str) -> None:
        data = self.build(PROGRAM, "تطبيق_" + target, target)
        image = pe_inspect.parse_pe(data)
        self.assertEqual(image.optional.subsystem, EFI_APPLICATION)
        directories = image.optional.data_directories
        self.assertEqual(directories[1][1], 0, "تطبيق UEFI مفيهوش استيراد")
        self.assertGreater(directories[5][1], 0, "الفرموير بيحمّل الصورة في أي عنوان: لازم جدول تموضع")

    def test_arm64_image_is_an_efi_application(self) -> None:
        self.check_headers("arm64")

    def test_x64_image_is_an_efi_application(self) -> None:
        self.check_headers("x64")

    def test_refused_on_a_target_that_is_not_pe(self) -> None:
        done, _ = self.compile(PROGRAM, "ماك", "--هدف", "ماك-arm64", "--صيغة", "uefi")
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("«--صيغة uefi»", done.stderr.decode("utf-8", "replace"))

    def test_refused_without_an_entry(self) -> None:
        done, _ = self.compile(NO_ENTRY, "من_غير_مدخل", "--هدف", "arm64", "--صيغة", "uefi")
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("efi_main", (done.stderr + done.stdout).decode("utf-8", "replace"))

    def test_bic_with_an_immediate_is_and_with_the_inverted_mask(self) -> None:
        self.assertIn(BIC_WORDS, self.build(BIC, "bic", "arm64"))

    # ── فرموير حقيقي ──

    def boots(self, arch: str, image: bytes, boot_name: str) -> bool:
        assert self._tmp
        base = qemu(arch)
        if base is None:
            self.skipTest("مفيش QEMU أو فرموير edk2 للمعمارية دي")
        work = tempfile.mkdtemp(prefix="esp-", dir=self._tmp.name)
        os.makedirs(os.path.join(work, "esp", "EFI", "BOOT"))
        with open(os.path.join(work, "esp", "EFI", "BOOT", boot_name), "wb") as handle:
            handle.write(image)
        serial = os.path.join(work, "serial.txt")
        command = base + [
            "-drive", "file=fat:rw:%s,format=raw,if=none,id=d" % os.path.join(work, "esp"),
            "-device", "virtio-blk-pci,drive=d",
            "-display", "none", "-serial", "file:" + serial, "-monitor", "none", "-net", "none",
        ]
        # الخرج لملف مش لأنبوبة: QEMU ما بيخلصش لوحده، وبنقتله أول ما السطر يطلع.
        with open(os.path.join(work, "qemu.log"), "wb") as log:
            process = subprocess.Popen(command, stdout=log, stderr=log, stdin=subprocess.DEVNULL)
            seen = False
            started = time.time()
            try:
                while time.time() - started < BOOT_TIMEOUT and process.poll() is None:
                    time.sleep(0.5)
                    if os.path.exists(serial):
                        with open(serial, "rb") as handle:
                            if BANNER in handle.read():
                                seen = True
                                break
            finally:
                process.kill()
                process.wait()
        return seen

    def test_arm64_application_runs_under_firmware(self) -> None:
        self.assertTrue(self.boots("arm64", self.build(PROGRAM, "شغال_arm64", "arm64"), "BOOTAA64.EFI"))

    def test_x64_application_runs_under_firmware(self) -> None:
        self.assertTrue(self.boots("x64", self.build(PROGRAM, "شغال_x64", "x64"), "BOOTX64.EFI"))

    @unittest.skipUnless(os.environ.get("AIN_UEFI_ORACLE"), "دقيقة ونص انتظار: AIN_UEFI_ORACLE=1 عشان يتشغّل")
    def test_firmware_refuses_the_console_subsystem(self) -> None:
        image = set_subsystem(self.build(PROGRAM, "طرفية_arm64", "arm64"), CONSOLE)
        self.assertFalse(self.boots("arm64", image, "BOOTAA64.EFI"))


if __name__ == "__main__":
    unittest.main()
