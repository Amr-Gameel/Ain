"""جرد القيم الحرفية ٨/١٦/٦٤ في كود المترجم والمكتبة (خطة-اللوحات.md W-1 ب).

    python3 bootstrap/tests/literal_inventory.py            # يطبع الجدول (صفوف السجل)
    python3 bootstrap/tests/literal_inventory.py --check     # يقارن بالسجل `مترجم/سجل-جرد-القيم-الحرفية.md`

كل ظهور للأعداد ٨ و١٦ و٦٤ **في الكود** (مش في تعليق ولا جوه نص) في الملفات اللي تحت بياخد صف: الملف، والقيمة،
والسطر من غير مسافات الأطراف، والحُكم. الحُكم الأولي بقواعد الشكل اللي تحت، والمواضع اللي ليها علاقة بعرض الكلمة
اتراجعت بالإيد واحد واحد (`OVERRIDES`). السجل بيتقارن بالنص مش برقم السطر، فتحريك الكود ما بيكسرهوش؛ اللي بيكسره
ظهور جديد — وده المقصود: اللي يزوّد `٨` يقول هي إيه.
"""

from __future__ import annotations

import collections
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT = os.path.dirname(os.path.dirname(HERE))
REGISTER = os.path.join(PROJECT, "مترجم", "سجل-جرد-القيم-الحرفية.md")

FILES = [
    "مترجم/أنواع.عين", "مترجم/بناء_تمثيل.عين", "مترجم/مدقق.عين", "مترجم/برنامج.عين", "مترجم/دوارف.عين",
    "مترجم/خلفية/سي.عين", "مترجم/تمثيل.عين", "مترجم/بناء_منخفض.عين", "مترجم/خفض_العرض.عين",
    "مترجم/مساعدات_منخفض.عين",
    "مكتبة/ترميز.عين", "مكتبة/خيوط.عين", "مكتبة/ذاكرة.عين", "مكتبة/ذرّيات.عين", "مكتبة/رياضيات.عين",
    "مكتبة/صفات.عين", "مكتبة/عتاد.عين", "مكتبة/عشري_برمجي.عين", "مكتبة/قاموس.عين", "مكتبة/قايمة.عين",
    "مكتبة/لوحة.عين", "مكتبة/معدن.عين", "مكتبة/ملك.عين", "مكتبة/نص.عين", "مكتبة/نظام.عين", "مكتبة/نواة.عين",
    "مكتبة/هدف.عين", "مكتبة/وقت.عين", "مكتبة/نظام/معدن.عين",
]

DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")
NUMBER = re.compile(r"(?<![\w٠-٩.])(?:[٠-٩]+|[0-9]+)(?![\w٠-٩])")

#: الأحكام.
CONVERTED = "كلمة"        # بيقرا عرض الكلمة من الوصف، أو فرع صريح على العرضين
ABI64 = "٦٤-بس"           # اصطلاح أو تخطيط خاص بصف ٦٤ بت، والطريق ده متبوّب عن صفوف ٣٢ بت
BITS = "عرض-ثابت"         # عرض نوع بعينه أو قيمة ٦٤ بت (ط٦٤، بتات، زحف، قناع) — مش حجم كلمة
ALIGN = "محاذاة"          # محاذاة ١٦ أو ٨ ثابتة على كل الصفوف
COUNT = "عدّ"             # عدّاد أو حد أو سعة أو أساس عددي أو حجم مخزن مؤقت
ENUM = "رقم"              # قيمة ثابت تعداد (رقم شكل، رقم حل…)

RULES = [
    (ALIGN, re.compile(r"\+ ١٥\) / ١٦|/ ١٦ \* ١٦|حاذي|محاذاة|_Alignas")),
    (COUNT, re.compile(r"الأساس|أساس|عمق|سعة|أقصى|أصغر|عدد_|حد_|السعة|\[(٨|١٦|٦٤)\]|؛ (٨|١٦|٦٤)\]|خانة_جديدة\(")),
    (ENUM, re.compile(r"^(عام )?ثابت [^:]+: (ص٣٢|مقاس) = (٨|١٦|٦٤)$")),
    (BITS, re.compile(r"بتات|البتات|ق_ص٦٤|ط٦٤|ص٦٤|ع٦٤|>>|<<|0xFF|٢٥٥|عرض|صحيح_جاهز|عشري_جاهز")),
]

