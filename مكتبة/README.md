# `مكتبة` — the عين standard library

This is **the** standard library: the one that grows with the language. It is
written in the whole language, not the عين-٠ subset, and the عين compiler
(`مترجم/`) uses it by default.

It is not the only one. `bootstrap/مكتبة٠/` is its frozen twin, pinned to عين-٠
because stage 0 parses *every file in its library directory* on every build, so
one `صفة` there breaks even hello world (roadmap decision **D-13**). The two
started byte-identical; §0 below is the complete list of what has diverged, and
that list is the only thing you need to read if you know `مكتبة٠` already.

**How the compiler finds this directory** (Part 4 §18), in order:

1. `--مكتبة <dir>` on the command line;
2. the environment variable `عين_مكتبة`;
3. `مكتبة/` **beside the compiler executable**;
4. `مكتبة/` in the executable's parent directory (for a `bin/` install).

Relative to the *executable*, never to the working directory — the compiler is
run from anywhere. If the directory that comes out of that order does not
exist, that is one loud error, not a hundred "unknown name" ones.

Every public item here whose name is a prelude name (Part 4 §18) lands in every
module's universe scope, first one wins. That is how `قايمة`, `مسودة`, `ترتيب`
and the traits below are reachable with no `هات` at all: **the library defines
the prelude, not the compiler.**

---

## 0. What differs from `مكتبة٠`

| # | Where | Change | Why |
|---|---|---|---|
| ن١ | `نواة.عين` | **`ترتيب`** is declared (`نوع { يا أصغر يا مساوي يا أكبر }`) with `ترتيب.قارن(أ، ب)`, `.اقلب()`, `.كرقم()` | Part 7 §1 puts it in the prelude; `مكتبة٠` could not have it (deviation D3 there) |
| ن٢ | `صفات.عين` (new) | the six prelude traits `مطبوع متساوي مقارن هاش جاي_من لفّاف`, the `هاشر` type, and **every implementation for a built-in type** | Part 7 §2 |
| ن٣ | `نص.عين` | `نص.يساوي` now takes `&ثابت نص` and `نص.قارن` returns `ترتيب` — and **both moved to `صفات.عين`** as the `متساوي`/`مقارن` implementations | Part 7 §3 says `قارن` returns `ترتيب`; and see §0.1 |
| ن٤ | `نص.عين` | `طبّق لفّاف على لفّاف_حروف` / `لفّاف_سطور`, and `مطبوع`/`متساوي`/`هاش` for `مسودة` | moved here from `مترجم/صفات/مكرر.عين`, which existed only because `مكتبة٠` could not hold a `صفة` |
| ن٥ | `قايمة.عين` | `لفّاف_قايمة[ت]` and `قايمة.لفّاف()`; and `مطبوع`/`متساوي`/`مقارن`/`هاش` for `قايمة[ت]` | Part 7 §4 lists `قايمة.لفّاف` |
| ن٦ | `قاموس.عين` | `مطبوع` for `قاموس[م، ق]` | Part 7 §2 |
| ن٧ | `ذاكرة.عين`, `نظام.عين` | **`مخصص` is a `صفة`**, not a struct of function pointers; `مخصص_صفحات`, `ساحة` and `نظام.مخصص_عام` implement it, and every `&مخصص` became `&أي مخصص` | Part 7 §6 — the struct was an عين-٠ workaround and `bootstrap/مكتبة٠` keeps it |
| ن٨ | `نص.عين` | `نص.اقسم(فاصل)` (a `لفّاف_قسمة`), `.عدد_الحروف()`, `نص_مملوك`, `لزّق(أجزاء، فاصل، مخ)` and `مسودة.اقفل()` | Part 7 §3, and Part 5 §17 needs all five |
| ن٩ | `نص.عين` | **`نص.اقسم_مرة` returns `(نص، نص)؟`**, not `زوج_نص؟` | Part 7 §3 says `(نص، نص)؟`; `زوج_نص` was the عين-٠ stand-in and stays declared for it. Part 5 §12 reads the pair with `فيه((مفتاح، قيمة))` |
| ن١٠ | `نواة.عين` | **`ترتيب` gets `مطبوع` from `@اشتق(مطبوع)`**, not from a hand-written impl | Part 4 §7: a payload-less variant derives to its own name, which is byte-for-byte what the hand-written one printed — `سجل-الاشتقاق` §5 |

