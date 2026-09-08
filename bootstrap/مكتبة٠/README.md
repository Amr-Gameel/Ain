# `مكتبة٠` — the عين-٠ prelude, written in عين-٠

> **This library is frozen (decision D-13).** It is part of the bootstrap: it is
> pinned to the عين-٠ subset because *stage 0 parses every file in this
> directory on every build*, so a single `صفة` here stops `examples/أهلا.عين`
> from compiling. Change it only to fix a bug.
>
> The library that grows with the language is **`مكتبة/` at the repository
> root** — that is where traits, closures and everything else outside عين-٠
> belong, and it is what the عين compiler uses by default. The two started
> identical; `مكتبة/README.md` lists what has diverged since.

This directory is the stage-0 standard library (Part 6 §4, Part 7). It is
ordinary عين-٠ source: `ain/prelude.py` lexes and parses every `**/*.عين` file
here before user code, the checker collects the modules first, and the public
names listed in `types.PRELUDE_NAMES` go into every module's universe scope
(Part 4 §18).

Nothing here has been compiled yet — the lexer, parser, checker and code
generator are being written in parallel. Every line was written against
Part 2 (lexical), Part 3 (grammar) and Part 6 (subset) by hand; §6 below lists
the exact compiler behaviour this source assumes, so a stage that disagrees can
say so on the thread instead of silently mis-compiling the library.

Do not add anything to this directory that is outside عين-٠ (no `صفة`, no
capturing closures, no tuples, no `أي`, no `@اشتق`, no format specifications
beyond `x`).

---

## 1. Files, modules and dependencies

| File | Module | Depends on |
|---|---|---|
| `نواة.عين` | *(prelude root)* | — |
| `ذاكرة.عين` | `ذاكرة` | `نظام.ويندوز` |
| `نص.عين` | `نص` | `نظام.ويندوز`, `قايمة`, `ذاكرة` |
| `قايمة.عين` | `قايمة` | `ذاكرة` |
| `قاموس.عين` | `قاموس` | `ذاكرة` |
| `رياضيات.عين` | `رياضيات` | — |
| `نظام/ويندوز.عين` | `نظام.ويندوز` | — |
| `نظام/ملفات.عين` | `نظام.ملفات` | `نظام.ويندوز` |
| `نظام.عين` | `نظام` | `نظام.ويندوز`, `نظام.ملفات`, `ذاكرة` |

The graph is acyclic. `ذاكرة`, `قايمة`, `قاموس` and `نص` never `هات` anything but
`نظام.ويندوز`: `مخصص`, `قايمة`, `قاموس`, `مسودة`, `ذاكرة` and `نظام` are in the
universe scope, and methods are found through the receiver's *type*, not through
an import.

**No file ever writes `هات نص`.** `نص` is a built-in type name; importing the
module of the same name would shadow the type. `نظام.ويندوز` therefore carries
its own private UTF-8 decoder instead of borrowing `نص`'s.

`رياضيات` is **not** in the universe scope (it is not in `PRELUDE_NAMES`), so
user code writes `هات رياضيات`, exactly as the golden programs do. Same for
`نظام.ملفات` (`هات نظام.ملفات باسم ملفات`).

---

## 2. Public items, module by module

### `نواة.عين` — the prelude root

```
عام نوع نتيجة[ت، غ] { يا تمام(ت) يا مشكلة(غ) }
عام نوع مشكلة_ذاكرة { يا خلصت }
عام نوع فيض[ت] { عام قيمة: ت ، عام فاض: منطقي }
@مش_بترجع عام دالة وقّف(رسالة: نص)
عام دالة اتأكد(شرط: منطقي، رسالة: نص)
```

`اطبع`, `اكتب`, `اطبع_خطأ`, `أكيد`, `فيه`, `مفيش`, `تمام`, `مشكلة`, `ترتيب` and
`مدى` are **not** declared here: they are compiler-known (ARCHITECTURE §9.2) or
pre-declared stage-1 names.

### `ذاكرة.عين`