#: مراجعة بالإيد: (آخر الملف، جزء من السطر) ← (الحُكم، الملحوظة).
OVERRIDES = [
    ("أنواع.عين", "رجّع جدول_بعرض(مخ، ٨)", (CONVERTED, "الباني الافتراضي ٦٤ بت؛ السواق بينادي `جدول_بعرض` بعرض الوصف")),
    ("أنواع.عين", "ده.عرض_المؤشر * ٨", (CONVERTED, "بتات `مقاس`/`فرق` من عرض المؤشر")),
    ("أنواع.عين", "رجّع ده.حجم(ن) > ١٦", (ABI64, "`بيتمرر_بمؤشر` قاعدة AAPCS64؛ الخلفيات ٣٢ بت ليها `خطط` بتاعتها (> ٨)")),
    ("أنواع.عين", "رجّع ٦٤", (BITS, "`بتات_النوع` لغير الصحيح؛ `مقاس`/`فرق` صحيح ببتات الكلمة فبيعدّوا قبله — اتشغّل: «{م:x}» على أرم٣٢/ريسك٣٢")),
    ("أنواع.عين", "لو ش == ش_منطقي { رجّع ٨ }", (BITS, "بتات المنطقي")),
    ("أنواع.عين", "الطول > ٨ { رجّع جمع_عشري", (COUNT, "حد عدّ أعضاء HFA")),
    ("أنواع.عين", "لو مجموع > ٨ { رجّع جمع_عشري", (COUNT, "حد عدّ أعضاء HFA")),
    ("أنواع.عين", "البتات / ٨) زي مقاس", (BITS, "بايتات نوع من بتاته")),
    ("دوارف.عين", "عام حجم_العنوان: مقاس = ٨", (CONVERTED, "افتراضي؛ السواق بيحط ٤ لصفوف ٣٢ بت (DWARF32 في test_dwarf32)")),
    ("دوارف.عين", "لو م.حجم_العنوان == ٤ { ٤ } والا { ٨ }", (CONVERTED, "فرع صريح على العرضين")),
    ("دوارف.عين", "طول ما ي < ٨ {", (BITS, "كاتب قيمة ٦٤ بت")),
    ("بناء_منخفض.عين", "لو ج.حجم(ن) ≠ ١٦ { رجّع ٠ }", (ABI64, "شريحة/نص كلمتين ٦٤ بت في رجيسترين: `كلمات_التجميعات` بتشغّلها خلفيات ٦٤ بت بس")),
    ("بناء_منخفض.عين", "لو حجمها > ١٦ { كلمات += ١ }", (ABI64, "نفس طريق `كلمات_التجميعات`")),
    ("بناء_منخفض.عين", "حط حد: مقاس = ٨", (ABI64, "عدد رجيسترات arm64 (x0–x7)")),
    ("بناء_منخفض.عين", "عرض_المؤشر == ٨ { رجّع منخفض.ق_ص٦٤ }", (CONVERTED, "صنف الكلمة من عرض المؤشر")),
    ("بناء_منخفض.عين", "لو ده.عرض(ن) == ٨ { رجّع منخفض.ق_ص٦٤ }", (BITS, "صنف القيمة من حجم نوعها")),
    ("بناء_منخفض.عين", "ده.خزّن(منخفض.ق_ص٦٤، عنوانها، ٠، ٨، ر)", (ABI64, "تخزين كلمتين الوسيط: طريق `كلمات_التجميعات`")),
    ("بناء_منخفض.عين", "ده.خزّن(منخفض.ق_ص٦٤، عنوانها، ٨، ٨، كلمة_تانية[ك])", (ABI64, "طريق `كلمات_التجميعات`")),
    ("بناء_منخفض.عين", "قيم.ضيف(ده.حمّل(منخفض.ق_ص٦٤، ر، ٠، ٨، غلط))", (ABI64, "طريق `كلمات_التجميعات`")),
    ("بناء_منخفض.عين", "قيم.ضيف(ده.حمّل(منخفض.ق_ص٦٤، ر، ٨، ٨، غلط))", (ABI64, "طريق `كلمات_التجميعات`")),
    ("بناء_منخفض.عين", "خلي كلمات = (بايتات + ٧) / ٨", (BITS, "وحدات الحشو كلمات ٦٤ بت ثابتة في عقد مساعد الحشو")),
    ("بناء_منخفض.عين", "طول ما ب < ٨ {", (BITS, "بايتات كلمة حشو ٦٤ بت")),
    ("بناء_منخفض.عين", "حط عرضه: مقاس = ٨", (BITS, "عرض قيمة الهاش ٦٤ بت")),
    ("مساعدات_منخفض.عين", "لو ده.عريض { ٨ } والا { ٤ }", (CONVERTED, "فرع صريح على العرضين")),
    ("مساعدات_منخفض.عين", "لو ك.عريض { ٨ } والا { ٤ }", (CONVERTED, "فرع صريح على العرضين")),
    ("مدقق.عين", "رجيسترات_س٦٤", (ENUM, "أرقام رجيسترات x64")),
    ("مدقق.عين", "علم = ٨", (ENUM, "علم رمز")),
    ("سي.عين", "حجم += ١٦", (COUNT, "هامش مخزن تنسيق العشري")),
    ("سي.عين", "(بياناتها + ١٦)", (ABI64, "راس كتلة الخيط كلمتين ٦٤ بت (TLS متغيّر ١ بتاع arm64)؛ صفوف سي ٣٢ بت من غير خيوط")),
    ("سي.عين", "(١٦ + وص.متجهات)", (COUNT, "١٦ متجه نواة Cortex-M قبل متجهات اللوحة")),
    ("سي.عين", "حط ي: مقاس = ١٦", (COUNT, "خانات رقم ستّاشري")),
    ("سي.عين", "حط أول: مقاس = ٨", (COUNT, "خانات رقم ستّاشري")),
    ("خفض_العرض.عين", "ده.ثابت_(٦٤، ٠)", (BITS, "مكمّل زحف ٦٤ بت على زوج كلمتين")),
    ("مكتبة/معدن.عين", "", (ABI64, "راس كتلة الخيط ١٦ بايت (TLS متغيّر ١ بتاع arm64)؛ على `ريسك٣٢` كتلة الخيط بتاعة الصورة من غير راس و`tp` بيشاور عليها، ومدمجات الكتلة دي مرفوضة هناك، فالكود ده ما بيتوصلش على ٣٢ بت")),
    ("خيوط.عين", "", (ALIGN, "")),
    ("نص.عين", "/ ٨ }", (BITS, "بتات لبايتات؛ المسح بكلمة `مقاس` والحجم `@حجم(مقاس)`")),
    ("نظام.عين", "أصغر_فئة", (COUNT, "أصغر فئة حجم في المخصص: ١٦ بايت على كل الصفوف (عقدة فاضية = مؤشر واحد)")),
]


