# عين — Part 7: Core Library

Egyptian names and signatures for the core library. Signatures use the full language; the عين-٠ library (Part 6 §4) provides the subset marked **[٠]** with `&مخصص` (a concrete struct) wherever `&أي مخصص` appears below.

Naming rules: functions are Egyptian imperatives (`ضيف`, `شيل`, `افتح`); predicates are present-tense verbs or adjectives (`يبدأ_ب`, `موجود`, `مفيش_فيه`); types are nouns (`قايمة`, `قاموس`, `ملف`); errors are `مشكلة_…`; no `get_`/`set_`; words separated by `_`. **Constructors are always `جديد`** — a gender-invariant label, not an adjective that agrees with the noun (`قايمة[ت].جديد`, `مسودة.جديد`, `قناة[ت].جديد`), so a caller never has to know the type's gender and generic code can name one associated function. Library names never collide with keywords, in parameter position too (`ضيف` not `حط`, `موجود` not `فيه`, `جيب` not `هات`, `مصدر`/`هدف` not `من`/`إلى`, `بداية`/`نهاية` not `من`/`لحد`); every signature in this part is compiled as a golden test. One word, one meaning: `نضّف` is the destructor hook only (trim is `قلّم`), `اجمع` is `+` only (fold is `راكم`), `فاضي` is the unit type only, `اقلب` is reverse only (bitcast is `@فسّر`, swap is `بدّل`).

## 1. Prelude (imported into every module)

| Name | Signature | Reads as |
|---|---|---|
| `اطبع` [٠] | `اطبع(س: أي مطبوع)` — prints with a newline; `اطبع("{س}")` interpolates (`أي مطبوع` in a parameter is an anonymous bound, Part 4 §7; in عين-٠ the function is compiler-known and takes one `نص`) | "print" |
| `اكتب` [٠] | `اكتب(س: أي مطبوع)` — no newline | "write" |
| `اطبع_خطأ` [٠] | to standard error, with newline | "print an error message" |
| `وقّف` [٠] | `وقّف(رسالة: نص)` — prints `file:line:col: message` to standard error and exits with code 3 through the trap routine (or calls the panic hook); type diverges | "stop it" |
| `اتأكد` [٠] | `اتأكد(شرط: منطقي، رسالة: نص)` — traps when false, in every build | "make sure" |
| `أكيد` [٠] | `أكيد(س: ت؟): ت`, `أكيد(س: ت والا غ): ت` — unwraps or traps (compiler-known) | "surely" |
| `نتيجة[ت، غ]` [٠] | `نوع { يا تمام(ت) يا مشكلة(غ) }`; `ت والا غ` is its sugar; tag 0 = `تمام` | "result: ok / problem" |
| `ترتيب` | `نوع { يا أصغر يا مساوي يا أكبر }`; `ترتيب.قارن(أ، ب)` for primitives | "ordering" |
| `مشكلة_ذاكرة` [٠] | `نوع { يا خلصت }` | "memory ran out" |
| `فيض[ت]` [٠] | `نوع { عام قيمة: ت ، عام فاض: منطقي }` — what `@جمع_بفيض` and friends return in عين-٠ (a tuple from stage 1) | "overflow" |
| `مدى[ت]` | the value of `أ..ب` / `أ..=ب` outside index and `لكل` position (stage 1) | "range" |
| `قايمة`, `قاموس`, `مسودة`, `مخصص` | see §4, §5, §3, §6 | |
| modules `نظام`, `ذاكرة` | see §6, §8 | |

## 2. Core traits (`صفة`)

