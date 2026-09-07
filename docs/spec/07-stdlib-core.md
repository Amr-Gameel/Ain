# عين — Part 7: Core Library

Egyptian names and signatures for the core library. Signatures use the full language; the عين-٠ library (Part 6 §4) provides the subset marked **[٠]** with `&مخصص` (a concrete struct) wherever `&أي مخصص` appears below.

Naming rules: functions are Egyptian imperatives (`ضيف`, `شيل`, `افتح`); predicates are present-tense verbs or adjectives (`يبدأ_ب`, `موجود`, `فاضي`); types are nouns (`قايمة`, `قاموس`, `ملف`); errors are `مشكلة_…`; no `get_`/`set_`; words separated by `_`. Library names never collide with keywords (`ضيف` not `حط`, `موجود` not `فيه`, `جيب` not `هات`).

## 1. Prelude (imported into every module)

| Name | Signature | Reads as |
|---|---|---|
| `اطبع` [٠] | `اطبع(س: أي مطبوع)` — prints with a newline; `اطبع("{س}")` interpolates | "print" |
| `اكتب` [٠] | `اكتب(س: أي مطبوع)` — no newline | "write" |
| `اطبع_خطأ` [٠] | to stderr, with newline | "print an error message" |
| `وقّف` [٠] | `وقّف(رسالة: نص)` — prints and aborts (or calls the panic hook); type diverges | "stop it" |
| `اتأكد` [٠] | `اتأكد(شرط: منطقي، رسالة: نص)` — traps when false, in every build | "make sure" |
| `أكيد` [٠] | `أكيد(س: ت؟): ت`, `أكيد(س: ت والا غ): ت` — unwraps or traps (compiler-known) | "surely" |
| `نتيجة[ت، غ]` [٠] | `نوع { يا تمام(ت) يا مشكلة(غ) }`; `ت والا غ` is its sugar | "result: ok / problem" |
| `ترتيب` | `نوع { يا أصغر يا مساوي يا أكبر }`; `ترتيب.قارن(أ، ب)` for primitives | "ordering" |
| `مشكلة_ذاكرة` [٠] | `نوع { يا خلصت }` | "memory ran out" |
| `قايمة`, `قاموس`, `مسودة`, `مخصص` | see §4, §5, §3, §6 | |
| modules `نظام`, `ذاكرة` | see §6, §8 | |

## 2. Core traits (`صفة`)

| Trait | Members | Used by |
|---|---|---|
| `مطبوع` | `دالة اطبع_في(ده، م: &مسودة)`; default `نص_منه(ده، مخ): نص_مملوك والا مشكلة_ذاكرة` | interpolation, `اطبع`; derivable |
| `متساوي` | `دالة يساوي(ده، تاني: &ثابت ده): منطقي` | `==` `≠`; derivable |
| `مقارن: متساوي` | `دالة قارن(ده، تاني: &ثابت ده): ترتيب`; defaults `أكبر_من`, `أصغر_من` | `< > ≤ ≥`, `رتّب`; derivable |
| `هاش` | `دالة هاش(ده، ه: &هاشر)` | `قاموس` keys; derivable |
| `نسخ` | marker: cheap bitwise copy without a lint | `@اشتق(نسخ)` |
| `جمع` `طرح` `ضرب` `قسمة` `باقي` | `دالة اجمع(ده، تاني: ده): ده` … | `+ - * / %` on user types |
| `فهرسة[م]` | `نوع ناتج`; `دالة عند(ده، م: م): &ناتج`; `عند_متغير(&ده، م): &ناتج` | `س[ي]` |
| `مكرر` | `نوع عنصر`; `دالة بعده(&ده): عنصر؟`; adapters `حوّل صفّي اجمع لمّ عدّ أول آخر مرقّم بخطوة` | `لكل` |
| `جاي_من[غ]` | `دالة جاي_من(غ: غ): ده` — "coming from" (`من` alone is reserved) | `؟` error widening |
| `تنضيف` (year two) | `دالة نضّف(&ده)` | compiler-inserted at scope exit |
| `مخصص` | §6 | every container |

Prelude implementations: all integers, floats, `منطقي`, `حرف`, `نص` and pointers implement `مطبوع`, `متساوي`, `هاش`; numbers and `نص` implement `مقارن`; numbers implement the arithmetic traits.

## 3. Strings

`نص` is an immutable UTF-8 view (`مؤشر: *ثابت بايت`, `طول: مقاس`). `نص_مملوك` owns its bytes and an allocator. Methods on `نص` (also callable on `نص_مملوك` through `.نص()`):