def code_part(line: str) -> str:
    out, i, in_text = [], 0, False
    while i < len(line):
        c = line[i]
        if in_text:
            if c == "\\":
                i += 2
                continue
            if c == '"':
                in_text = False
            i += 1
            continue
        if c == '"':
            in_text = True
            i += 1
            continue
        if line.startswith("//", i):
            break
        out.append(c)
        i += 1
    return "".join(out).strip().replace("‏", "")


def verdict(path: str, code: str) -> "tuple[str, str]":
    for suffix, part, result in OVERRIDES:
        if path.endswith(suffix) and part in code:
            if suffix == "خيوط.عين" and not RULES[0][1].search(code) and "١٦)" not in code:
                continue
            return result
    for name, rule in RULES:
        if rule.search(code):
            return name, ""
    return COUNT, ""


def rows() -> "list[tuple[str, int, str, str, str]]":
    found = []
    for rel in FILES:
        with open(os.path.join(PROJECT, *rel.split("/")), encoding="utf-8") as handle:
            for line in handle:
                code = code_part(line)
                for match in NUMBER.finditer(code):
                    value = int(match.group().translate(DIGITS))
                    if value in (8, 16, 64):
                        kind, note = verdict(rel, code)
                        found.append((rel, value, code, kind, note))
    return found


def render(found) -> str:
    lines = ["| الملف | القيمة | السطر | الحُكم | ملحوظة |", "|---|---|---|---|---|"]
    for rel, value, code, kind, note in found:
        lines.append("| %s | %d | `%s` | %s | %s |" % (rel, value, code.replace("|", "¦").replace("`", "'"), kind, note))
    return "\n".join(lines)


def registered() -> "collections.Counter[tuple[str, int, str]]":
    seen: "collections.Counter[tuple[str, int, str]]" = collections.Counter()
    with open(REGISTER, encoding="utf-8") as handle:
        for line in handle:
            cells = [c.strip() for c in line.split("|")]
            if len(cells) >= 6 and cells[2] in ("8", "16", "64"):
                seen[(cells[1], int(cells[2]), cells[3].strip("`"))] += 1
    return seen


def unregistered() -> "list[tuple[str, int, str]]":
    have = registered()
    missing = []
    for rel, value, code, _, _ in rows():
        key = (rel, value, code.replace("|", "¦").replace("`", "'"))
        if have[key] > 0:
            have[key] -= 1
        else:
            missing.append((rel, value, code))
    return missing


def main() -> int:
    if "--check" in sys.argv:
        missing = unregistered()
        for rel, value, code in missing:
            print("مش في السجل: %s: %d: %s" % (rel, value, code))
        return 1 if missing else 0
    if "--summary" in sys.argv:
        table = collections.Counter((rel, kind) for rel, _, _, kind, _ in rows())
        kinds = [CONVERTED, ABI64, BITS, ALIGN, COUNT, ENUM]
        print("| الملف | " + " | ".join(kinds) + " | المجموع |")
        print("|---|" + "---|" * (len(kinds) + 1))
        for rel in FILES:
            counts = [table[(rel, k)] for k in kinds]
            if sum(counts):
                print("| %s | %s | %d |" % (rel, " | ".join(str(c) for c in counts), sum(counts)))
        totals = [sum(table[(rel, k)] for rel in FILES) for k in kinds]
        print("| **المجموع** | %s | %d |" % (" | ".join(str(c) for c in totals), sum(totals)))
        return 0
    print(render(rows()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
