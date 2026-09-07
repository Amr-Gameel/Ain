# عين — Part 4: Semantics

## 1. Types

### 1.1 Primitive types

| Type | Size / alignment | Notes |
|---|---|---|
| `ص٨ ص١٦ ص٣٢ ص٦٤` | 1/2/4/8 | two's complement |
| `ط٨ ط١٦ ط٣٢ ط٦٤` | 1/2/4/8 | unsigned; `بايت` = `ط٨` |
| `مقاس` / `فرق` | pointer-sized (8 on all first targets) | `usize` / `isize`; distinct types from `ط٦٤`/`ص٦٤` |
| `ع٣٢ ع٦٤` | 4/8 | IEEE 754; no implicit int↔float |
| `منطقي` | 1 | only `صح` (1) and `غلط` (0); no int↔bool |
| `حرف` | 4 | a Unicode scalar value (surrogates excluded) |
| `فاضي` | 0 | the unit type; its only value is `()`; a missing return type means `فاضي` |
| `نص` | 16 (`*ثابت بايت` + `مقاس`) | immutable UTF-8 view, no NUL terminator; `.طول` is bytes O(1) |

### 1.2 Composite types

| Syntax | Meaning | Representation |
|---|---|---|
| `[ن]ت` | fixed array, value type, copied on assignment | `ن × @حجم(ت)` inline |
| `[]ت` / `[]ثابت ت` | slice (mutable-through / read-only), bounds-checked | `{ *ت, مقاس }` two words |
| `*ت` / `*ثابت ت` | raw pointer, non-null, deref only inside `على مسؤوليتي` | one word |
| `*ت؟` | nullable raw pointer; `مفيش` is address 0 | one word (C nullable pointer) |
| `&ت` / `&ثابت ت` | reference, non-null, safe to dereference, auto-deref on `.` | one word |
| `ت؟` | optional | niche (all-zero) for pointers, references, slices, function pointers and `&أي`; otherwise `{ تاج: ط٨, قيمة: ت }` |
| `ت والا غ` | result = prelude `نتيجة[ت، غ]` = `نوع { يا تمام(ت) يا مشكلة(غ) }` | tag + payload (§6) |
| `(أ، ب)` | tuple = anonymous struct with fields `.٠ .١`; `()` is `فاضي` | C layout |
| `دالة(أ): ب` | function pointer, C-compatible | one word |
| `&أي صفة` | trait object | `{ *فاضي, *جدول }` two words |
| `نوع … { … }` | struct (§5) | C layout by default |
| `نوع … { يا … }` | tagged union (§6) | tag + largest payload |
| `اتحاد … { … }` | untagged union | C union |

Mutability of pointer-like types follows C: the unqualified form is writable-through and `ثابت` makes it read-only. `&س` on a `خلي` binding yields `&ثابت ت`; on a `حط` binding it yields `&ت`, which coerces to `&ثابت ت`.

### 1.3 Bindings and mutability

- `خلي` bindings are immutable; their fields cannot be assigned and no `&ت` (mutable reference) can be taken to them.
- `حط` bindings are mutable. `حط س: ت` without an initializer is legal; a definite-assignment flow check rejects any read before a write on every path.
- `ثابت` declares a compile-time constant (integers, floats, bools, chars, strings, `@حجم`, `@محاذاة`, `@إزاحة`, arithmetic on those, struct/array literals of constants). Constants have no address unless the compiler needs one.
- Parameters are immutable copies; `حط ن: ت` makes a mutable copy. Receivers: `ده` (immutable), `&ده` (mutable reference), `حط ده` (mutable copy; in year two, a consuming move).
- Shadowing is allowed only in an inner scope; redeclaring a name in the same scope is an error.
- Destructuring: `خلي (س، ص) = زوج` for tuples (full language).

### 1.4 Type inference

Local, bidirectional, one forward pass per function body. Signatures, fields, globals and `بره` declarations are always fully annotated. Inside a body the types of `خلي`/`حط` bindings, untyped literals, generic arguments (unified from argument types in عين-٠, from the expected type as well from stage 1), closure parameters (from the call site or assignment target) and array/struct literals are inferred. No inference crosses a function boundary, so every diagnostic points inside one function.