Everything else is byte-identical to `مكتبة٠`, on purpose: the split was meant
to unblock growth, not to be a rewrite.

### 0.1 Why `نص.يساوي` and `نص.قارن` moved out of `نص.عين`

`نص` is a **built-in** type: it has no defining module. The orphan rule
(Part 4 §7) therefore allows `طبّق متساوي على نص` in exactly one place — the
module that declares the trait. And the method table is one table keyed by
(type, name), so `يساوي` cannot be both an inherent method in `نص.عين` and a
trait method in `صفات.عين`; the second registration is a duplicate.

So the two functions live in `صفات.عين` now, as the bodies of the `متساوي` and
`مقارن` implementations. `س.يساوي(&ت)` and `س.قارن(&ت)` are called exactly as
before — method lookup goes through the receiver's *type*, not through the
declaring file.

The signature change is the price: `يساوي` takes `&ثابت نص` rather than `نص`,
because generic code over `[ت: متساوي]` has to call it the same way for every
type, and a big struct must not be copied. `&"literal"` is not an lvalue, so
`س.يساوي(&ت)` needs `ت` to be a binding — `س == ت` is still the short way and
is compiler-known.

### 0.2 Which traits exist, and for which types

| trait | members | implemented for |
|---|---|---|
| `مطبوع` | `اطبع_في(ده، م: &مسودة)`; defaults `اطبعه(ده، مخ)` and `اطبع_زي_الكود(ده، م)` (what `@اشتق(مطبوع)` calls on inner values; only `نص` and `حرف` override it, to quote and escape) | `ص٨ ص١٦ ص٣٢ ص٦٤ فرق ط٨ ط١٦ ط٣٢ ط٦٤ مقاس منطقي حرف نص ع٣٢ ع٦٤`، `مشكلة_ذاكرة`، `ترتيب`، `نظام.ملفات.مشكلة_ملف`، `قايمة[ت: مطبوع]`، `قاموس[م: مطبوع، ق: مطبوع]`، `مسودة` |
| `متساوي` | `يساوي(ده، تاني: &ثابت ده)`; default `يختلف` | the same integers + `ع٣٢ ع٦٤ منطقي حرف نص`، `قايمة[ت: متساوي]`، `مسودة` |
| `مقارن: متساوي` | `قارن(ده، تاني: &ثابت ده): ترتيب`; defaults `أكبر_من أصغر_من أكبر_أو_يساوي أصغر_أو_يساوي` | every number + `حرف نص`، `قايمة[ت: مقارن]` (lexicographic) |
| `هاش` | `هاش(ده، ه: &هاشر)`; default `هاشه(ده): ط٦٤` | integers + `منطقي حرف نص`، `قايمة[ت: هاش]`، `مسودة` |
| `جاي_من[غ]` | `جاي_من(الأصل: غ): ده` | declared only — `؟` does not widen error types yet |
| `لفّاف` | `نوع عنصر`; `بعده(&ده): عنصر؟`; defaults `عد نطّ آخر حوّل صفّي راكم لمّ` | `نص.لفّاف_حروف`، `نص.لفّاف_سطور`، `نص.لفّاف_قسمة`، `لفّاف_قايمة[ت]`، `لفّاف_حوّل[ل، أ، ب]`، `لفّاف_صفّي[ل، أ]` |
| `مخصص` | `احجز_خام كبّر_خام سيب_خام` (`&ده`, in the vtable); generic defaults `احجز[ت] احجز_واحد[ت] كبّر[ت] سيب[ت] سيب_واحد[ت]` | `ذاكرة.مخصص_صفحات`، `ذاكرة.ساحة`، `نظام.مخصص_عام` |

