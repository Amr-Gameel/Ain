"""شغّل حزمة اختبار بمترجم جاهز (`AIN`) بدل ما تبني المرحلة ١ من المرحلة صفر.

Defender بيحجز صور المرحلة صفر أحيانا (إنذار كاذب)، والحزم دي بتبني مترجمها في `setUpClass` بـ`stage0_build`.
الملف ده بيبدّل `stage0_build` بنسخة من `$AIN` — نفس المترجم اللي البوابة جمّدته.

الاختبارات اللي بتسأل المرحلة صفر نفسها («لسه بترفض كذا»، «الصورة زي المرحلة صفر») مالهاش معنى هنا — `stage0_build`
بقت نسخة من مترجم المرحلة ١ — فبتتشال من الحزمة (أي اختبار اسمه فيه `stage0` أو `stage_zero`)، وعددها بيتطبع.

    AIN=مترجم.exe py -3.14 bootstrap/tests/gate/بمترجم_جاهز.py test_spec_samples [اسم_اختبار …]
"""

import importlib
import os
import shutil
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
TESTS = os.path.dirname(HERE)
sys.path.insert(0, TESTS)
sys.path.insert(0, os.path.dirname(TESTS))

import test_spec_samples  # noqa: E402


def copy_ain(entry, out):
    shutil.copyfile(os.environ["AIN"], out)
    return True, ""


def about_stage0(test_id: str) -> bool:
    lowered = test_id.lower()
    return "stage0" in lowered or "stage_zero" in lowered


def flatten(suite):
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            yield from flatten(item)
        else:
            yield item


test_spec_samples.stage0_build = copy_ain
module = importlib.import_module(sys.argv[1])
module.stage0_build = copy_ain
loader = unittest.TestLoader()
if len(sys.argv) > 2:
    loaded = loader.loadTestsFromNames(sys.argv[2:], module)
else:
    loaded = loader.loadTestsFromModule(module)
kept = unittest.TestSuite()
dropped = 0
for test in flatten(loaded):
    if about_stage0(test.id()):
        dropped += 1
    else:
        kept.addTest(test)
if dropped:
    print(f"[بمترجم_جاهز] اتشال {dropped} اختبار بيسأل المرحلة صفر نفسها", flush=True)
result = unittest.TextTestRunner(verbosity=1).run(kept)
sys.exit(0 if result.wasSuccessful() else 1)