| Trait | Members | Used by |
|---|---|---|
| `مطبوع` | `دالة اطبع_في(ده، م: &مسودة)`; defaults `نص_منه(ده، مخ): نص_مملوك والا مشكلة_ذاكرة` and `اطبع_زي_الكود(ده، م: &مسودة)` | interpolation, `اطبع`; derivable |
| `متساوي` | `دالة يساوي(ده، تاني: &ثابت ده): منطقي` | `==` `≠`; derivable |
| `مقارن: متساوي` | `دالة قارن(ده، تاني: &ثابت ده): ترتيب`; defaults `أكبر_من`, `أصغر_من` | `< > ≤ ≥`, `رتّب`; derivable |
| `هاش` | `دالة هاش(ده، ه: &هاشر)` | `قاموس` keys; derivable |
| `نسخ` | marker: cheap bitwise copy without a lint | `@اشتق(نسخ)` |
| `جمع` `طرح` `ضرب` `قسمة` `باقي` | `دالة اجمع(ده، تاني: ده): ده` … | `+ - * / %` on user types |
| `فهرسة[م]` | `نوع ناتج`; `دالة عند(ده، م: م): &ناتج`; `عند_متغير(&ده، م): &ناتج` | `س[ي]` |
| `لفّاف` | `نوع عنصر`; `دالة بعده(&ده): عنصر؟`; adapters `حوّل صفّي راكم لمّ عدّ أول آخر مرقّم بخطوة` ("the thing that loops" — pairs with `لف`; `مكرر` was dropped because without tashkeel it reads as "duplicated"; `راكم` = fold, so `اجمع` stays the `+` method) | `لكل` |
| `جاي_من[غ]` | `دالة جاي_من(غ: غ): ده` — "coming from" (`من` alone is reserved) | `؟` error widening |
| `تنضيف` (year two) | `دالة نضّف(&ده)` | compiler-inserted at scope exit |
| `مخصص` | §6 | every container |

Prelude implementations: all integers, floats, `منطقي`, `حرف`, `نص` and pointers implement `مطبوع`, `متساوي`, `هاش`; numbers and `نص` implement `مقارن`; numbers implement the arithmetic traits.

*Decision (stage 1), implemented:* **`مطبوع.اطبع_زي_الكود` is what `@اشتق(مطبوع)` calls on the values inside.** Part 4 §7 says a derived print writes the value the way the source writes it, and that `نص` and `حرف` are wrapped in quotes and escaped. That part is **not** a syntactic check on the field's declared type inside the derive: the derive writes **one** impl for a generic type (`طبّق[ت: مطبوع] مطبوع على علبة[ت]`), and "is `ت` a string?" has a different answer per instantiation -- so static dispatch on the trait is the only place that can answer it. Hence `مطبوع` carries a default `اطبع_زي_الكود(ده، م: &مسودة)` whose body is `ده.اطبع_في(م)`, overridden by `نص` and `حرف` **only**. A hand-written impl is unaffected: it defines `اطبع_في` and inherits the default.

*Decision (stage 1):* **every built-in impl must live in the trait's own module.** `ص٦٤`, `نص` and their siblings have no defining module, so the orphan rule (Part 4 §7) makes the module of **`مطبوع`** itself the only place that can write `طبّق مطبوع على ص٦٤`. This is not an aesthetic choice: it determines the whole shape of the library — one file holding the core traits **and every one of their built-in impls**, with the `قايمة`, `قاموس`, `مسودة` and iterator impls next to their types because the type is local there. The same rule forbids registering the same (type, name) twice, so `نص.يساوي` is written **inside the `متساوي` impl**, not as an inherent method beside it (Part 4 §7.1).

*Decision (stage 1), implemented:* **the impl key must carry the trait's arguments.** `جاي_من[غ]` is a **generic** trait, so it needs one impl per `غ` on the same type (`طبّق جاي_من[مشكلة_ملف] على مشكلة_إعدادات` **and** `طبّق جاي_من[مشكلة_ذاكرة] على مشكلة_إعدادات`). With a (trait, type) key the second is a "duplicate impl" and the trait is unusable in practice. The key was widened in stage 1 together with error widening in `؟` (Part 4 §4), so `طبّق جاي_من[غ] على ت` now works once per `غ`; the library still ships no implementations of it because no conversion between the prelude's own error types is worth having.

## 3. Strings

`نص` is an immutable UTF-8 view (`مؤشر: *ثابت بايت`, `طول: مقاس`). `نص_مملوك` owns its bytes and an allocator. Methods on `نص` (also callable on `نص_مملوك` through `.نص()`):