| Method | Signature | Reads as |
|---|---|---|
| `.طول` [٠] | field, bytes, O(1) | "length" |
| `.مؤشر` [٠] | field, `*ثابت بايت` | "pointer" |
| `.بايتات()` [٠] | `[]ثابت بايت` | "bytes" |
| `.عدد_الحروف()` | `مقاس`, O(n) | "number of letters" |
| `.حروف()` [٠] | iterator of `حرف` (an index loop in عين-٠) | "letters" |
| `.سطور()` [٠] | iterator of `نص` split on `\n` (and `\r\n`) | "lines" |
| `.يساوي(س)` / `==` [٠] | byte equality | "equals" |
| `.قارن(س)` [٠] | `ترتيب`, byte order | "compare" |
| `.يبدأ_ب(س)` `.ينتهي_ب(س)` [٠] | `منطقي` | "starts / ends with" |
| `.موجود(س)` [٠] | `منطقي` — substring present | "is present" |
| `.دوّر(س)` [٠] | `مقاس؟` — byte index of the first occurrence | "search for" |
| `.نضّف()` [٠] | trims ASCII and Arabic whitespace, returns a sub-view | "clean" |
| `.اقسم(فاصل)` | iterator of `نص` | "divide" |
| `.اقسم_مرة(فاصل)` [٠] | `(نص، نص)؟` — in عين-٠ returns `زوج_نص؟` | "divide once" |
| `.قص(من، لحد)` | `نص؟` — byte range validated to char boundaries | "cut" |
| `.بدّل(قديم، جديد، مخ)` | `نص_مملوك والا مشكلة_ذاكرة` | "swap" |
| `.كبّر(مخ)` `.صغّر(مخ)` | Latin case only | "upper / lower" |
| `.نسخة_سي(مخ)` | `*ثابت بايت والا مشكلة_ذاكرة` — NUL-terminated copy | "C copy" |
| `.يونيكود١٦(مخ)` [٠] | `[]ط١٦ والا مشكلة_ذاكرة` — UTF-16 with NUL, for Win32 | |
| `نص.من_بايتات(ش)` [٠] | `نص؟` — validates UTF-8 | |
| `نص.من_يونيكود١٦(ش، مخ)` [٠] | `نص_مملوك والا مشكلة_ذاكرة` | |
| `نص.لزّق(أجزاء: []ثابت نص، فاصل، مخ)` | `نص_مملوك والا مشكلة_ذاكرة` | "glue" |
| `ص٦٤.من_نص(س)` [٠], `ط٦٤.من_نص`, `ع٦٤.من_نص` | `ت؟` (decimal, `0x`, both digit scripts) | |

`مسودة` (builder) [٠]: `مسودة.جديدة(مخ: &أي مخصص): مسودة`; `.ضيف(س: نص)`, `.ضيف_حرف(ح)`, `.ضيف_رقم(ن: ص٦٤)`, `.ضيف_بايتات(ش)` — appends never fail; an allocation failure is remembered and reported by `.نص(): نص والا مشكلة_ذاكرة` (a view) or `.اقفل(): نص_مملوك والا مشكلة_ذاكرة` (transfers ownership); `.طول`, `.فضّي()`, `.سيب()`.

`نص_مملوك`: `.نص()`, `.طول`, `.سيب()`; implements `مطبوع`, `متساوي`, `هاش`, `تنضيف` (year two).

Default formatting (`مطبوع` of primitives): integers in Western digits; floats as the shortest round-trip representation always with a fraction (`1.0`, `2.5`); `منطقي` as `صح`/`غلط`; `حرف` as itself; pointers as `0x…`; `مفيش` as `مفيش`; optionals and results as their payload. `:ع` switches any number to Arabic-Indic digits.

## 4. Lists: `قايمة[ت]` [٠]

| Method | Signature | Reads as |
|---|---|---|
| `قايمة[ت].جديدة(مخ)` | `قايمة[ت]` | "new" |
| `.ضيف(ع)` | `فاضي والا مشكلة_ذاكرة` | "add" |
| `.شيل()` | `ت؟` — pops the last | "take off" |
| `.دخّل(ي، ع)` | `فاضي والا مشكلة_ذاكرة` | "put in at" |
| `.شيل_من(ي)` | `ت` — removes at index, shifts | "take off from" |
| `.طول` `.سعة` | fields | "length", "capacity" |
| `ق[ي]` | `&ت` via `فهرسة` (compiler-known in عين-٠), bounds-checked | |
| `.شريحة()` | `[]ت` over the live elements | "slice" |
| `.موجود(ع)` `.دوّر(ع)` | `منطقي`, `مقاس؟` (`متساوي`) | |
| `.رتّب()` `.رتّب_ب(ف)` | in place (`مقارن`, or a comparator) | "arrange" |
| `.اقلب()` | in place | "flip" |
| `.فضّي()` | length 0, keeps capacity | "empty it" |
| `.احجز_سعة(ن)` | `فاضي والا مشكلة_ذاكرة` | "reserve" |
| `.سيب()` | frees storage | "let go" |
| `.مكرر()` | iterator of `ت`; `لكل ع، ي في ق` gives indices | |