Floating point **is** printable now: `طبّق مطبوع على ع٦٤` is one line
(`م.ضيف("{ده}")`), because value interpolation onto the *caller's* `مسودة` is
compiler-known (Part 4 §12) and rides the real float formatter — a `ع٣٢` prints
with `ع٣٢` precision, not as a `double`. Raw pointers are still not covered at
all: `*ت` is not a *named* type and `طبّق` wants a name in the target position,
so `طبّق[ت] مطبوع على *ت` cannot be written today.

**The two helpers the compiler calls by name.** `صفات.اطبع_في_مخزن[ت: مطبوع]`
and `صفات.اطبع_كائن_في_مخزن` are what `"{س}"` lowers to for anything that is
not a built-in: the compiler puts a fixed buffer on the caller's stack, hands
over its address and size, and the helper wraps a `مسودة` around it, calls the
`مطبوع` implementation and returns a view. They are found in **the module that
declares `مطبوع`**, so they travel with the trait; with the frozen `مكتبة٠`
they simply are not there and the old diagnostic stands. See
`مترجم/سجل-ربط-الصفات.md`.

`هاشر` is FNV-1a over 64 bits with a wrapping multiply (`*%`), fed byte by byte
from the low end so a hash does not depend on the machine.

Nothing here is derived: `@اشتق(مطبوع، متساوي، …)` is not implemented, so every
implementation above was written out by hand, one type at a time.

**`ذاكرة.مقفول` is why interpolation never allocates.** `مسودة.على_مخزن(ش)`
builds a `قايمة[بايت].على_مخزن(ش)` over memory it does not own, and that list's
allocator is `&ذاكرة.مقفول` — one that hands out nothing. Overflowing the buffer
therefore *fails* rather than growing: `فشل` goes up and `نظرة()` returns what
did fit. That is the whole mechanism behind Part 4 §12's "value interpolation
never allocates".

---

## 1. Files, modules and dependencies

| File | Module | Depends on |
|---|---|---|
| `نواة.عين` | *(prelude root)* | — |
| `صفات.عين` | `صفات` | `مسودة` and `مخصص` (through the universe scope) |
| `ذاكرة.عين` | `ذاكرة` | `نظام.ويندوز` |
| `نص.عين` | `نص` | `نظام.ويندوز`, `قايمة`, `ذاكرة`, and the traits (universe scope) |
| `قايمة.عين` | `قايمة` | `ذاكرة`, and the traits (universe scope) |
| `قاموس.عين` | `قاموس` | `ذاكرة`, and the traits (universe scope) |
| `رياضيات.عين` | `رياضيات` | — |
| `نظام/ويندوز.عين` | `نظام.ويندوز` | — |
| `نظام/ملفات.عين` | `نظام.ملفات` | `نظام.ويندوز` |
| `نظام.عين` | `نظام` | `نظام.ويندوز`, `نظام.ملفات`, `ذاكرة` |
| `طابور.عين` | `طابور` | `ذاكرة`, and the traits (universe scope) |
| `صندوق.عين` | `صندوق` | `ذرّيات`, and the traits (universe scope) |