## 2. Integers

- `+ - * / % << >>` **trap** on signed/unsigned overflow, division by zero, `MIN / -1` and a shift count ≥ the bit width — in every build mode. The same program never means two different things. On arm64 this is `adds` + `b.vs` to a `brk`; on x64 `jo`.
- `@بلا_فحص` on a function or block turns the traps into two's-complement wrapping (defined, never undefined behaviour).
- `+% -% *%` always wrap; `+| -| *|` saturate; `@جمع_بفيض(أ، ب)` returns `(قيمة، فاض: منطقي)`.
- `/` truncates toward zero; `%` has the sign of the dividend (matches `sdiv`/`msub`). Signed `>>` is arithmetic.
- Comparing or combining two different integer types is an error unless one side is a literal or a lossless widening applies (§3).
- Untyped integer literals adopt the context type, default to `ص٦٤`, and must fit; a compile-time-known overflow (`(٢٥٥ زي ط٨) + ١`) is a compile error.

## 3. Conversions

The complete list of implicit conversions:

1. an untyped literal → any numeric type it fits;
2. lossless integer widening `ص٨→ص١٦→ص٣٢→ص٦٤`, `ط٨→ط١٦→ط٣٢→ط٦٤`, and `طN → صM` for `M > N` (`sxt`/`uxt`); `ع٣٢ → ع٦٤`;
3. `ت → ت؟`; `ت → ت والا غ` (as `تمام`) and `غ → ت والا غ` (as `مشكلة`) at return, assignment and argument positions — a compile error if `ت` and `غ` are the same type (write `تمام`/`مشكلة`);
4. `[ن]ت` lvalue → `[]ت`, `[]ت → []ثابت ت`, `&ت → &ثابت ت`, `*ت → *ثابت ت`, `*ت → *ت؟`, `&ت → *ت` (creating a raw pointer is safe; using it is not), `&[ن]ت → []ت`;
5. `&ت → &أي صفة` when `ت` implements `صفة`;
6. a named function or a capture-free closure → `دالة(…): …`.

Everything else needs `زي`:

| Cast | Rule |
|---|---|
| integer ↔ integer | truncates or sign/zero-extends bits, never traps; `@ضيّق(ت، س)` is the checked narrowing that traps |
| integer ↔ float | rounds toward zero; float → integer out of range traps |
| `منطقي → integer` | 0/1; the reverse is not allowed (use `≠ ٠`) |
| payload-less union ↔ integer | to the tag value; integer → union uses `النوع.من_رقم(ن): النوع؟` |
| pointer ↔ `مقاس`, pointer ↔ pointer, `دالة(…)` ↔ `*فاضي` | allowed; the result may only be dereferenced inside `على مسؤوليتي` |

`زي` binds tighter than arithmetic (`س زي ص٦٤ * ٢`).

## 4. Optionals and results