```
عام نوع مخصص { عام سياق، احجز_خام، كبّر_خام، سيب_خام }
طبّق على مخصص { احجز[ت] احجز_واحد[ت] كبّر[ت] سيب[ت] سيب_واحد[ت] }
عام على مسؤوليتي دالة شريحة_من[ت](م: *ت، ن: مقاس): []ت
@مدمج عام دالة انسخ(هدف: *بايت، مصدر: *ثابت بايت، ن: مقاس)
@مدمج عام دالة املا(م: *بايت، قيمة: بايت، ن: مقاس)
@مدمج عام دالة صفّر(م: *بايت، ن: مقاس)
@مدمج عام دالة قارن(أ: *ثابت بايت، ب: *ثابت بايت، ن: مقاس): ص٣٢
عام حط صفحات: مخصص
عام نوع ساحة { }   طبّق على ساحة { جديد(أساس: &مخصص) ، مخصص(&ده): مخصص ، سيب_الكل(&ده) }
```

Private: `خام[ت]` (the `{مؤشر، طول}` shape `@فسّر` casts to a slice), `كتلة`,
`محاذي`, `صفحات_احجز/كبّر/سيب`, `ساحة_احجز/كبّر/سيب`, `ساحة_كتلة_جديدة`.

### `نص.عين`

```
طبّق على نص {
    بايتات() يساوي(س) قارن(س) دوّر(س) يبدأ_ب(س) ينتهي_ب(س) موجود(س) قلّم()
    اقسم_مرة(فاصل) حروف() سطور() حرف_عند(ي) يونيكود١٦(مخ)
    من_بايتات(ش)            // دالة مساعدة، من غير مستقبل
    من_يونيكود١٦(ش، مخ)     // دالة مساعدة، من غير مستقبل
}
طبّق على حرف { طول_بالبايت(ده) ، من_رقم(ن) }
طبّق على ص٦٤ { من_نص(س) }
عام نوع زوج_نص { عام الأول: نص ، عام التاني: نص }
عام نوع لفّاف_حروف { }  طبّق { بعده(&ده): حرف؟ }
عام نوع لفّاف_سطور { }  طبّق { بعده(&ده): نص؟ }
عام نوع مسودة { عام(قراءة) طول: مقاس }
طبّق على مسودة { جديد(مخ) ضيف(س) ضيف_بايتات(ش) ضيف_حرف(ح) ضيف_رقم(ن) نص() طول فضّي() سيب() }
```

Private: `خام_نص`, `من_مؤشر`, `مفكوك`, `فك`, `مسافة`.

### `قايمة.عين`

```
عام نوع قايمة[ت] { عام(قراءة) طول: مقاس ، عام(قراءة) سعة: مقاس }
طبّق[ت] على قايمة[ت] {
    جديد(مخ) احجز_سعة(ن) ضيف(ع) شيل() دخّل(ي، ع) شيل_من(ي)
    شريحة() دوّر(ع) موجود(ع) رتّب_ب(ف) فضّي() سيب()
}
```

`ق[ي]` is compiler-known (Part 6 §2.10) and is **not** declared here.
`كبّر` is private.

### `قاموس.عين`

```
عام نوع قاموس[م، ق] { عام(قراءة) طول: مقاس ، عام(قراءة) سعة: مقاس }
طبّق[م، ق] على قاموس[م، ق] { جديد(مخ) ضيف(م، ق) جيب(م) موجود(م) شيل(م) فضّي() سيب() }
```

`لكل (م، ق) في ج` is compiler-known; see §6.4 for the layout it must scan.

### `رياضيات.عين`

```
@مدمج عام دالة جذر(س: ع٦٤): ع٦٤
عام دالة مطلق(س: ع٦٤): ع٦٤
عام دالة أكبر[ت](أ: ت، ب: ت): ت
عام دالة أصغر[ت](أ: ت، ب: ت): ت
```

### `نظام/ويندوز.عين`