*(This table predates the host surface: today the system layer goes through `نظام/مضيف.عين` and its per-system alternatives, and `ذرّيات`, `معدن`, `خيوط`, `وقت`, `هدف`, `عتاد`, `ترميز`, `ملك` have files of their own — see `docs/مرجع/٠٥-المكتبة.md`.)*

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
عام نوع فيض[ت] = (ت، منطقي)          // a **pair** here; a struct in مكتبة٠
@مش_بترجع عام دالة وقّف(رسالة: نص)
عام دالة اتأكد(شرط: منطقي، رسالة: نص)
```

`اطبع`, `اكتب`, `اطبع_خطأ`, `أكيد`, `فيه`, `مفيش`, `تمام`, `مشكلة`, `ترتيب` and
`مدى` are **not** declared here: they are compiler-known (ARCHITECTURE §9.2) or
pre-declared stage-1 names.

### `ذاكرة.عين`

```
عام صفة مخصص {
    دالة احجز_خام(&ده، بايتات، محاذاة)   // مطلوبة، في الجدول
    دالة كبّر_خام(&ده، قديم، ق، ج، محاذاة) // مطلوبة، في الجدول
    دالة سيب_خام(&ده، م، بايتات، محاذاة)  // مطلوبة، في الجدول
    احجز[ت] احجز_واحد[ت] كبّر[ت] سيب[ت] سيب_واحد[ت]   // افتراضية عامة
}
عام على مسؤوليتي دالة شريحة_من[ت](م: *ت، ن: مقاس): []ت
@مدمج عام دالة انسخ(هدف: *بايت، مصدر: *ثابت بايت، ن: مقاس)
@مدمج عام دالة املا(م: *بايت، قيمة: بايت، ن: مقاس)
@مدمج عام دالة صفّر(م: *بايت، ن: مقاس)
@مدمج عام دالة قارن(أ: *ثابت بايت، ب: *ثابت بايت، ن: مقاس): ص٣٢
عام نوع مخصص_صفحات { }   طبّق مخصص على مخصص_صفحات
عام حط صفحات: مخصص_صفحات
عام نوع مخصص_مقفول { }   طبّق مخصص على مخصص_مقفول   // كل طلب بيرجع «مشكلة»
عام حط مقفول: مخصص_مقفول
عام نوع ساحة { }   طبّق على ساحة { جديد(أساس: &أي مخصص) ، مخصص(&ده): &أي مخصص ،
                                    سيب_الكل(&ده) }   طبّق مخصص على ساحة