`قايمة[ت]` is exactly Part 5 §20. `مجموعة[ت]` (hash set) and `طابور[ت]` (ring-buffer queue) follow the same vocabulary.

## 5. Maps: `قاموس[م، ق]` [٠]

Open addressing with linear probing; keys need `هاش + متساوي` (in عين-٠: `نص` or integers, compiler-known).

| Method | Signature | Reads as |
|---|---|---|
| `قاموس[م، ق].جديد(مخ)` | `قاموس[م، ق]` | |
| `.ضيف(م، ق)` | `فاضي والا مشكلة_ذاكرة` — inserts or replaces | "add" |
| `.جيب(م)` | `ق؟` | "fetch" |
| `.جيب_مرجع(م)` | `&ق؟` | |
| `.شيل(م)` | `ق؟` — removes | "take off" |
| `.موجود(م)` | `منطقي` | "is present" |
| `.طول` | field | |
| `.فضّي()` `.سيب()` | | |
| `.مكرر()` | iterator of `(م، ق)`; `لكل (م، ق) في قاموس` (compiler-known in عين-٠) | |

## 6. Memory: `ذاكرة` and allocators

```
صفة مخصص {
    دالة احجز_خام(&ده، بايتات: مقاس، محاذاة: مقاس): *بايت والا مشكلة_ذاكرة
    دالة كبّر_خام(&ده، قديم: *بايت، حجم_قديم: مقاس، حجم_جديد: مقاس، محاذاة: مقاس): *بايت والا مشكلة_ذاكرة
    دالة سيب_خام(&ده، م: *بايت، بايتات: مقاس، محاذاة: مقاس)
    // مساعدات عامة بتعريف افتراضي فوق الخام — بتتنادى على &أي مخصص كمان
    دالة احجز[ت](&ده، ن: مقاس): []ت والا مشكلة_ذاكرة
    دالة احجز_واحد[ت](&ده): *ت والا مشكلة_ذاكرة
    دالة كبّر[ت](&ده، ش: []ت، ن: مقاس): []ت والا مشكلة_ذاكرة
    دالة سيب[ت](&ده، ش: []ت)
    دالة سيب_واحد[ت](&ده، م: *ت)
}
```
In عين-٠ `مخصص` is a concrete struct `{ سياق: *فاضي، احجز_خام: دالة(…)، كبّر_خام: دالة(…)، سيب_خام: دالة(…) }` with the same helper methods; containers hold `&مخصص`.

| Item | Meaning |
|---|---|
| `نظام.مخصص_عام` [٠] | general-purpose allocator: size classes over `ذاكرة.صفحات` |
| `ذاكرة.صفحات` [٠] | raw OS pages (`VirtualAlloc`/`mmap`) |
| `ذاكرة.ساحة` [٠] | arena/bump allocator: `ساحة.جديدة(&أساس)`, `.مخصص()`, `.سيب_الكل()` — frees everything at once; the stage-1 compiler uses one arena per phase |
| `ذاكرة.مخزن` | fixed-buffer allocator over a `[]بايت` |
| `ذاكرة.مراقب` | debug allocator: quarantine, `0xAA` poison, allocation sites, leak report at exit |
| `ذاكرة.انسخ(إلى: *بايت، من: *ثابت بايت، ن)` [٠] | memcpy (compiler-known loop in stage 0) |
| `ذاكرة.املا(م: *بايت، قيمة: بايت، ن)` [٠] | memset |
| `ذاكرة.صفّر(م، ن)` [٠] | zero |
| `ذاكرة.قارن(أ: *ثابت بايت، ب: *ثابت بايت، ن): ص٣٢` [٠] | memcmp |
| `ذاكرة.شريحة_من(م: *ت، ن: مقاس): []ت` [٠] | `على مسؤوليتي دالة` — pointer + length → slice |
| `صندوق[ت]` | heap box: `صندوق[ت].جديد(مخ، قيمة)`, `.قيمة`, `.سيب()` |
| `عداد_مرجعي[ت]` (year two) | explicit reference counting over `تنضيف` |

## 7. Files: `نظام.ملفات` [٠]

```
نوع مشكلة_ملف { يا مش_موجود يا ممنوع يا مقطوع يا مسار_بايظ يا نظام(كود: ط٣٢) }
```