`عام بره "kernel32" { … }` with all eighteen bindings Part 6 §4 lists:
`GetStdHandle WriteFile ReadFile CreateFileW CloseHandle GetFileSizeEx
DeleteFileW GetFileAttributesW VirtualAlloc VirtualFree ExitProcess
GetLastError GetCommandLineW QueryPerformanceCounter Sleep IsDebuggerPresent
GetConsoleMode WriteConsoleW`, each with `@اسم("…")` and `@نداء(سي)` and an
Arabic identifier. Plus the Win32 constants (`مقبض_الإخراج`, `مقبض_غلط`,
`وصول_قراية`, `احجز_والزم`, the `خطأ_…` codes, …) and the codec:

```
عام دالة عدد_وحدات_يونيكود١٦(س: نص): مقاس
عام دالة اكتب_يونيكود١٦(س: نص، هدف: []ط١٦): مقاس
عام دالة عدد_بايتات_من_يونيكود١٦(ش: []ثابت ط١٦): مقاس
عام دالة اكتب_من_يونيكود١٦(ش: []ثابت ط١٦، هدف: []بايت): مقاس
عام دالة طول_سلسلة١٦(م: *ثابت ط١٦): مقاس
عام دالة طرفية(مقبض: *فاضي): منطقي
عام دالة اكتب_بايتات(مقبض: *فاضي، بيانات: []ثابت بايت): منطقي
عام دالة اكتب_وحدات(مقبض: *فاضي، ش: []ثابت ط١٦): منطقي
عام دالة اكتب_للمقبض(مقبض: *فاضي، بيانات: []ثابت بايت): منطقي
```

`اكتب_للمقبض` is the *only* place the library branches on the console
(Part 6 §4 *Decision*): `GetConsoleMode` succeeds → UTF-16 through
`WriteConsoleW`; otherwise the UTF-8 bytes go out unchanged through `WriteFile`,
which is what keeps the golden tests byte-comparable under redirection.

The codec is measure-then-fill (never allocating) so the console path can use a
`[١٠٢٤]ط١٦` stack buffer and `نص.يونيكود١٦` can size one allocation exactly.

### `نظام/ملفات.عين`

```
عام نوع مشكلة_ملف { يا مش_موجود يا ممنوع يا مسار_بايظ يا نظام(كود: ط٣٢) }
عام نوع ملف { عام مقبض: *فاضي؟ ، عام قياسي: ط٣٢ }
عام دالة افتح(مسار) اعمل(مسار) موجود(مسار) امسح(مسار)
عام دالة اقرا_كله(مسار، مخ) اكتب_كله(مسار، بيانات)
طبّق على ملف { اقرا(&ده، مخزن) اكتب(&ده، بيانات) حجم(ده) اقفل(&ده) }
```

### `نظام.عين`

```
عام حط مخصص_عمومي: مخصص
عام دالة وسيطات(مخ: &مخصص): []نص والا مشكلة_ذاكرة
@مش_بترجع عام دالة اطلع(كود: ص٣٢)
عام حط إدخال: ملف
عام حط إخراج: ملف
عام حط أخطاء: ملف
```

---

## 3. Design notes

**`مخصص` is a concrete struct** (Part 6 §4, ruling 15), so `ده.احجز_خام(…)` is a
function-pointer *field* being called, which by Part 3 §7.10 wins over a method
of the same name. The five generic helpers (`احجز احجز_واحد كبّر سيب سيب_واحد`)
are inherent methods over those fields.

**`ذاكرة.صفحات`** is one `VirtualAlloc(MEM_COMMIT|MEM_RESERVE, PAGE_READWRITE)`
per allocation and one `VirtualFree(MEM_RELEASE)` per free; `كبّر_خام` allocates,
copies and frees. Any `محاذاة ≤ ٤٠٩٦` is honoured because VirtualAlloc is
page-aligned.

**`نظام.مخصص_عمومي`** is free lists over `ذاكرة.صفحات`: eight power-of-two size
classes from 16 to 2048 bytes carved out of 64 KiB chunks, anything bigger goes
straight to `صفحات`. Blocks are class-aligned because a chunk is page-aligned and
every class divides 4096. Carved chunks are never returned to the OS, and the
allocator is not thread-safe — both acceptable for a disposable stage-0 compiler
and both stated here rather than discovered later.