- `ت؟` holds `مفيش` or a value. `لو فيه س = تعبير { } والا { }` and `طول ما فيه س = تعبير { }` bind the value; `لو فيه س` alone rebinds an existing optional under its own name. `شوف` matches `فيه(س)` / `مفيش`.
- `س والا ق` yields the value or `ق` (right-associative, lowest precedence). `س والا { … }` runs the block, which must produce a `ت` or diverge (`رجّع`, `اخرج`, `وقّف`).
- `أكيد(س)` unwraps or traps with the source location.
- `ت والا غ` is the prelude type `نتيجة[ت، غ]`; `تمام(ق)` and `مشكلة(غ)` construct it. Errors are ordinary values with payloads: `نوع مشكلة_ملف { يا مش_موجود(مسار: نص) يا ممنوع يا نظام(كود: ط٣٢) }`. A payload-less error type costs one byte.
- Postfix `؟` on a `ت؟` in a function returning `ت٢؟` returns `مفيش` early; on a `ت والا غ` in a function returning `ت٢ والا غ٢` returns `مشكلة(غ٢.جاي_من(غ))` early. In عين-٠ the error types must be identical; from stage 1 the conversion trait `جاي_من[غ]` ("coming from": `طبّق جاي_من[مشكلة_ملف] على مشكلة_إعدادات { دالة جاي_من(غ: مشكلة_ملف): ده … }`) is applied automatically. The trait is not called `من` because `من` is a reserved word. Applying `؟` to an optional inside a result-returning function is an error — write `والا رجّع مشكلة(…)`.
- `ف() والا |غ| { … }` binds the error; `لو فيه ق = ف()` binds the success value and discards the error.
- A `ت والا غ` value that is neither used nor assigned is a **compile error** (`_ = ف()` to discard). Unused optionals are only a lint.
- There is no unwinding and no landing pad. `وقّف(نص)` prints the message and aborts the process (or calls the kernel's installed panic hook).
- `فاضي والا غ` functions return `فاضي` by falling off the end or by a bare `رجّع`; the lift to `تمام` is implicit.

## 5. Structs

```
نوع مستطيل {
    أصل: نقطة
    عرض: ع٦٤ = ١٫٠            // default field value
    ارتفاع: ع٦٤ = ١٫٠
}
```

- Value semantics: assignment and by-value passing copy the bytes. Structs larger than 16 bytes are passed by hidden pointer under the ABI; the callee cannot observe the difference because parameters are immutable.
- Literal `مستطيل { أصل: ن }` supplies the fields without defaults; `نقطة { س، ص }` is shorthand for `نقطة { س: س، ص: ص }`; `ده { … }` inside a `طبّق` builds `Self`.
- Fields are private to the module unless `للكل`. Methods live in `طبّق على النوع { }` blocks (any number, any module that owns the type or the trait — the orphan rule).
- `==` on structs requires `متساوي` (`@اشتق(متساوي)`); in عين-٠ `==` is defined only for primitives, pointers, `نص` (byte equality) and payload-less unions.
- Layout is C layout by default (§13); `@تخطيط(عين)` opts into field reordering.

## 6. Tagged unions (`نوع … { يا … }`)

```
نوع شكل {
    يا دايرة(نق: ع٦٤)
    يا مستطيل(عرض: ع٦٤، ارتفاع: ع٦٤)
    يا نقطة
}
نوع لون { يا أحمر = ١ يا أخضر = ٢ يا أزرق = ٤ }
```

- Payload fields are all named or all positional; patterns may bind positionally (`مستطيل(ع، ا)`) or by name (`مستطيل(عرض: ع، ارتفاع: _)`).
- Construction is qualified: `شكل.دايرة(١٫٠)`, `لون.أخضر`. In patterns the qualifier is optional because the scrutinee type is known.
- Layout: the tag first (the smallest integer that fits, or `@تمثيل(ط٨)`/`(ط٣٢)` to force), then the largest payload at its alignment. `@تخطيط(سي)` gives `struct { tag: ط٣٢; union { … } }` with a C-visible tag. `ت؟` and `ت والا غ` use the same rule (plus the pointer niche for `ت؟`).
- A payload-less union with explicit values converts to its integer with `زي`; `النوع.من_رقم(ن)` converts back checked.
- Recursive variants go through pointers: `يا عقدة(بعده: *عقدة؟)`.

`شوف` must be exhaustive; the compiler lists the missing variants (`ناقصك: مثلث، نقطة`). Arms are tried in order; guards (`لو`) do not count toward exhaustiveness. Lowering: a compare chain on the tag (a jump table when ≥ 4 arms from stage 1), then field loads.

## 7. Traits (`صفة`) and implementations (`طبّق`)

```
صفة مطبوع {
    دالة اطبع_في(ده، م: &مسودة)
    دالة نص_منه(ده، مخ: &أي مخصص): نص والا مشكلة_ذاكرة {   // default method
        حط م = مسودة.جديدة(مخ)
        ده.اطبع_في(&م)
        رجّع م.نص()
    }
}
صفة مكرر {
    نوع عنصر
    دالة بعده(&ده): عنصر؟
}
طبّق مطبوع على نقطة { دالة اطبع_في(ده، م: &مسودة) { م.ضيف("({ده.س}، {ده.ص})") } }
```

- A trait has required and default methods, associated types (`نوع عنصر`) and associated constants. `ده` in type position is the implementing type.
- `طبّق صفة على نوع { }` implements; `طبّق على نوع { }` adds inherent methods. Either side may be generic: `طبّق[ت: مطبوع] مطبوع على قايمة[ت] { }`.
- Orphan rule: at least one of the trait and the type must be declared in the current module.
- Operators map to traits (all trait and method names avoid keywords: the conversion trait is `جاي_من`, not `من`): `==` `≠` → `متساوي.يساوي`; `< > ≤ ≥` → `مقارن.قارن` returning `ترتيب`; `+ - * / %` → `جمع.اجمع`, `طرح.اطرح`, `ضرب.اضرب`, `قسمة.اقسم`, `باقي.باقي`; `س[ي]` → `فهرسة.عند`; `لكل` → `مكرر`; interpolation → `مطبوع`; hashing → `هاش`.
- `@اشتق(مطبوع، متساوي، مقارن، نسخ، هاش)` on a struct or union generates the obvious implementations in the compiler (no macros).
- Static dispatch is the default: a generic bound `[ت: مطبوع]` is monomorphized. `&أي مطبوع` is an explicit fat pointer `{بيانات، جدول}` whose vtable is emitted once per (type, trait); no vptr inside objects, no RTTI. Traits with generic methods are not object-safe. In return position, `أي مكرر` is an opaque static type (the caller cannot name it, the compiler knows its size; no heap).

## 8. Generics

- Monomorphization only: one native copy per instantiation, deduplicated by mangled name (`مسار.اسم$args`, UTF-8 hashed to ASCII for object files). No code is generated for an uninstantiated generic.
- Bounds are traits: `دالة أكبر[ت: مقارن](أ: ت، ب: ت): ت`; multiple bounds with `+`. Errors are reported at the definition, not at 400 lines of expansion. In عين-٠ bounds do not exist; generic bodies are re-checked per instantiation and errors point at the instantiation site (C++-style, bootstrap only).
- Inference: from argument types by unifying the outermost structure (`قايمة[ت]` against `قايمة[ص٣٢]`); from the expected type from stage 1. Explicit instantiation is `أكبر[ص٦٤](أ، ب)` and `قايمة[نص].جديدة(مخ)`.
- Generic bodies are stored as typed IR in the module interface, not re-parsed. No specialization, no higher-kinded types, no variadics.

## 9. Closures

- A closure literal is `دالة(س) = س * ٢` or `دالة(س: ص٣٢): ص٣٢ { … }`; parameter types are inferred from the call site or the assignment target when omitted.
- A closure that captures nothing has type `دالة(أ): ب` — a plain, C-compatible function pointer (this is the only closure form in عين-٠).
- A capturing closure has an anonymous struct type (its captures) plus a monomorphic call function. Captures are **by reference** by default and such a closure may not escape the frame: returning it, storing it in a struct or global, or passing it to a thread is a compile error (a syntactic check, the same rule as references, §9 of the memory model).
- `دالة(…) ياخد(س، ص) { … }` captures the listed variables **by value** (a copy, or a move for owning types in year two); a closure that takes everything it uses by value may escape. The environment lives inline in the closure value; a closure larger than two machine words that must escape to the heap is boxed only through an explicit allocator (`صندوق[ت].جديد(مخ، …)`).
- A closure passed to a generic parameter bounded by `دالة(أ): ب` is monomorphized and inlined — no indirect call. `&أي دالة(أ): ب` is the dynamic form (fat pointer).
- Closures never allocate.

## 10. Iteration

- `لكل ع في تعبير { }` over a range (`أ..ب`, `أ..=ب`), array or slice is lowered by the front end to an index loop even in عين-٠. `لكل ع، ي في س` also binds the index (value first, index second — the value is what you always want). `لكل &ع في س` binds a mutable reference to each element (`*ع = ٠`). `لكل _ في ٠..ن` repeats.
- From stage 1 any type implementing `مكرر` works: `لكل ع في م { … }` desugars to `حط مك = م.مكرر()؛ طول ما فيه ع = مك.بعده() { … }`, which after monomorphization and inlining is the same index loop. Ranges, slices, `قايمة`, `قاموس` (yielding `(مفتاح، قيمة)`), `نص.حروف()`, `نص.سطور()` implement it; `حوّل`, `صفّي`, `اجمع`, `لمّ` are lazy library adapters, not language.
- `لف` is the only loop that produces a value: `خلي س = لف { … اخرج ٤٢ }`.
- Labels: `الخارجية: لكل … { لكل … { اخرج الخارجية } }`.

## 11. Pattern matching

`شوف` is an expression. Patterns: `_`, literals (integers, chars, strings, bools), ranges `أ..=ب` of integers or chars, bindings, variants with one or more levels of sub-patterns, `فيه(س)`/`مفيش`, `تمام(س)`/`مشكلة(غ)`, tuples, `|` alternatives, `لو` guards. Struct patterns `نقطة(س: ٠، ص)` and slice patterns are stage 1. Exhaustiveness is checked for unions, optionals, results, bools and ranges of integers; a wildcard arm satisfies it.

## 12. Strings

- `نص` is an immutable UTF-8 view: `.طول` (bytes), `.مؤشر` (`*ثابت بايت`), `.عدد_الحروف()` O(n), `.حروف()` iterates Unicode scalars, `.بايتات()` is `[]ثابت بايت`, `س[أ..ب]` slices bytes (boundaries are the programmer's responsibility; `.قص(أ، ب)` validates). Literals live in `.rdata` and have static lifetime.
- There is no `+` on `نص`: concatenation allocates and must name its allocator through `مسودة` (the builder). Owned strings are `نص_مملوك` (from `مسودة.اقفل()`), raw bytes are `[]بايت`.
- Interpolation `"{س} {ع:.٢} {ن:x} {ك:ع}"` lowers at compile time to a fixed chain of `مطبوع.اطبع_في` calls into a fixed stack buffer (for `اطبع`) or the caller's `مسودة`; format specs are parsed into a static struct; there is no runtime format interpreter and interpolation itself never allocates.
- `سي"…"` gives a NUL-terminated `*ثابت بايت` for FFI; `.نسخة_سي(مخ)` makes one at runtime. Windows wide APIs go through the `نص.يونيكود١٦(مخ)` codec in the library — written and differential-tested first, because the compiler's own file I/O depends on it.

## 13. Memory and ownership model

**Year one: manual memory with allocators passed as values, `بعدين` for cleanup, and a small set of compiler-checked guard rails. No GC, no ARC, no RAII, no borrow checker.**

Why: a sound borrow checker is the largest single piece of a Rust front end and cannot sit on the Python stage-0 critical path; C++-style RAII needs copy/move constructors and hidden destructor calls, which is the complexity being replaced; ARC puts atomic traffic in interrupt handlers. Explicit allocators plus `بعدين` have an obvious lowering, work in a kernel with no heap, and make every allocation visible in the signature.

### 13.1 Rules enforced in year one (all cheap)

1. **Allocators are values.** Nothing in the language allocates. Every allocating library function takes an allocator (`&مخصص` in عين-٠, `&أي مخصص` from stage 1). `نظام.مخصص_عام` (size classes over `VirtualAlloc`/`mmap`), `ذاكرة.ساحة` (arena), `ذاكرة.مخزن` (fixed buffer), `ذاكرة.صفحات` (raw pages) ship in the library; a kernel supplies its own. There is no global implicit heap.
2. **`بعدين` / `بعدين لو مشكلة`** run LIFO at every exit of the enclosing block — fall-through, `رجّع`, `اخرج`, `كمّل` and `؟`. `بعدين لو مشكلة` runs only when the function exits with `مشكلة(…)`. A deferred statement may not `رجّع`. Lowering: the compiler copies the deferred statements inline at every exit; no runtime list, no landing pads.
3. **References are non-null and frame-bound in the cheap cases.** `&ت` is created safely and dereferenced safely. The compiler rejects returning a reference to a local or to a by-value parameter, storing one into a global, and capturing one in a closure that escapes (a one-scope syntactic escape check). Storing a reference in a struct field is allowed and *unchecked* (documented as programmer responsibility until the year-two checker); the debug allocator's quarantine and `0xAA` poisoning surface most dangling bugs immediately.
4. **Slices carry length**; indexing and slicing are bounds-checked and trap. `[]ثابت ت`, `&ثابت ت`, `*ثابت ت` are enforced read-only.
5. **No implicit copies of owning types**: a struct with a `سيب` or `نضّف` method is flagged by a lint when copied silently (year two makes it a linear move).
6. **Uninitialized memory** exists only as `@غير_مهيأ` or fresh allocations; reading it is `على مسؤوليتي`. `حط س: ت` without an initializer is checked for definite assignment.
7. **Debug allocator** (`ذاكرة.مخصص_مراقب`): quarantines and poisons freed blocks, records allocation sites, traps on double free, free of an unknown pointer, and use of quarantined memory; reports leaks at exit.

### 13.2 Year two (additive, never a rewrite)

- **Linear moves**: a type that implements `تنضيف` (or contains one) moves on assignment and by-value passing; the source becomes unusable and "استُخدم بعد ما اتنقل" is a compile error (a definite-assignment-style dataflow check). Plain data types stay copyable.
- **Opt-in destructors**: `طبّق تنضيف على قايمة[ت] { دالة نضّف(&ده) { … } }`. The compiler inserts `نضّف` at scope exit for owned locals that were not moved out — exactly the `بعدين` lowering, generated automatically. No copy constructors, no implicit copies of owning types, `نضّف` cannot fail. Kernel code that wants to stay fully manual simply does not implement `تنضيف`.
- **A local borrow checker** inside one function (iterator invalidation, aliasing `&ت` with `&ثابت ت`), then per-module opt-in whole-signature checking with explicit region names only where elision fails; arena region tagging for `ساحة`.
- Never: garbage collection, implicit reference counting (`عداد_مرجعي[ت]` is an ordinary library type built on `تنضيف`), copy constructors.

## 14. Constants and globals

`ثابت` is evaluated at compile time by a small evaluator over integers, floats, bools, chars, strings, `@حجم`/`@محاذاة`/`@إزاحة`, and struct/array literals of those. Top-level `خلي` (immutable, has an address) and `حط` (mutable) globals must have constant initializers; there are no static constructors. Cycles between `ثابت` initializers are errors; cycles between types and functions are legal.

## 15. Unsafe: `على مسؤوليتي`

Outside `على مسؤوليتي` the language guarantees: no null dereference, bounds-checked indexing and slicing, checked unwraps, defined integer overflow behaviour, exhaustive `شوف`, no reads of uninitialized locals, and (from year two) no use after move. Use-after-free through references and data races are **not** prevented in year one — ahead of C++, behind Rust, and stated honestly.

`على مسؤوليتي { … }` (an expression) or `على مسؤوليتي دالة …` unlocks exactly:

- dereferencing `*ت` / `*ثابت ت` and pointer arithmetic (`م + ن` moves by `ن` elements; `م.بايتات(ن)` by bytes);
- integer ↔ pointer and unrelated pointer ↔ pointer casts, `@اقلب`;
- reading an `اتحاد` field; reading `@غير_مهيأ` memory;
- calling a `بره` function not marked `@آمن`, calling a function declared `على مسؤوليتي دالة`;
- `@اقرا_متقلب` / `@اكتب_متقلب`, `@تجميع("…")`.

Volatile access for MMIO is spelled with the builtins, never elided or reordered: `@اكتب_متقلب(0x4000_0000 زي *ط٣٢، ١)`.

## 16. Layout and ABI attributes

- **Default struct layout is C layout**: declaration order, natural alignment, tail padding, never reordered. The same struct works for FFI, page tables, packet headers and on-disk formats with no annotation. `@تخطيط(عين)` opts into reordering for size.
- `@مضغوط`: alignment 1, no padding; taking `&` of a packed field wider than one byte is a compile error (no misaligned pointers escape); loads and stores are emitted byte-wise or unaligned as the target allows.
- `@محاذاة(ن)` on types, fields and globals (`@محاذاة(٤٠٩٦)` page tables, `@محاذاة(٦٤)` cache-line locks).
- `@تخطيط(شفاف)` on a single-field struct gives it the ABI of the field (newtypes).
- Tagged unions: tag first (smallest fitting integer or `@تمثيل(ط٨)`), payload union at the largest payload's alignment; `@تخطيط(سي)` = `struct { tag: ط٣٢; union }`.
- `ت؟` of a pointer, reference, slice, function pointer or `&أي` uses the all-zero niche, so `*ت؟` is exactly a C nullable pointer and `بره` functions may return it.
- `@حجم`, `@محاذاة`, `@إزاحة` are compile-time constants and may appear in array types: `[@حجم(رأس)]بايت`.
- Bit-fields (`ط٣٢ @بتات(٥)` under C layout, matching the target C compiler's packing) are year two.

## 17. Calling conventions and FFI

- One convention per target in year one, and `@نداء(عين) == @نداء(سي)`, so every عين function is callable from C and the stage-0 backend has exactly one call sequence to get right.
- **Windows arm64**: AAPCS64 as Microsoft ships it — `x0–x7`/`v0–v7` arguments, `x8` indirect result for aggregates > 16 bytes, aggregates ≤ 16 bytes in up to two `x` registers, HFAs ≤ 4 in `v` registers, larger aggregates copied by the caller and passed by pointer, `x18` reserved and never touched, `x29` frame pointer always set, `x30` link, 16-byte-aligned `sp`, no red zone, varargs always in `x` registers. **Windows x64**: `rcx rdx r8 r9`, `xmm0–3`, 32-byte shadow space, aggregates > 8 bytes by pointer. SysV on Linux/macOS later, Apple's arm64 variant (varargs on the stack) with the macOS port.
- Slices are two words, `ت؟` and `ت والا غ` are ordinary C structs under these rules (`ص٣٢؟` is 8 bytes → one register).
- Stack probes for frames > 4 KiB are self-emitted (no CRT). `.pdata/.xdata` unwind codes from stage 1 (needed for Windows stack walking and the debugger).
- `بره "kernel32" { … }` emits PE import-directory entries directly — no import libraries; each function gets an IAT slot called through `adrp/ldr/blr`. On Linux/macOS the library name maps to `.so`/`.dylib`.
- `@اسم("WriteFile")` sets the link symbol so the identifier on the line stays Arabic; bare Latin identifiers are also allowed. `@تصدير` adds a function to the PE export table (with its `@اسم` or a hashed name). `@نداء(سي)` is the default inside `بره`; `@نداء(مقاطعة)` saves all volatile registers and returns with `ERET`/`IRETQ`; `@نداء(نواة)` is the kernel's own convention; `@بدون_مقدمة` (naked) requires an `@تجميع` body. `@قسم("…")` and `@محلي_للخيط` place globals.
- `بره` signatures must be FFI-safe: fixed-width integers, `مقاس`/`فرق`, floats, `منطقي` (as a byte), raw pointers, `*ت؟`, C-layout structs, function pointers, `@تمثيل(ط٣٢)` payload-less unions, `...` varargs. `نص`, slices, references, non-pointer optionals and results are rejected at the boundary. Calling a `بره` function requires `على مسؤوليتي` unless the declaration carries `@آمن`.
- `@تصدير` functions may be called by C exactly like `بره` functions are called by عين; `نص` arguments must be split into pointer and length by hand.

## 18. Modules and visibility

- One file = one module; the module path is the file path relative to the package root with `/` → `.` (`نظام/ملفات.عين` → `نظام.ملفات`). No module header, no header files.
- Everything is private to its module unless `للكل`. `هات نظام.ملفات` brings the module in under its last segment (`ملفات.افتح`); `هات … باسم اسم` renames; `هات من نظام.ملفات { افتح، اقفل }` imports items unqualified.
- Resolution order: the package root, the standard library, then the dependency directories listed in the package file `عين.حزمة`.
- Whole-program compilation in year one (all files in one invocation, cross-module inlining); two-pass name resolution (declarations first, bodies second); cycles between modules are legal for types and functions, illegal for constant initializers.
- Symbols are mangled as `مسار.اسم$args` and hashed to ASCII for object files; `@اسم` overrides.
- The prelude (`اطبع اكتب اطبع_خطأ وقّف اتأكد أكيد نتيجة تمام مشكلة قايمة قاموس مسودة مخصص نظام ذاكرة`) is imported into every module and may be shadowed.

## 19. Entry point and process model

- The program starts at `دالة ابدأ()`, which may return `فاضي` (exit 0), `ص٣٢` (the exit code) or `فاضي والا غ` (an error is printed through `مطبوع` and the process exits 1).
- The compiler emits the entry stub: on Windows it fetches the standard handles, calls `ابدأ`, runs its pending `بعدين`s, then `ExitProcess`. There is no CRT dependency on any target.
- Freestanding builds (`عين ابني --بدون_نظام`) emit no entry stub; the kernel names its own entry symbol with `@تصدير @اسم("_start")` and supplies its own allocator and panic hook.
- Command-line arguments and environment are library calls (`نظام.وسائط(مخ)`, `نظام.بيئة("اسم")`); `نظام.اطلع(كود)` exits after running no deferred statements.
- Tests: functions marked `@اختبار` are collected by `عين اختبر` and fail on `وقّف` or a false `اتأكد`.

## 20. Evaluation order

- Operands, function arguments, struct-literal fields and array elements are evaluated in **source (logical) order** — first typed, first evaluated. In an RTL rendering that is right-to-left.
- `و` and `أو` short-circuit; `والا` evaluates its right operand only when the left is `مفيش`/`مشكلة`.
- Assignment evaluates the target place first, then the value, then stores; compound assignment reads the place once.
- Method calls evaluate the receiver, then the arguments.
- Deferred statements run in reverse order of registration at each scope exit; `بعدين` inside a loop body runs at the end of each iteration.
- `شوف` arms are tested in order; the first match wins; guards are evaluated only when the pattern matches.
- Integer traps, bounds traps and `وقّف` abort immediately without running `بعدين` (there is nothing to unwind into); the panic hook may choose to `نظام.اطلع`.

## 21. Concurrency direction (not year one)

Nothing in the language. The library provides OS threads (`خيوط.شغّل` / `خيط.استنى` over `CreateThread`), atomics as intrinsics (`@ذرّي_زوّد`, `@ذرّي_اقرا`, `@ذرّي_اكتب`, `@ذرّي_بدّل_لو` on `ldaxr/stlxr`/`ldadd` and `lock`-prefixed x64 ops) wrapped in `ذرّي[ت]`, `قفل` (mutex), `إشارة` (condition variable), `قناة[ت]` (channel) — the same primitives over spinlocks and IRQ masking for kernels. Year two adds the `ابعت`/`شارك` marker traits checked at `خيوط.شغّل`. If `async` ever lands it is a pure compile-time state-machine transform with user-supplied executors, so a kernel can drive it from interrupts. No green threads, no runtime scheduler.

## 22. Gender policy

Keywords and library names are gender-invariant masculine imperatives or adjectives (`رجّع`, `كمّل`, `فاضي`, `موجود`). `دي` is never a keyword. Diagnostics choose `ده`/`دي` from the type name's ending so that messages read as Egyptian: "النوع ده مش بيطبّق مقارن", "القيمة دي مش مستخدمة".