| Function | Signature | Reads as |
|---|---|---|
| `ملفات.افتح(مسار: نص)` | `ملف والا مشكلة_ملف` — read | "open" |
| `ملفات.اعمل(مسار)` | `ملف والا مشكلة_ملف` — create/truncate for writing | "make" |
| `ملفات.افتح_للكتابة(مسار)` | append | |
| `ملفات.موجود(مسار)` | `منطقي` | "exists" |
| `ملفات.امسح(مسار)` | `فاضي والا مشكلة_ملف` | "erase" |
| `ملفات.اقرا_كله(مسار، مخ)` | `[]بايت والا مشكلة_ملف` | "read all of it" |
| `ملفات.اكتب_كله(مسار، بيانات: []ثابت بايت)` | `فاضي والا مشكلة_ملف` | |
| `ملف.اقرا(&ده، مخزن: []بايت)` | `مقاس والا مشكلة_ملف` — 0 at end | "read" |
| `ملف.اكتب(&ده، بيانات: []ثابت بايت)` | `مقاس والا مشكلة_ملف` | "write" |
| `ملف.حجم(ده)` | `ط٦٤ والا مشكلة_ملف` | "size" |
| `ملف.روح_ل(&ده، موضع: ط٦٤)` | seek | "go to" |
| `ملف.اقفل(&ده)` | | "close" |
| `نظام.دخل` `نظام.خرج` `نظام.خطأ` | the standard handles as `ملف` | |
| `نظام.اقرا_سطر(مخ)` | `نص_مملوك؟ والا مشكلة_ملف` from stdin | |

Paths are `نص` (UTF-8); the Windows layer converts to UTF-16 internally. `مشكلة_ملف` and `مشكلة_ذاكرة` implement `مطبوع` and `متساوي`, so user error types that wrap them can be `@اشتق(مطبوع)`.

## 8. Operating system, time, math

| Function | Signature | Reads as |
|---|---|---|
| `نظام.وسائط(مخ)` [٠] | `[]نص والا مشكلة_ذاكرة` — argv (UTF-16 → UTF-8 on Windows) | "arguments" |
| `نظام.بيئة(اسم: نص)` | `نص؟` | "environment" |
| `نظام.اطلع(كود: ص٣٢)` [٠] | exits immediately; diverges | "leave" |
| `نظام.عند_الوقف(ف: دالة(نص))` | installs the panic hook (kernels) | |
| `وقت.دلوقتي()` | `ط٦٤` — monotonic nanoseconds | "now" |
| `وقت.نام(ملي: ط٦٤)` | sleep | "sleep" |
| `وقت.الساعة()` | wall clock as `تاريخ` | |
| `رياضة.جذر` `مطلق` `أكبر` `أصغر` `قوة` `قرّب` `أرضية` `سقف` | on `ع٦٤`/`ع٣٢` (and integers where meaningful) | sqrt, abs, max, min, pow, round, floor, ceil |
| `عشوائي.جديد(بذرة)`, `.رقم()`, `.في(أ..ب)` | PRNG | |

## 9. Threads and synchronization: `خيوط` (year two)

| Item | Signature | Reads as |
|---|---|---|
| `خيوط.شغّل(ف)` | `خيط والا مشكلة_خيط`; `ف` must capture by value (`ياخد`) | "run" |
| `خيط.استنى(ده)` | join | "wait for" |
| `خيوط.قناة[ت].جديدة(مخ، سعة)` | `قناة[ت] والا مشكلة_ذاكرة` | "channel" |
| `قناة.ابعت(ع)` `قناة.استقبل(): ت` `قناة.اقفل()` | blocking send / receive | "send / receive" |
| `خيوط.قفل.جديد()` `قفل.امسك(): ماسك` `ماسك.سيب()` | mutex | "lock / grab / let go" |
| `خيوط.إشارة` | condition variable: `استنى`, `نبّه`, `نبّه_الكل` | |
| `خيوط.ذرّي[ت].جديد(ق)` `.اقرا()` `.اكتب(ق)` `.زوّد(ن)` `.بدّل_لو(قديم، جديد)` | atomics with sequentially-consistent default | |
| `خيوط.مجموعة(ف)` | structured scope: all spawned threads join before it returns | |

Kernels get the same names over spinlocks and IRQ masking (`نواة.قفل_دوّار`, `نواة.امنع_المقاطعات`).

## 10. Testing and tooling

`@اختبار` functions plus `اتأكد`, `اتأكد_يساوي(أ، ب)`, `اتأكد_مشكلة(تعبير)`; run with `عين اختبر`. CLI verbs: `عين ابني` (build), `عين شغّل` (run), `عين اختبر` (test), `عين نضّف` (format), `عين افحص` (check only), `عين وثّق` (docs). Package file: `عين.حزمة`.