**`ذاكرة.ساحة`** bumps inside chunks taken from its base allocator (64 KiB, or
more when one request needs it); `سيب_خام` is a no-op and `سيب_الكل` returns every
chunk at once. `ساحة.مخصص(&ده)` returns a `مخصص` **by value** whose `سياق` points
at the arena, so the arena must outlive it (Part 7 §6).

**`قاموس[م، ق]`** is open addressing with linear probing over three parallel
arrays of the same power-of-two capacity, growing at a 0.75 load factor.
`حالات[ي]` is `٠` empty / `١` occupied / `٢` tombstone; `مفاتيح[ي]` and `قيم[ي]`
are meaningful only when `حالات[ي] == ١`. Only the states array is zeroed, so a
generic `م`/`ق` with invalid bit patterns is never read uninitialized.

**`قايمة.رتّب_ب`** is insertion sort — stable, in place, and about twelve lines,
which is what a naive stack machine wants.

**Traps in the library.** `اتأكد` is used for the two index preconditions
(`قايمة.دخّل`, `قايمة.شيل_من`). Everything else reports failure as a value.

---

## 4. Deviations from Part 7 / Part 6, and why

The specification wins wherever ARCHITECTURE.md and it disagree. These are the
places where the *library* had to deviate from Part 7's full-language
signatures, all of them forced by عين-٠ itself:

| # | Item | Part 7 says | This library | Why |
|---|---|---|---|---|
| D1 | `مخصص.سياق` | `*فاضي` | `*فاضي؟` | `عام حط صفحات`/`مخصص_عمومي` need **constant** initializers (Part 4 §14) and neither has a context. `مفيش` is a constant; the address of a global is not something the const evaluator is specified to fold, and a `*فاضي` may not be null. |
| D2 | the three `_خام` members | `دالة احجز_خام(&ده، …)` | `دالة(*فاضي؟، مقاس، مقاس): (*بايت والا مشكلة_ذاكرة)` and the call form `ده.احجز_خام(ده.سياق، …)` | a function-pointer *field* gets no implicit receiver (Part 3 §7.10), so the context has to be an ordinary first parameter. This is what "`سياق: *فاضي` **plus** the three function pointers" means. |
| D3 | `نص.قارن(س)` | `ترتيب` | `ص٣٢` (memcmp sign, like `ذاكرة.قارن`) | `ترتيب` is pre-declared but stage 1 (ruling 24). |
| D4 | `نص.من_يونيكود١٦(ش، مخ)` | `نص_مملوك والا مشكلة_ذاكرة` | `[]بايت والا مشكلة_ذاكرة` | `نص_مملوك` needs `تنضيف`/ownership and is not in Part 6 §2.5's type list. The caller owns the bytes and frees them with `مخ.سيب(…)`; `نص.من_بايتات` turns them into a `نص`. |
| D5 | `مسودة.اقفل()` | `نص_مملوك والا مشكلة_ذاكرة` | not provided | same reason; Part 6 §4's `مسودة` list is `جديد ضيف ضيف_حرف ضيف_رقم نص طول فضّي سيب` and does not contain it. |
| D6 | `وقّف` / `اتأكد` | body-less, compiler-supplied | declared with a `@فخ()` body | `fn_decl` **requires** `fn_body` and `@مدمج` is documented as "code the generator supplies"; the checker is expected to intercept the call site and allocate the `PANIC`/`ASSERT` `TrapSite` (ARCHITECTURE §7), which makes these bodies dead code. They are correct-but-locationless if it does not. |
| D7 | `مسودة.طول` | `.طول` | an `عام(قراءة)` **field** kept in sync with the backing list | Part 7 §3 and `tests/programs/25_builder.عين` read `م.طول` with no parentheses. |
| D8 | `نظام.إدخال/إخراج/أخطاء` | "the standard handles as `ملف`" | `ملف { مقبض: مفيش، قياسي: ويندوز.مقبض_… }`, with `GetStdHandle` called lazily on first use | a global initializer must be a compile-time constant, and `GetStdHandle` is a runtime call. `ملف.قياسي` is `٠` for an ordinary file. |
| D9 | `ملفات.اقرا_كله` on OOM | `[]بايت والا مشكلة_ملف` | maps an allocator failure to `مشكلة_ملف.نظام(٨)` (`ERROR_NOT_ENOUGH_MEMORY`) | the signature has one error type and `؟` in عين-٠ needs identical error types. |
| D10 | paths | `نص`, unbounded | ≤ 519 UTF-16 units, else `مشكلة_ملف.مسار_بايظ` | the conversion buffer is on the stack, because `افتح`/`اعمل`/`موجود`/`امسح` take no allocator. |
| D11 | `نظام.وسيطات` | "whole `CommandLineToArgvW` split" | the same rules, implemented in عين-٠ over `GetCommandLineW` | `CommandLineToArgvW` lives in `shell32`, and Part 6 §4 binds `kernel32` only. Element 0 is the program path; the UTF-8 text is one permanent allocation from `ذاكرة.صفحات` made on the first call (Part 7 §8 *Decision*). |
| D12 | `رياضيات.مطلق` | "on `ع٦٤`/`ع٣٢` (and integers where meaningful)" | `ع٦٤` only | a generic `مطلق[ت]` would need `٠ - س` on an unsigned `ت`, which traps. `أكبر`/`أصغر` **are** generic. |
| D13 | `ص٦٤.من_نص` | `ت؟` | returns `مفيش` on overflow (`@ضرب_بفيض`/`@جمع_بفيض`), so `ص٦٤.MIN` written out is `مفيش` | a parse helper must not trap. |
| D14 | extern visibility | — | `عام بره "kernel32" { … }` | `extern_item` (Part 3 §1) has no `vis` slot, so the block carries it. |

