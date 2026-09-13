"""سطور الرفض بالهدف في خرج البناء.

الرفض بالاسم ليه شكلين. شبكة الأمان في الخلفية بتقول ``x64: …`` أو ``سي: …`` أو
``لينكس: …``. والمدقق، من M11 W-5 (``مترجم/خطة-الهدف.md``، R-2)، بيرفض وقت الفحص
بسطر آخره اسم الهدف: ``«@تجميع» مش متاحة على الهدف ده (x64): السبب``، أو
``… ومفيش استيراد في الصورة الثابتة (لينكس-x64)``.

السطر لازم يطابق **الشكل** مش نص جزئي: مسخّر سي عدّ مرة ١١ كراش في المولّد رفض لأن
اسم الملف ``سي.عين`` كان فيه «سي». فشكل المدقق بيتطابق بـ«خطأ:» واسم الهدف بين قوسين
في آخر الرسالة أو قبل «:» السبب بالظبط.
"""

from __future__ import annotations

import re


def refusal_reasons(stderr: str, prefix: str, target: str) -> "list[str]":
    """سبب كل سطر رفض في ``stderr``: شكل الخلفية ``<prefix> سبب``، أو شكل المدقق لـ``target``."""
    checker = re.compile(r": خطأ: (.*) \(%s\)(?:: (.*))?$" % re.escape(target))
    reasons: "list[str]" = []
    for line in stderr.splitlines():
        found = checker.search(line)
        if found:
            reasons.append((found.group(2) or found.group(1)).strip())
        elif prefix in line:
            reasons.append(line.split(prefix, 1)[1].strip())
    return reasons