```

Private: `خام[ت]` (the `{مؤشر، طول}` shape `@فسّر` casts to a slice), `كتلة`,
`محاذي`, `ساحة.كتلة_جديدة`.

### `نص.عين`

```
طبّق على نص {
    بايتات() دوّر(س) يبدأ_ب(س) ينتهي_ب(س) موجود(س) قلّم()
    اقسم_مرة(فاصل) اقسم(فاصل) عدد_الحروف() حروف() سطور() حرف_عند(ي) يونيكود١٦(مخ)
    من_بايتات(ش)            // دالة مساعدة، من غير مستقبل
    من_يونيكود١٦(ش، مخ)     // دالة مساعدة، من غير مستقبل
    لزّق(أجزاء: []ثابت نص، فاصل، مخ): نص_مملوك والا مشكلة_ذاكرة   // مساعدة كمان
}
// «يساوي» و«قارن» في «صفات.عين» — تطبيق «متساوي» و«مقارن» على نص (§0.1)
طبّق لفّاف على لفّاف_حروف { نوع عنصر = حرف }
طبّق لفّاف على لفّاف_سطور { نوع عنصر = نص }
طبّق لفّاف على لفّاف_قسمة { نوع عنصر = نص }
طبّق مطبوع/متساوي/هاش على نص_مملوك
طبّق مطبوع على مسودة { }   طبّق متساوي على مسودة { }   طبّق هاش على مسودة { }
طبّق على حرف { طول_بالبايت(ده) ، من_رقم(ن) }
طبّق على ص٦٤ { من_نص(س) }
عام نوع زوج_نص { عام الأول: نص ، عام التاني: نص }
عام نوع لفّاف_حروف { }  طبّق { بعده(&ده): حرف؟ }
عام نوع لفّاف_سطور { }  طبّق { بعده(&ده): نص؟ }
عام نوع لفّاف_قسمة { }  طبّق { بعده(&ده): نص؟ }
عام نوع نص_مملوك { عام(قراءة) طول: مقاس }  طبّق { نص() سيب() }
عام نوع مسودة { عام(قراءة) طول: مقاس }
طبّق على مسودة { جديد(مخ) على_مخزن(مخزن: []بايت) ضيف(س) ضيف_بايتات(ش)
                  ضيف_حرف(ح) ضيف_رقم(ن) نص() نظرة() اقفل() طول فضّي() سيب() }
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
عام نوع مخصص_عام { }   طبّق مخصص على مخصص_عام
عام حط مخصص_عمومي: مخصص_عام
عام دالة وسيطات(مخ: &أي مخصص): []نص والا مشكلة_ذاكرة
@مش_بترجع عام دالة اطلع(كود: ص٣٢)
عام دالة عند_الوقف(ف: دالة(نص))
عام دالة عند_الطباعة(ف: دالة(ط٣٢، []ثابت بايت))     // من غير نظام بس
عام حط إدخال: ملف
عام حط إخراج: ملف
عام حط أخطاء: ملف
```

---

## 3. Design notes

**`مخصص` is a trait** (Part 7 §6), as the specification always said. The three
`_خام` methods are required, object-safe (they take `&ده`, so they enter the
vtable with no wrapper) and dispatched dynamically; the five typed helpers
(`احجز احجز_واحد كبّر سيب سيب_واحد`) are **generic default methods** copied in at
each call site, which is what lets them be called on `&أي مخصص` at all
(Part 4 §7). Every container here holds `&أي مخصص` — a two-word trait object.

The struct-of-function-pointers shape this file used to have was an عين-٠
workaround from before traits existed, and it still lives, frozen, in
`bootstrap/مكتبة٠/ذاكرة.عين`: **stage 0 builds `مترجم/` with that library**, so
the compiler's own sources cannot be converted while stage 0 is the bootstrap.
Measured cost of the switch, on a compiler built both ways over its own 38k
lines: **+3.6 % wall clock, +0.17 % image** (`مترجم/سجل-المخصص-والتنسيق.md` §3).

**`ذاكرة.صفحات`** is one `VirtualAlloc(MEM_COMMIT|MEM_RESERVE, PAGE_READWRITE)`
per allocation and one `VirtualFree(MEM_RELEASE)` per free; `كبّر_خام` allocates,
copies and frees. Any `محاذاة ≤ ٤٠٩٦` is honoured because VirtualAlloc is
page-aligned.

**`نظام.مخصص_عمومي`** is free lists over `ذاكرة.صفحات`: eight power-of-two size
classes from 16 to 2048 bytes carved out of 64 KiB chunks. Bigger blocks round up to
power-of-two classes from 4 KiB to 32 MiB taken from `صفحات`, and up to eight freed blocks
per class (64 MiB in all) are kept for the next request of that class instead of going back
to the OS; anything bigger goes straight to `صفحات`. Blocks are class-aligned because a chunk is page-aligned and
every class divides 4096. Carved chunks are never returned to the OS, and the
allocator is not thread-safe — both acceptable for a disposable stage-0 compiler
and both stated here rather than discovered later.

**`ذاكرة.ساحة`** bumps inside chunks taken from its base allocator (64 KiB, or
more when one request needs it); `سيب_خام` is a no-op and `سيب_الكل` returns every
chunk at once. `ساحة.مخصص(&ده)` returns a `مخصص` **by value** whose `سياق` points
at the arena, so the arena must outlive it (Part 7 §6). Now that `ساحة` **is**
an allocator, `&الساحة` is a trait object on its own and `.مخصص()` is only kept
so older call sites still read; it returns `&أي مخصص` pointing at the arena.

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
| ~~D3~~ | `نص.قارن(س)` | `ترتيب` | **`ترتيب`** | fixed here: `ترتيب` exists now (§0, ن١/ن٣). The deviation stands only in `مكتبة٠`. |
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

*Brought up to date 2026-10-13. The per-module reference with every signature is
`docs/مرجع/٠٥-المكتبة.md`; Part 7 (`docs/مواصفة/٠٧`, `docs/spec-en/07`) is the
authority.*

**No longer missing** (earlier versions of this section listed them): `ذاكرة.مخزن`
and `ذاكرة.مراقب`, `نظام.بيئة`, `نظام.مجلد_مؤقت`, `نظام.شغّل` and
its siblings, `نظام.عشوائي` (the system's cryptographic generator), all of `وقت`
(on Windows, Linux, macOS and — since this pass — WASI), `ذرّيات`, `معدن`,
`خيوط`, `قاموس.جيب_مرجع`, `قايمة.رتّب_ب`.

**Added in the 2026-10-13 pass** (golden programs in `مترجم/اختبارات/مكتبة/` and
`…/خيوط/`, suite `test_stage1_library`):

| Area | Items |
|---|---|
| `نص` | `قص`, `بدّل`, `كبّر`, `صغّر`, `نسخة_سي` |
| numbers | `ط٦٤.من_نص`; `ع٦٤.من_نص` — **correctly rounded** (bit-for-bit `strtod`/Python `float()`), reads `لانهاية`/`-لانهاية`/`مش رقم`, `٫`, and `0x` integers; no allocation |
| `رياضيات` | `أرضية`, `سقف`, `قرّب` (ties away from zero), `قوة(ع٦٤، ص٦٤)` (integer exponent), `قوة_صحيحة(ص٦٤، ط٣٢): ص٦٤؟` |
| `لفّاف` | `أول(ن)` (first *n*), `مرقّم()`, `بخطوة(خ)` — lazy, `ده` by value |
| `قايمة` | `رتّب()` (heap sort over `مقارن`, not stable), `اقلب()` |
| `قاموس` | `لفّاف()` over `(م، ق)` pairs |
| containers (prelude) | `مجموعة[ت]` (in `قاموس.عين`), `طابور[ت]` (`طابور.عين`, a ring-buffer deque), `صندوق[ت]`, `عداد_مرجعي[ت]` and `عداد_مرجعي_ذرّي[ت]` (`صندوق.عين`) |
| files | `ملف.روح_ل` (the position is a field of `ملف`, over `اقرا_عند`/`اكتب_عند` — no new surface element), `ملفات.افتح_للكتابة` (append), `نظام.اقرا_سطر` |
| `وقت` | `الساعة()`; on WASI the monotonic clock and sleeping (`clock_time_get`, `poll_oneoff`) |
| WASI | `ملفات.اقرا_مجلد` over `fd_readdir` |
| `خيوط` / `معدن` | `قفل_قراءة_كتابة[ت]`, `ورشة`; `قفل_دوّار.جوه(ف)` |
| testing (prelude) | `اتأكد_يساوي(أ، ب)`, `اتأكد_مشكلة(نتيجة)` |
| `عشوائي` (`عشوائي.عين`) | the seeded generator: `عشوائي.جديد(بذرة)`, `.رقم()`, `.بين(بداية، نهاية)` — xoshiro256** seeded through SplitMix64, judged against a Python transcription of the reference on every row (`مكتبة/13_عشوائي`, `test_stage1_library.test_seeded_generator`). Part 7 wrote `.في(أ..ب)`; `في` is a keyword and a range is not yet a value |
| `لكل` (compiler) | `لكل (ي، ع) في ل.مرقّم()` — the parenthesised form now destructures the tuple element of any array, slice, `قايمة` or iterator, not only a `قاموس` (`مدقق.لكل_أزواج`; program `مكرّرات/05_لكل_بأزواج`) |
| `نسخ` (prelude, `صفات.عين`) | the marker trait: `@اشتق(نسخ)` now writes the impl and the checker enforces it — no `تنضيف`, every field `نسخ`, generic types judged per instantiation (`مدقق.افحص_تطبيق_نسخ` / `اللي_مش_نسخ`); usable as a bound `[ت: نسخ]`. Suite `test_stage1_derive` (programs 13–16) |
| operator traits (prelude, `صفات.عين`) | `جمع طرح ضرب قسمة باقي` — `+ - * / %` and `+=`… on a user struct or union, bound by the checker to an ordinary call (`مدقق.حساب_بصفة`), implemented by every built-in number for bounds; `فهرسة[م]` — `س[ي]` as a place, `عند` for reads and `عند_متغير` once it is written (`مدقق.فهرسة_بصفة` / `رقّي_فهرسة`). Suite `test_operator_traits` |

**Still absent from Part 7:**

* **`قوة` with a fractional exponent**, and `ع٣٢` variants of the `رياضيات`
  functions: there is no logarithm or exponential yet. Part 7 §8 does not list
  `لوغاريتم`/`أس`; a `pow` built on them is only worth shipping correctly rounded
  to within 1 ulp (an fdlibm-class double-double `log`/`exp`), which has not been
  written.
* **`نص_مملوك` does not implement `تنضيف`** (Part 7 says "year two"); it is
  freed with `.سيب()` or wrapped in `ملك`.
* **`نص.من_يونيكود١٦`** still returns `[]بايت` rather than `نص_مملوك` (D4).

**Limits found while adding the above** (compiler-side, recorded so nobody
rediscovers them):

* ~~Interpolating `{س}` where `س`'s type implements both `مطبوع` and `تنضيف`
  ran `نضّف` twice.~~ Fixed in the compiler (2026-10-13, Part 4 §13.2): a trait
  method's by-value `ده` is a view of an owned value, so interpolation, `==`,
  hashing and `&أي صفة` borrow. The reference-counted types implement `مطبوع` now.
* `ياخد(س)` on an owned (`تنضيف`) value is now a **move into the closure**, and
  `خيوط.شغّل` / `شغّل_على` / `ورشة.شغّل` clean the thread's copy when it finishes
  (`خيوط/19_نقل_لخيط`). What still cannot be moved into a *detached* thread is a
  value that holds a reference: `عداد_مرجعي_ذرّي`, `قايمة` and every container
  carry `&أي مخصص`, which is not `مستقل` (Part 4 §21.2 — the checker cannot know
  the allocator outlives the thread), so such an owner still reaches a thread
  with `شارك()` from a reference captured inside a `طاقم`.
* ~~A reference returned from a guard is not tied to the guard's `سيب(ده)`.~~
  It is now (2026-10-13, Part 4 §13.2 rule 5): a reference returned from a
  `&ده`/`&ثابت ده` method borrows from the receiver, so it cannot be read after
  the guard is released or leaves scope, nor returned from the guard's function.
  `معدن.ماسك_دوّار.قيمة()` returns `&ت`; `خيوط.ماسك.قيمة()` is still `*ت`.
* ~~Float *literals* in source are not correctly rounded (`1.5e300` printed as
  `1.5000000000000004e+300`).~~ Fixed (2026-10-13): the lexer carries its own
  copy of `ع٦٤.من_نص`'s algorithm (`مترجم/عشري_حرفي.عين`), and a literal the
  context types `ع٣٢` is rounded once from the decimal.
* ~~`@فسّر` between `ط٦٤` and `ع٦٤` is refused by the wasm, 32-bit and RV64
  backends.~~ Not so (re-checked 2026-10-13): every row has taken it since
  M10-أ (the LIR's `ل_بتات`, `reinterpret` on wasm, a plain word move where
  floats are soft), at `-O0` and `-O1` — `كسور/85_تفسير_بين_الصحيح_والعشري`
  pins it on all rows. `نص.عشري_من_بتات` and `رياضيات.من_بتات` use `@فسّر` now.

`لفّاف`'s four original adapters take `ده` **by value**, so the source iterator
survives the call — which is what lets §21 walk the same `زوجي` four times;
`نطّ` keeps `&ده` because moving the original *is* its job
(`مترجم/سجل-المكرّرات-والاختبار.md`).

`مدى[ت]` is still pre-declared by the checker and not declared here; `ترتيب`
now *is* declared here (§0, ن١).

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
* **`@جمع_بفيض` / `@ضرب_بفيض` return whatever the prelude calls `فيض[ت]`** —
  the checker looks the name up in universe scope and instantiates it, so the
  *library* decides the shape. Here that is the **pair** `(ت، منطقي)`, which is
  what Part 4 §4 and Part 7 §1 promise for the full language and what Part 5
  §23 writes (`@جمع_بفيض(…).١`). `bootstrap/مكتبة٠/نواة.عين` keeps the struct
  with `.قيمة`/`.فاض` because عين-٠ has no pairs — and because `مترجم/` itself
  is built against `مكتبة٠` by **both** stages (D-15), its `محلل_لفظي.عين` goes
  on reading `.قيمة`/`.فاض` unchanged.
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