Items **added** beyond Part 7's tables (harmless supersets, used internally):
`قايمة.احجز_سعة` (Part 7 §4 lists it, unmarked), `مسودة.ضيف_بايتات` (Part 7 §3
lists it), `قاموس.فضّي`, and all of `نظام.ويندوز`'s codec and constants.

---

## 5. What is *not* here

Part 7 items that are stage 1 or year two and are deliberately absent:
`نص_مملوك`, `نص.اقسم/قص/بدّل/كبّر/صغّر/نسخة_سي/عدد_الحروف`, `نص.لزّق`,
`ط٦٤.من_نص`, `ع٦٤.من_نص`, `مسودة.اقفل`, `قايمة.رتّب/اقلب/لفّاف`,
`قاموس.جيب_مرجع/لفّاف`, `مجموعة[ت]`, `طابور[ت]`, `صندوق[ت]`, `عداد_مرجعي[ت]`,
`ذاكرة.مخزن`, `ذاكرة.مراقب`, `ملفات.افتح_للكتابة`, `ملف.روح_ل`,
`نظام.اقرا_سطر`, `نظام.بيئة`, `نظام.عند_الوقف`, `وقت.*`, `عشوائي.*`,
`رياضيات.قوة/قرّب/أرضية/سقف`, `خيوط.*`, and every `صفة` in Part 7 §2.

`ترتيب` and `مدى[ت]` are pre-declared by the checker (`types.PRELUDE_NAMES`)
and map to `stage1_feature`; they are not declared here.

---

## 6. What this source assumes of the compiler

Each item is a place where a stage could disagree with the library. They are
listed so the disagreement surfaces as a thread, not as a mis-compile.

### 6.1 Intrinsics

* **`@فسّر` between a `{مؤشر، طول}` struct and a slice or `نص`.** عين-٠ has no
  syntax that builds a slice or a `نص` out of a pointer and a length, so
  `ذاكرة.شريحة_من`, `نص.بايتات`, `نص.من_بايتات`, `نص`'s private `من_مؤشر` and
  `مسودة.نص` all go through `@فسّر`. Both sides are 16 bytes with alignment 8.
  Every such use sits inside `على مسؤوليتي`. **This is the one primitive the
  library cannot express any other way** — if `@فسّر` will not do it, the
  checker must special-case `ذاكرة.شريحة_من` instead, and this README changes.
* **`@هاش(س)` returns `ط٦٤`** (`قاموس` casts it with `زي مقاس`).
* **`@جمع_بفيض` / `@ضرب_بفيض` return `فيض[ت]`** with fields `.قيمة` and `.فاض`,
  as `نواة.عين` declares them.