| Method | Signature | Reads as |
|---|---|---|
| `.طول` [٠] | field, bytes, O(1) | "length" |
| `.مؤشر` [٠] | field, `*ثابت بايت` | "pointer" |
| `.بايتات()` [٠] | `[]ثابت بايت` | "bytes" |
| `.عدد_الحروف()` | `مقاس`, O(n), lenient decoding (U+FFFD per invalid byte) | "number of letters" |
| `.حروف()` [٠] | `لفّاف_حروف` — a struct with `بعده(&ده): حرف؟` (implements `لفّاف` from stage 1; عين-٠'s `لكل` accepts it structurally) | "letters" |
| `.سطور()` [٠] | `لفّاف_سطور` — `بعده(&ده): نص؟`, split on `\n` (and `\r\n`) | "lines" |
| `.حرف_عند(ي)` [٠] | `حرف؟` — decodes the scalar that starts at byte `ي` (`مفيش` when out of range or invalid); with `حرف.طول_بالبايت(ده): مقاس` (1–4) this is the hand-written lexer's loop | "the letter at" |
| `.يساوي(س)` / `==` [٠] | byte equality | "equals" |
| `.قارن(س)` [٠] | `ترتيب`, byte order | "compare" |
| `.يبدأ_ب(س)` `.ينتهي_ب(س)` [٠] | `منطقي` | "starts / ends with" |
| `.موجود(س)` [٠] | `منطقي` — substring present | "is present" |
| `.دوّر(س)` [٠] | `مقاس؟` — byte index of the first occurrence | "search for" |
| `.قلّم()` [٠] | trims ASCII and Arabic whitespace, returns a sub-view (`قلّم` = trim, as in `قلّم ضوافره`; `نضّف` is the destructor hook) | "trim" |
| `.اقسم(فاصل)` | iterator of `نص` — **stage 1**; in عين-٠ loop with `اقسم_مرة` and a `مفيش` arm (Part 5 §12's عين-٠ variant) | "divide" |
| `.اقسم_مرة(فاصل)` [٠] | `(نص، نص)؟` — in عين-٠ returns `زوج_نص؟`: the text before the first occurrence of `فاصل` and the text after it, `مفيش` when `فاصل` does not occur (or is empty) | "divide once" |

*Decision (stage 0):* `زوج_نص` is a normative عين-٠ prelude type, field names included — the golden tests read `ز.الأول` and `ز.التاني`:

```
عام نوع زوج_نص { عام الأول: نص ، عام التاني: نص }
```
| `.قص(بداية، نهاية)` | `نص؟` — byte range validated to char boundaries | "cut" |
| `.بدّل(قديم، جديد، مخ)` | `نص_مملوك والا مشكلة_ذاكرة` | "swap" |
| `.كبّر(مخ)` `.صغّر(مخ)` | Latin case only | "upper / lower" |
| `.نسخة_سي(مخ)` | `*ثابت بايت والا مشكلة_ذاكرة` — NUL-terminated copy | "C copy" |
| `.يونيكود١٦(مخ)` [٠] | `[]ط١٦ والا مشكلة_ذاكرة` — UTF-16 with NUL, for Win32 | |
| `نص.من_بايتات(ش)` [٠] | `نص؟` — validates UTF-8 | |
| `نص.من_يونيكود١٦(ش، مخ)` [٠] | `نص_مملوك والا مشكلة_ذاكرة` | |
| `نص.لزّق(أجزاء: []ثابت نص، فاصل، مخ)` | `نص_مملوك والا مشكلة_ذاكرة` | "glue" |
| `ص٦٤.من_نص(س)` [٠], `ط٦٤.من_نص`, `ع٦٤.من_نص` | `ت؟` (decimal, `0x`, Western or Arabic-Indic digits) | |
| `حرف.من_رقم(ن: ط٣٢)` [٠] | `حرف؟` — `مفيش` for surrogates and values above U+10FFFF (the cast `ن زي حرف` traps instead) | |

`مسودة` (builder) [٠]: `مسودة.جديد(مخ: &أي مخصص): مسودة`; `.ضيف(س: نص)`, `.ضيف_حرف(ح)`, `.ضيف_رقم(ن: ص٦٤)`, `.ضيف_بايتات(ش)` — appends never fail; an allocation failure is remembered and reported by `.نص(): نص والا مشكلة_ذاكرة` (a view) or `.اقفل(): نص_مملوك والا مشكلة_ذاكرة` (transfers ownership); `.طول`, `.فضّي()`, `.سيب()`.

*Decision (stage 0):* **`مسودة.نص()` is a view, not a copy — and it lives only as long as the draft does.** The returned `نص` points into the draft's own bytes, so the moment you write to the draft again (`ضيف`, `فضّي`, anything that grows the buffer) the string you are holding is **stale**, and dangling if the buffer moved. Code that needs a string of its own uses `.اقفل()`, which transfers ownership. This sentence lived only in a comment in the library, and the stage-1 compiler fell into it **three times** (the canonical key, diagnostic messages, method-table keys) — the fix each time was two drafts, one for the line and one for the output.

*Decision (stage 0):* **appending to a `مسودة` is amortized O(1).** The buffer doubles, so building a string with `n` appends costs O(n), not O(n²). This is not an optional optimization: a `ضيف_بايتات` that copies the whole buffer every time turns the parser into O(n²) on a large file, which happened and was fixed.

`نص_مملوك`: `.نص()`, `.طول`, `.سيب()`; implements `مطبوع`, `متساوي`, `هاش`, `تنضيف` (year two). `نص.طول` and `نص.مؤشر` are compiler-known read-only fields; an empty `نص` (including `""`) has a non-null pointer (Part 4 §12).

*Decision (stage 1):* **`نص.يساوي` and `نص.قارن` *are* the `متساوي` and `مقارن` impls.** Their signatures are `يساوي(ده، تاني: &ثابت نص): منطقي` and `قارن(ده، تاني: &ثابت نص): ترتيب` — with the argument type written out, because generic code `[ت: متساوي]` calls them the same way for every type. And a consequence of `&ثابت ده` at the call site: `س.يساوي(&"أ")` is **rejected** (a string literal is not an lvalue); write `س == "أ"` (the shorthand for the same function), or bind the string to a variable first.

*Decision (stage 0):* **`ص٦٤.من_نص` cannot read `ص٦٤`'s minimum.** It accumulates digits in an `ص٦٤` and negates at the end, and `٩٢٢٣٣٧٢٠٣٦٨٥٤٧٧٥٨٠٨` overflows before the negation — so `"-9223372036854775808"` returns `مفيش`. This is a real limit that every assembler and every file reader meets; the workaround is to accumulate in `ط٦٤` (which holds the value) and then `@فسّر` the bits. And **`ع٦٤.من_نص` on `لانهاية`, `-لانهاية` and `مش رقم` is still undefined** — those names are printed (Part 2 §4.1) and nobody has said how they are read.

Default formatting (`مطبوع` of primitives): integers in Western digits; floats as the shortest round-trip representation always with a fraction (`1.0`, `2.5`), switching to scientific outside the range `[-٤، ١٦)` and printing the special values as `لانهاية`, `-لانهاية` and `مش رقم` (Part 2 §4.1 has the rules in full); with `.ن` precision, the exact binary value rounded to nearest, ties to even (the digits C's `printf("%.nf")` prints, so golden files agree with C, Rust and Python); `منطقي` as `صح`/`غلط`; `حرف` as itself; pointers as `0x…`; `مفيش` as `مفيش`; optionals and results as their payload. `:ع` switches any number to Arabic-Indic digits **and the decimal separator too** (`٫`, U+066B); the minus sign stays ASCII `-`.

## 4. Lists: `قايمة[ت]` [٠]

| Method | Signature | Reads as |
|---|---|---|
| `قايمة[ت].جديد(مخ)` | `قايمة[ت]` | "new" |
| `.ضيف(ع)` | `فاضي والا مشكلة_ذاكرة` | "add" |
| `.شيل()` | `ت؟` — pops the last | "take off" |
| `.دخّل(ي، ع)` | `فاضي والا مشكلة_ذاكرة` | "put in at" |
| `.شيل_من(ي)` | `ت` — removes at index, shifts | "take off from" |
| `.طول` `.سعة` | `عام(قراءة)` fields: readable everywhere, written only by `قايمة` itself | "length", "capacity" |
| `ق[ي]` | `&ت` via `فهرسة` from stage 1; **in عين-٠ a compiler-known place of type `ت`** — read, assign, `&`, `.حقل` and method receiver all work, bounds-checked against `.طول`, mutation needs a mutable list (Part 6 §2.10 *Decision*) | |
| `.شريحة()` | `[]ت` over the live elements | "slice" |
| `.موجود(ع)` `.دوّر(ع)` [٠] | `منطقي`, `مقاس؟` (`متساوي`; in عين-٠ the per-instantiation `==`) | |
| `.رتّب()` | in place (`مقارن`) | "arrange" |
| `.رتّب_ب(ف: دالة(&ثابت ت، &ثابت ت): ص٣٢)` [٠] | in place with a comparator (negative / zero / positive); stable | "arrange by" |
| `.اقلب()` | in place | "flip" |
| `.فضّي()` | length 0, keeps capacity | "empty it" |
| `.احجز_سعة(ن)` | `فاضي والا مشكلة_ذاكرة` | "reserve" |
| `.سيب()` | frees storage | "let go" |
| `.لفّاف()` | iterator of `ت`; `لكل ع، ي في ق` gives indices. In عين-٠ `لكل ع في ق` (all three bind forms) is compiler-known sugar for `لكل ع في ق.شريحة()` (Part 4 §10 *Decision*) | |

`قايمة[ت]` is exactly Part 5 §20. `مجموعة[ت]` (hash set) and `طابور[ت]` (ring-buffer queue) follow the same vocabulary, `جديد` included.

*Decision (stage 0):* **`.شريحة()` on an empty list returns a zero-length slice, not a trap.** A list that has never allocated (its storage pointer is `مفيش`) yields the slice `{dangling pointer, 0}` under the rules of Part 4 §12 — the pointer is non-null, and the slice can be passed, iterated and copied normally. That is what lets `ضيف_شريحة(د.الأقسام[ي].البيانات.شريحة())` work with no guard on the empty section.

## 5. Maps: `قاموس[م، ق]` [٠]

Open addressing with linear probing; keys need `هاش + متساوي` (in عين-٠ the body uses `@هاش(م)` and `==` on the type parameter, which resolve per instantiation for `نص`, integers, `حرف`, pointers and payload-less unions — Part 6 §2.4).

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
| `.لفّاف()` | iterator of `(م، ق)`; `لكل (م، ق) في قاموس` (compiler-known in عين-٠) | |

## 6. Memory: `ذاكرة` and allocators

```
صفة مخصص {
    دالة احجز_خام(&ده، بايتات: مقاس، محاذاة: مقاس): *بايت والا مشكلة_ذاكرة
    دالة كبّر_خام(&ده، قديم: *بايت، حجم_قديم: مقاس، حجم_جديد: مقاس، محاذاة: مقاس): *بايت والا مشكلة_ذاكرة
    دالة سيب_خام(&ده، م: *بايت، بايتات: مقاس، محاذاة: مقاس)
    // مساعدات نوعية بتعريف افتراضي فوق الخام — مش في الـ vtable، وبتتنادى على &أي مخصص كمان
    دالة احجز[ت](&ده، ن: مقاس): []ت والا مشكلة_ذاكرة
    دالة احجز_واحد[ت](&ده): *ت والا مشكلة_ذاكرة
    دالة كبّر[ت](&ده، ش: []ت، ن: مقاس): []ت والا مشكلة_ذاكرة
    دالة سيب[ت](&ده، ش: []ت)
    دالة سيب_واحد[ت](&ده، م: *ت)
}
```
The three `_خام` methods are the required, object-safe ones and form the vtable; the generic helpers are default methods instantiated at each call site over them, which is why `&أي مخصص` can call `احجز[ت]` (Part 4 §7). In عين-٠ `مخصص` is a concrete struct `{ سياق: *فاضي، احجز_خام: دالة(…)، كبّر_خام: دالة(…)، سيب_خام: دالة(…) }` with the same helper methods, calling its fields as `ده.احجز_خام(…)`; containers hold `&مخصص`.

*A note on the current state:* **the library that ships today still defines `مخصص` as a struct, not as a trait.** So the `&أي مخصص` written in Part 5 (§9, §12, §20) will not work until that conversion happens, and the conversion is **an independent library milestone** — not a gap in the compiler or in traits. Anyone reading Part 5 and trying it needs to know that, or they will go looking for the defect in the wrong place.

| Item | Meaning |
|---|---|
| `نظام.مخصص_عمومي` [٠] | `عام حط مخصص_عمومي: مخصص` — a ready general-purpose allocator: size classes over `ذاكرة.صفحات` (`عمومي` = general-purpose, as in `دكتور عمومي`; `عام` is the visibility keyword). Use it as `&نظام.مخصص_عمومي` |
| `ذاكرة.صفحات` [٠] | `عام حط صفحات: مخصص` — a ready allocator over raw OS pages: `احجز_خام` is one `VirtualAlloc` of the size rounded up to 4 KiB (page-aligned, so any `محاذاة` ≤ 4096 is honoured), `سيب_خام` is `VirtualFree`, `كبّر_خام` allocates, copies and frees. Use it as `&ذاكرة.صفحات` |
| `ذاكرة.ساحة` [٠] | arena/bump allocator: `ساحة.جديد(أساس: &مخصص): ساحة` (chunks come from `أساس`), `.مخصص(&ده): مخصص` — **returned by value**, a `مخصص` whose `سياق` points at the arena, so the caller writes `حط مخ = الساحة.مخصص()` and passes `&مخ`; the arena must outlive every such value (a stored reference, Part 4 §13.1 rule 3); `.سيب_الكل(&ده)` frees everything at once (its `سيب_خام` is a no-op); the stage-1 compiler uses one arena per phase |
| `ذاكرة.مخزن` | fixed-buffer allocator over a `[]بايت` — stage 1 |
| `ذاكرة.مراقب` | debug allocator: quarantine, `0xAA` poison, allocation sites, leak report at exit — stage 1 |
| `ذاكرة.انسخ(هدف: *بايت، مصدر: *ثابت بايت، ن: مقاس)` [٠] | memcpy (compiler-known loop in stage 0) |
| `ذاكرة.املا(م: *بايت، قيمة: بايت، ن: مقاس)` [٠] | memset |
| `ذاكرة.صفّر(م: *بايت، ن: مقاس)` [٠] | zero |
| `ذاكرة.قارن(أ: *ثابت بايت، ب: *ثابت بايت، ن: مقاس): ص٣٢` [٠] | memcmp. *Decision (stage 0):* the result is normative, not just its sign: `0` when the `ن` bytes are equal (so always for `ن == ٠`); otherwise `(أ[ي] زي ص٣٢) - (ب[ي] زي ص٣٢)` for the first index `ي` where the bytes differ, the bytes read as unsigned — negative when `أ` sorts first, positive when `ب` does |
| `ذاكرة.شريحة_من(م: *ت، ن: مقاس): []ت` [٠] | `على مسؤوليتي دالة` — pointer + length → slice; `ن == ٠` yields the dangling empty slice; `م` is a non-null `*ت` by type |
| `صندوق[ت]` | heap box: `صندوق[ت].جديد(مخ، قيمة)`, `.قيمة`, `.سيب()` — **stage 1** (Part 6 §4 does not ship it; عين-٠ code allocates with `احجز_واحد[ت]`) |
| `عداد_مرجعي[ت]` (year two) | explicit reference counting over `تنضيف` |

## 7. Files: `نظام.ملفات` [٠]

```
نوع مشكلة_ملف { يا مش_موجود يا ممنوع يا مسار_بايظ يا نظام(كود: ط٣٢) }
```
(`مش_موجود` carries no path — the caller passed it; `نظام` carries the OS error code; a broken pipe or a disconnected device surfaces as `نظام(كود)`. Part 4 §4 quotes this definition.)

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
| `نظام.إدخال` `نظام.إخراج` `نظام.أخطاء` [٠] | the standard handles as `ملف` (input / output / the error *stream*, plural so it never reads as one `مشكلة`; `دخل` means income and `خرج` is a past-tense verb) | |
| `نظام.اقرا_سطر(مخ)` | `نص_مملوك؟ والا مشكلة_ملف` from stdin | |

Paths are `نص` (UTF-8); the Windows layer converts to UTF-16 internally. `مشكلة_ملف` and `مشكلة_ذاكرة` implement `مطبوع` and `متساوي`, so user error types that wrap them can be `@اشتق(مطبوع)`.

The three standard handles are the one place the Windows layer looks at *what* it is writing to: `ملف.اكتب` on a handle for which `GetConsoleMode` succeeds converts the bytes to UTF-16 and calls `WriteConsoleW`, so Arabic prints correctly in a console whatever the code page; on any other handle (a file, a pipe, a redirect) the UTF-8 bytes go out unchanged through `WriteFile`, so redirected output is byte-comparable in the golden tests (Part 6 §4).

*Decision (stage 1):* **reading is the mirror of writing, and it is still missing.** The "UTF-8 bytes" guarantee on input covers **redirected** input only. Reading from a **console** goes through `ReadFile`, which returns bytes in the console's code page rather than UTF-8 — so Arabic typed at the keyboard comes back corrupted. The correct path is `ReadConsoleW` plus a UTF-16 → UTF-8 converter on the handle for which `GetConsoleMode` succeeds, exactly mirroring the write path, and it is **deferred**. Written here so the guarantee is understood at its limits.

*A note on testing both paths:* any ordinary test (output on a pipe) exercises the `WriteFile` path only, and the `WriteConsoleW` path stays uncovered. The one method that worked for exercising it is a pseudo-console, and with it comes the trap that `STARTF_USESTDHANDLES` cancels the console attachment. That is worth writing down so nobody rediscovers it.

## 8. Operating system, time, math

| Function | Signature | Reads as |
|---|---|---|
| `نظام.وسيطات(مخ)` [٠] | `[]نص والا مشكلة_ذاكرة` — argv (UTF-16 → UTF-8 on Windows); `وسيط` is the CS word for an argument, `وسائط` would read as "media". *Decision (stage 0):* the slice is the **whole** command line as `CommandLineToArgvW` splits it: element `٠` is the program's own path and the user's arguments start at `١`, so a program run with no arguments sees `.طول == ١`. The `[]نص` itself is one allocation from `مخ` and is released with `مخ.سيب(كلها)`; the UTF-8 text the strings point into is converted once, on the first call, into a buffer that lives for the rest of the process (a documented one-time allocation, at most the command line's size), so the strings stay valid after the slice is freed | "arguments" |
| `نظام.بيئة(اسم: نص)` | `نص؟` | "environment" |
| `نظام.اطلع(كود: ص٣٢)` [٠] | exits immediately; diverges | "leave" |
| `نظام.عند_الوقف(ف: دالة(نص))` | installs the panic hook (kernels; also what the trap routine calls in a freestanding build) | |
| `وقت.دلوقتي()` | `ط٦٤` — monotonic nanoseconds | "now" |
| `وقت.نام(ملي: ط٦٤)` | sleep | "sleep" |
| `وقت.الساعة()` | wall clock as `تاريخ` | |
| `رياضيات.جذر` [٠] `مطلق` [٠] `أكبر` [٠] `أصغر` [٠] `قوة` `قرّب` `أرضية` `سقف` | on `ع٦٤`/`ع٣٢` (and integers where meaningful); the module is `رياضيات` — `رياضة` means sports to every modern Egyptian | sqrt, abs, max, min, pow, round, floor, ceil |
| `عشوائي.جديد(بذرة)`, `.رقم()`, `.في(أ..ب)` | PRNG | |

## 9. Threads and synchronization: `خيوط` (year two)

| Item | Signature | Reads as |
|---|---|---|
| `خيوط.شغّل(ف)` | `خيط والا مشكلة_خيط`; `ف` must capture by value (`ياخد`) | "run" |
| `خيط.استنى(ده)` | join | "wait for" |
| `خيوط.قناة[ت].جديد(مخ، سعة)` | `قناة[ت] والا مشكلة_ذاكرة` | "channel" |
| `قناة.ابعت(ع)` `قناة.استلم(): ت` `قناة.اقفل()` | blocking send / receive (`ابعت`/`استلم` is the everyday pair: "ابعتلي وأنا هستلم") | "send / receive" |
| `خيوط.قفل.جديد()` `قفل.امسك(): ماسك` `ماسك.سيب()` | mutex | "lock / grab / let go" |
| `خيوط.إشارة` | condition variable: `استنى`, `نبّه`, `نبّه_الكل` | |
| `ذرّيات.ذرّي[ت].جديد(ق)` `.اقرا()` `.اكتب(ق)` `.زوّد(ن)` `.نقّص(ن)` `.بدّل(ق)` `.بدّل_لو(قديم، جديد)` `.و_بتّي(ن)` `.أو_بتّي(ن)` `.إما_بتّي(ن)` `.خام()` | atomics with a sequential default over the stage-1 intrinsics (Part 4 §21.1); there is no run-time ordering: other pairs are twins named by ordering (`اقرا_مرتاح`, `اكتب_إطلاق`, `بدّل_لو_اكتساب`…) and the rare rest go through `خام()`. Also `ذرّيات.علم` (`ارفع` `نزّل` `مرفوع` `ارفع_لو_نازل`) and `ذرّيات.حلقة[ت].جديدة(مخزن)` (`جرّب_ابعت` `جرّب_استلم` `عددها`, single producer and single consumer), and `ذرّيات.استنى_شوية()` (a `yield`/`pause` hint) | |
| `معدن.امنع_المقاطعات(): حالة_مقاطعات` `معدن.استرجع_المقاطعات(ح)` `معدن.افتح_المقاطعات()` `معدن.نام_لحد_مقاطعة()` `معدن.من_غير_مقاطعات(ف)` `معدن.قفل_دوّار[ت].جديد(ق)` `.امسك()` `.جرّب()` `ماسك_دوّار.قيمة()` `.سيب()` | machine primitives (خطة-الخيوط.md §2): interrupt masking nests, and the spin lock masks the holder's interrupts and spins on an atomic cell; on a target with an operating system every one of them is refused at its first reached call | |
| `خيوط.مجموعة(ف)` | structured scope: all spawned threads join before it returns | |

Kernels get the same names over spinlocks and IRQ masking (`نواة.قفل_دوّار`, `نواة.امنع_المقاطعات`).

## 10. Testing and tooling

`@اختبار` functions plus `اتأكد`, `اتأكد_يساوي(أ، ب)`, `اتأكد_مشكلة(تعبير)`; run with `عين اختبر`. CLI verbs: `عين ابني` (build; `--مكدس=` sets the stack reserve, `--بدون_نظام` builds freestanding), `عين شغّل` (run), `عين اختبر` (test), `عين نسّق` (format — `نسّق` is what Egyptians say for formatting a document; `نضّف` would suggest deleting things), `عين افحص` (check only, with the lints named in Parts 1–2), `عين وثّق` (docs). Package file: `عين.حزمة` (dependency directories, `مكدس`).

## 11. The target: `هدف`

`هات هدف` (not in the prelude). Types: `آلة { أرم٦٤ س٦٤ أرم٣٢ ريسك٣٢ واسم٣٢ }`, `نظام_تشغيل { ويندوز لينكس ماك من_غير_نظام }`, `خلفية { أصلية سي }`, `طرف { صغير كبير }`. Constants (`@مدمج`, filled by the compiler from the target descriptor): `الآلة الخلفية النظام الطرف اللوحة المعالج`, the capabilities `فيه_نظام فيه_لوحة فيه_ملفات فيه_جهاز_خرج فيه_استيراد فيه_تجميع فيه_مقاطعات فيه_عشري فيه_عشري٦٤ فيه_قسمة فيه_مكتبة_نظام`, `أكبر_ذرّية الأنوية` from the descriptor, `الذرّيات: طريقة_ذرّيات { عتاد مقاطعات قفل_عتاد }`, and `عرض_المؤشر = @حجم(مقاس)`. The rules are in part 4 §23.

The library's system layer runs on surfaces (part 4 §23.4): `نظام`, `ذاكرة` and `نظام.ملفات` talk to the surface `نظام.مضيف` (17 `مضيف_…` elements and `وسيطات_مضيف`) and its alternatives `نظام.ويندوز` and `نظام.لينكس`; `نظام.لينكس` talks to the surface `نظام.نواة_لينكس` (syscall numbers and the `stat` layout by machine, with the raw `نداء٠..٦` layer shared). The UTF-8/UTF-16 converter lives in `ترميز`. No module outside `نظام/` imports a specific system module or contains `بره`.
