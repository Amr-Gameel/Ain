<p align="center">
  <img src="docs/assets/banner.svg" alt="عين — لغة برمجة للأنظمة، بالمصري" width="100%">
</p>

<p align="center">
  <a href="https://github.com/Amr-Gameel/Ain/releases/latest"><img alt="آخر إصدار" src="https://img.shields.io/github/v/release/Amr-Gameel/Ain?label=%D8%A2%D8%AE%D8%B1%20%D8%A5%D8%B5%D8%AF%D8%A7%D8%B1&color=0ea5e9"></a>
  <a href="https://github.com/Amr-Gameel/Ain/releases/latest"><img alt="المنصات" src="https://img.shields.io/badge/%D8%A7%D9%84%D9%85%D9%86%D8%B5%D8%A7%D8%AA-%D9%84%D9%8A%D9%86%D9%83%D8%B3%20%C2%B7%20%D9%85%D8%A7%D9%83%20%C2%B7%20%D9%88%D9%8A%D9%86%D8%AF%D9%88%D8%B2-8b5cf6"></a>
  <a href="docs/دروس"><img alt="دروس" src="https://img.shields.io/badge/%D8%AF%D8%B1%D9%88%D8%B3-%D8%A7%D8%A8%D8%AF%D8%A3%20%D9%87%D9%86%D8%A7-14b8a6"></a>
</p>

<p align="center">
  <a href="#نزّلها"><b>نزّلها</b></a> ·
  <a href="docs/دروس"><b>الدروس</b></a> ·
  <a href="docs/كتاب"><b>الكتاب</b></a> ·
  <a href="docs/مرجع"><b>المرجع</b></a> ·
  <a href="#in-english"><b>English</b></a>
</p>

<div dir="rtl">

**عين** لغة برمجة للأنظمة، كلماتها مصري وبتتكتب من اليمين للشمال، وبتترجم لكود آلة أصلي على طول.
مفيش آلة افتراضية، ومفيش منضّف ذاكرة، ومفيش أدوات تانية محتاجها: المترجم بيكتب الملف التنفيذي بنفسه
لويندوز ولينكس وماك وWebAssembly ولوحات المعالجات الصغيرة.

اللغة معمولة للشغل اللي بيتعمل بـC وC++ وRust: أنوية نظم التشغيل، والمشغّلات، والأدوات السريعة،
والمترجمات. ومترجم عين نفسه مكتوب بـعين، وبيبني نفسه في ثواني.

```عين
نوع شكل {
    يا مربع(ضلع: ص٦٤)
    يا مستطيل(عرض: ص٦٤، طول: ص٦٤)
    يا مثلث(قاعدة: ص٦٤، ارتفاع: ص٦٤)
}

دالة مساحة(ش: شكل): ص٦٤ = شوف ش {
    مربع(ض) يبقى ض * ض
    مستطيل(ع، ط) يبقى ع * ط
    مثلث(ق، ر) يبقى ق * ر / ٢
}

دالة ابدأ() {
    خلي أشكال = [شكل.مربع(٤)، شكل.مستطيل(٣، ٥)، شكل.مثلث(٦، ٤)]
    حط الكل = ٠
    لكل ش في أشكال {
        الكل += مساحة(ش)
    }
    اطبع("المساحة كلها {الكل}")      // المساحة كلها 43
}
```

## ليه عين؟

<table>
<tr>
<td width="50%" valign="top">

### 🗣️ بلغتك
الكلمات مصري زي ما بتتقال: `لو` و`والا` و`طول ما` و`لكل` و`رجّع`. والأسامي عربي، والأرقام عربي أو
لاتيني، ورسايل المترجم بتكلمك بالمصري وبتشاور على المكان بالظبط.

</td>
<td width="50%" valign="top">

### ⚡ أصلي وسريع
كود آلة مباشر لـarm64 وx64 وRISC-V وARM، من غير آلة افتراضية ولا منضّف ذاكرة. برنامج «أهلا» على
لينكس ١٨ كيلوبايت، وصورته ثابتة بتشتغل على أي توزيعة.

</td>
</tr>
<tr>
<td valign="top">

### 🌍 مترجم واحد، كل المنصات
`--هدف لينكس-x64` أو `x64` (ويندوز) أو `ماك-arm64` أو `واسم٣٢`، من أي جهاز. المترجم بيرمّز
التعليمات وبيكتب الملف بنفسه: مفيش رابط ولا مجمّع ولا SDK تنزّله.

</td>
<td valign="top">

### 🛡️ أمان من غير تمن
الأغلاط قيم بتتشاف في التوقيع (`نص والا مشكلة_ملف`)، والمطابقة لازم تغطي كل الحالات، والمترجم
بيرفض سباقات البيانات بين الخيوط. والكود الخطر محصور في `على مسؤوليتي { … }`.

</td>
</tr>
<tr>
<td valign="top">