* **`@مش_مهيأ`** is accepted outside `على مسؤوليتي` for `[ن]بايت` and `[ن]ط١٦`
  buffers (Part 4 §13.1 rule 6).
* **`@مدمج`** is accepted on the five body-less declarations
  (`ذاكرة.انسخ/املا/صفّر/قارن`, `رياضيات.جذر`) and nowhere else.

### 6.2 Types and conversions

* Implicit conversion **chains** compose (ruling 42): `&ط٣٢ → *ط٣٢؟`,
  `&مؤقت[٠] : &ط١٦ → *ثابت ط١٦`, `[ن]ت → []ثابت ت`, `[]ت → []ثابت ت`.
* `&*م` on a `*ت` yields `&ت` (Part 4 §15) — `قايمة.رتّب_ب` passes
  `&*(م + ي)` to a `دالة(&ثابت ت، &ثابت ت): ص٣٢`.
* A function-pointer type may be written `دالة(…): (ت والا غ)`; the parentheses
  are there so the `والا` is unambiguously the *return* type.
* `ط٦٤`-wide constants fit `مقاس` (`مقبض_غلط = 0xFFFF_FFFF_FFFF_FFFF`).
* An array length may be a named `ثابت` (`[أقصى_مسار]ط١٦`).

### 6.3 Declarations

* `عام` before `بره "…" { … }` makes the extern items public.
* `طبّق على نص`, `طبّق على حرف` and `طبّق على ص٦٤` — inherent methods on
  built-in types — are how `س.يبدأ_ب(…)`, `حرف.من_رقم(…)` and `ص٦٤.من_نص(…)`
  exist. Methods must be reachable from the receiver's type without importing
  the declaring module.
* A generic method inside a non-generic `طبّق` (`مخصص.احجز[ت]`) and explicit
  instantiation at the call site (`مخ.احجز[ص٣٢](٤)`).
* A global `حط` may be initialized with a struct literal containing `مفيش` and
  **named functions** as function pointers (`ConstFnPtr`, ARCHITECTURE §3.4).
* `عام(قراءة)` fields are writable inside their own module.

### 6.4 Compiler-known forms over these types

* `ق[ي]` on `قايمة[ت]`: bounds-checked against the `عام(قراءة)` field `.طول`;
  the storage is `مؤشر: *ت؟` (`مفيش` while `سعة == ٠`).
* `لكل (م، ق) في قاموس[م، ق]`: scan `ي` over `٠..سعة`, take the slot when
  `*(حالات + ي) == ١`, bind `*(مفاتيح + ي)` and `*(قيم + ي)`. The three pointers
  are `مفيش` while `سعة == ٠`.
* `لكل ع في س` where `س` is `لفّاف_حروف` or `لفّاف_سطور` uses the structural
  `بعده(&ده): ت؟` rule (Part 4 §10).
* `==` and `<` on `نص`, and `==` on a type parameter, resolve per instantiation
  (Part 6 §2.4) — `قاموس`, `قايمة.دوّر` and `رياضيات.أكبر` depend on it.
* `اطبع` / `اكتب` / `اطبع_خطأ` are compiler-known and write with `WriteFile`.
  Note that Part 6 §4 *Decision* asks every write to `نظام.إخراج`/`نظام.أخطاء`
  to take the `GetConsoleMode` → `WriteConsoleW` path; the library does that in
  `ويندوز.اكتب_للمقبض`, and the code generator's own `اطبع` lowering
  (ARCHITECTURE §8: one `WriteFile`) does not. Arabic will therefore print
  correctly through `نظام.إخراج.اكتب(…)` and through the console only if codegen
  calls `ويندوز.اكتب_للمقبض` too. **Open point for the codegen owner.**

### 6.5 Imports the compiler itself needs

The trap routine and the entry stub need `WriteFile`, `IsDebuggerPresent` and
`ExitProcess` in the import directory. They are declared in
`نظام/ويندوز.عين`; if nothing reachable from user code calls them, the checker
still has to put them into `Program.imports()`.