### 🔩 لحد المعدن
`--لوحة lm3s6965evb` بتطلّع صورة كاملة جاهزة للحرق، و`@نداء(مقاطعة)` و`@تجميع` للأنوية، و`عين اربط`
بيحوّل ملف SVD بتاع الشريحة لكود.

</td>
<td valign="top">

### 🧰 كل الأدوات جوّه
`شغّل` و`ابني` و`اختبر` و`نسّق` و`وثّق` و`افحص`، ومدير حزم (غيط)، وإضافة لـVS Code. أمر واحد، من
غير ملفات إعدادات.

</td>
</tr>
</table>

## نزّلها

**لينكس وماك**، بسطر واحد:

```bash
curl -fsSL https://raw.githubusercontent.com/Amr-Gameel/Ain/main/install.sh | sh
```

**ويندوز** (PowerShell):

```powershell
irm https://raw.githubusercontent.com/Amr-Gameel/Ain/main/install.ps1 | iex
```

السكربت بيعرف جهازك وبينزّل آخر إصدار. أو نزّل الأرشيف بإيدك: المترجم ملف واحد، والمكتبة القياسية جنبه، ففكّه
في أي مكان وشغّل، من غير تثبيت.

| الجهاز | الأرشيف |
|---|---|
| لينكس x64 | [ain-0.3.0-linux-x64.tar.gz](https://github.com/Amr-Gameel/Ain/releases/download/v0.3.0/ain-0.3.0-linux-x64.tar.gz) |
| لينكس arm64 | [ain-0.3.0-linux-arm64.tar.gz](https://github.com/Amr-Gameel/Ain/releases/download/v0.3.0/ain-0.3.0-linux-arm64.tar.gz) |
| ماك (Apple Silicon) | [ain-0.3.0-macos-arm64.tar.gz](https://github.com/Amr-Gameel/Ain/releases/download/v0.3.0/ain-0.3.0-macos-arm64.tar.gz) |
| ماك (إنتل) | [ain-0.3.0-macos-x64.tar.gz](https://github.com/Amr-Gameel/Ain/releases/download/v0.3.0/ain-0.3.0-macos-x64.tar.gz) |
| ويندوز x64 | [ain-0.3.0-windows-x64.zip](https://github.com/Amr-Gameel/Ain/releases/download/v0.3.0/ain-0.3.0-windows-x64.zip) |
| ويندوز arm64 | [ain-0.3.0-windows-arm64.zip](https://github.com/Amr-Gameel/Ain/releases/download/v0.3.0/ain-0.3.0-windows-arm64.zip) |

وكل الإصدارات وبصماتها (`SHA256SUMS`) في [صفحة الإصدارات](https://github.com/Amr-Gameel/Ain/releases).

### في دقيقة

```bash
curl -L https://github.com/Amr-Gameel/Ain/releases/download/v0.3.0/ain-0.3.0-linux-x64.tar.gz | tar xz
cd ain-0.3.0-linux-x64
./عين شغّل examples/أهلا.عين          # أهلا يا دنيا
./عين ابني examples/أهلا.عين --ناتج أهلا
./أهلا
```

وعلى ويندوز: فكّ الـzip وشغّل `.\عين.exe شغّل examples\أهلا.عين --هدف x64`. والتفاصيل لكل جهاز في
[الدرس الأول](docs/دروس/٠١-ثبّت-وشغّل.md).

## اتعلّمها

### الدروس: ابني حاجة حقيقية في ربع ساعة

| | الدرس | هتبني |
|---|---|---|
| ١ | [ثبّت عين وشغّل أول برنامج](docs/دروس/٠١-ثبّت-وشغّل.md) | أول برنامج، وأول ملف تنفيذي |
| ٢ | [أداة سطر أوامر](docs/دروس/٠٢-أداة-سطر-أوامر.md) | عدّاد سطور وكلمات زي `wc` |
| ٣ | [حاسبة بالأنواع والمطابقة](docs/دروس/٠٣-حاسبة-بالأنواع.md) | حاسبة بتقول بالظبط إيه اللي غلط |
| ٤ | [اختبارات من غير مكتبات](docs/دروس/٠٤-اختبارات.md) | دالة واختباراتها، و`عين اختبر` |
| ٥ | [شغّل كل المعالجات](docs/دروس/٠٥-كل-المعالجات.md) | عدّ الأعداد الأولية على كل الأنوية |
| ٦ | [كل المنصات من جهاز واحد](docs/دروس/٠٦-كل-المنصات.md) | نفس البرنامج لويندوز ولينكس وماك والمتصفح |
| ٧ | [لوحة من غير نظام تشغيل](docs/دروس/٠٧-لوحة-من-غير-نظام.md) | برنامج لمعالج ARM على المحاكي |

كل برنامج كامل في الدروس بيتبني ويتشغّل في اختبارات المشروع، فاللي مكتوب هو اللي هيطلعلك.

### وبعد الدروس

* 📘 [**كتاب عين**](docs/كتاب): ١٧ فصل من أول برنامج لحد الذاكرة والخيوط والأنظمة المدمجة. مكتوب
  للي ما برمجش قبل كده، وكل مثال فيه بيتشغّل في الاختبارات.
* 📗 [**مرجع عين**](docs/مرجع): الكلمات المحجوزة، والأنواع، والعمليات، والمكتبة، والأدوات،
  والأهداف، ورسايل المترجم.
* 📙 [**المواصفة**](docs/مواصفة): القواعد بالظبط، للي بيكتب أدوات أو مترجم.
* 📖 [**معجم المصطلحات**](docs/معجم-المصطلحات.md): كل مصطلح تقني وترجمته.

## جولة سريعة

| الفكرة | في عين |
|---|---|
| قيمة ثابتة ومتغيّر | `خلي س = ٥` · `حط ع = ٠` |
| دالة | `دالة اجمع(أ: ص٦٤، ب: ص٦٤): ص٦٤ = أ + ب` |
| شرط ولفّة | `لو … { } والا { }` · `لكل ي في ٠..١٠ { }` · `طول ما … { }` |
| نوع بحقول | `نوع نقطة { س: ص٣٢، ع: ص٣٢ }` |
| اتحاد ومطابقة | `نوع شكل { يا دايرة(نق: ص٦٤) يا نقطة }` · `شوف ش { … }` |
| قيمة ممكن ما تبقاش موجودة | `مقاس؟` · `مفيش` · `لو فيه ق = … { }` |
| نتيجة ممكن تفشل | `نص والا مشكلة_ملف` · `تمام(…)` · `مشكلة(…)` · `؟` |
| تنضيف مضمون | `بعدين ف.اقفل()` |
| صفات وأنواع عامة | `صفة مطبوع { … }` · `دالة الأكبر[ت](أ: ت، ب: ت): ت` |
| خيوط | `خيوط.طاقم` · `قناة[ت]` · `قفل[ت]` · `ذرّي[ت]` |
| حزم | `هات نظام.ملفات` · `عين.حزمة` · `عين زوّد اسم` |

## من المصدر

المترجم مكتوب بـعين في [`مترجم/`](مترجم)، والمكتبة القياسية في [`مكتبة/`](مكتبة). وأي مترجم عين
جاهز بيبنيه:

```bash
./عين ابني مترجم/عين.عين --مكتبة bootstrap/مكتبة٠ --تراكب bootstrap/تراكب_لينكس --هدف لينكس-x64 --ناتج عين-جديد
```

(على ماك `--تراكب bootstrap/تراكب_ماك --هدف ماك-arm64`.) والنسخة الجديدة لما تبني نفسها بتطلّع نفس
البايتات بالظبط. ولو مفيش عندك أي مترجم عين، [`tools/release/build.sh`](tools/release/build.sh) بيبني
كل حاجة من الصفر بمترجم البداية المكتوب ببايثون، وده نفس اللي بيبني الإصدارات.

| المسار | فيه |
|---|---|
| [`مترجم/`](مترجم) | المترجم، مكتوب بـعين |
| [`مكتبة/`](مكتبة) | المكتبة القياسية |
| [`docs/`](docs) | الدروس، والكتاب، والمرجع، والمواصفة |
| [`examples/`](examples) | أمثلة |
| [`tools/vscode-ain/`](tools/vscode-ain) | إضافة VS Code: تلوين واتجاه من اليمين للشمال |
| [`bootstrap/`](bootstrap) | مترجم البداية (بايثون)، والاختبارات |

</div>

---

<a id="in-english"></a>

## In English

**Ain** (عين, "eye") is a systems programming language with Egyptian Arabic keywords, written right to
left, that compiles straight to native machine code: no VM, no garbage collector, and no external
toolchain. The compiler writes the executable itself, so a single binary cross-builds for Windows, Linux
and macOS (arm64 and x64), WebAssembly, and bare-metal ARM Cortex-M and RISC-V boards. Ain is
self-hosting: the compiler is written in Ain and rebuilds itself to a byte-identical fixed point.

**Get it:** download the archive for your platform from the
[latest release](https://github.com/Amr-Gameel/Ain/releases/latest), unpack it anywhere and run
`./عين شغّل examples/أهلا.عين` (on Windows: `.\عين.exe شغّل examples\أهلا.عين --هدف x64`).
The commands are Arabic: `شغّل` run, `ابني` build, `اختبر` test, `افحص` check, `نسّق` format,
`مساعدة` help.

**Learn it:** the [tutorials](docs/دروس) build real programs in fifteen minutes each, and
[the book](docs/كتاب) teaches the language from scratch; every complete program in both is built and run
by the test suite. The docs are in Egyptian Arabic; an English [specification](docs/spec-en) is kept
as a helper translation.
