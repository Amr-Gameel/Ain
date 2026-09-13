# S — Threads and shared-memory concurrency for عين (final design)

*Synthesis for Topic 2, 2026-09-13. Spine: `D-threads-embedded.md` (the judge's winner, `J-threads-1.md`). Grafted from `D-threads-minimal.md`: the binding/receiver reality (F1), the lexical-containment rule R-C2, the `[UNSAFE] "طبّق"` grammar delta, the fence equivalences, the cost-table form, the racy-twin oracle, the reopening clauses. Grafted from `D-threads-ergonomic.md`: the `إلغاء` token, the `_بمهلة` twins, `محلي_بس`, `سياسة_الطاقم`, the TSan-through-the-C-route oracle, the three hobbyist sentences, the rejected-names columns. Every must-fix in J §9 is repaired below and marked «repair n»; the four places where this document disagrees with the judge are marked «departure» with the reason. Tree read at HEAD `93b8b3b` (three site-only commits after `e2ad8a8`); every `file:line` below was re-opened today. Coherence with Topic 1 follows `J-cc-1.md` (the `@على(…) هات بديل` surface form, `مكتبة/هدف.عين`, `.هدف` files, `@مش_مدعوم`, `--كل_الأهداف`) and with Topic 3 follows `S-targets.md` (`نظام.معدن` as the board's host alternative, `ذرّيات` as the per-binary strategy key, the `@مدمج` requirement A-5). Nothing in the repository was modified.*

---

## 1. Decision summary (one page)

**The language gets exactly this and nothing more.**

1. **Five atomic intrinsics with the ordering as a bare name.** `@ذرّي_اقرا(م، ترتيب)`, `@ذرّي_اكتب(م، ق، ترتيب)`, `@ذرّي_زوّد(م، ن، ترتيب)`, `@ذرّي_بدّل(م، ق، ترتيب)` (exchange — the one addition to the spec's four), `@ذرّي_بدّل_لو(م، قديم، جديد، ترتيب)` (strong compare-and-swap, returns the value found) on `*ت` for integers, pointers and `منطقي`, inside `على مسؤوليتي`. The ordering is one of five identifiers — `مرتاح اكتساب إطلاق اكتساب_إطلاق متتابع` — resolved exactly as `@حاجز(كامل)` resolves its kind (`مترجم/مدقق.عين:10433-10452`, «النوع اسم مجرّد، مش قيمة»). There is **no ordering type** anywhere, so the prelude enum `ترتيب { يا أصغر يا مساوي يا أكبر }` (`مكتبة/نواة.عين:24`) keeps its one meaning. The memory model is C11's; `@حاجز` is unchanged and its four kinds finally get their C11 equivalences written down.
2. **One atomics strategy per binary**: `ذرّيات = عتاد | مقاطعات | قفل_عتاد`, a field of Topic 1's target descriptor derived from `أكبر_ذرّية`/`الأنوية`, overridable in `عين.حزمة` and by `--ذرّيات=`, `مقاطعات` refused on a multi-core descriptor. The lowering, never the library, reads it.
3. **`@محلي_للخيط`** on a top-level `حط`/`خلي` with a folded initializer, lowered to thread-pointer-relative access; the thread pointer's source is a descriptor field `مؤشر_الخيط` («repair 8»); in a kernel the copy is per-CPU.
4. **`&ثابت ده`** — the spec's own "first on the list of things to add" (`docs/spec-en/04-semantics.md:53`) — is pulled into year one («repair 1», option (a)). This is what makes every sync object a `خلي` binding, every child capture a `&ثابت`, and the marker table Vale's rule verbatim.
5. **Three structural marker traits** computed by the checker and usable only in bounds: `مبعوت` (may cross to another thread), `مشترك` (may be referenced from several threads at once), `مستقل` (a closure environment with no by-reference capture — the existing `إغلاقات_محبوسة` mark, `مترجم/مدقق.عين:11293`). A hand-written impl is `على مسؤوليتي طبّق مبعوت على ت { }` — one optional token before `طبّق` («repair 3»), the same prefix `دالة` already takes (`docs/spec-en/03-grammar.md:21`). Bounds combine with the existing `+` (`:25`).
6. **Two closure rules and one look-through.** A detached thread needs `مستقل`; a scoped child needs `مبعوت`, and a closure with by-reference captures is `مبعوت` only inside a `طاقم(…)` body and only for names the body itself captured from *outside* the `طاقم(…)` call (minimal's R-C2, «repair 2»); a closure nested inside a capturing closure captures the enclosing *environment*, so the checker looks through `ده` to the outer field (F4).
7. **`@بيستنى`** — a library-only attribute on blocking functions; a function reachable from a `@نداء(مقاطعة)` handler may not call one (rule H1). The one checker rule a kernel author gets that a desktop author never sees.

**The library gets three modules, by dependency.** `مكتبة/ذرّيات.عين` (loads in every build): `ذرّي[ت]` with a seq-cst default and named ordering twins, `علم`, `مرة_واحدة`, `كسول[ت]`, `حلقة[ت]` (the SPSC ring that needs no compare-and-swap), the `قافل[ت]` trait, `محلي_بس`, `استنى_شوية()`/`صحّي_المستنيين()`. `مكتبة/معدن.عين` (bare metal): `امنع_المقاطعات`/`استرجع_المقاطعات`/`افتح_المقاطعات`/`نام_لحد_مقاطعة` as `@مدمج` with a body per backend, `من_غير_مقاطعات(ف)`, `قفل_دوّار[ت]` whose guard saves the interrupt state, the `__ain_atomic_enter/exit` hook protocol. `مكتبة/خيوط.عين` (needs the `نظام.مضيف` surface): `خيط[ت]`, `حضّر`, `شغّل_على(&خ، مكدس، ف)`, `شغّل(مخ، خيارات، ف)`, the structured scope `طاقم` — *a function that joins* — with `سياسة_الطاقم` and an `إلغاء` token, the owning `قفل[ت]` with `جوه`, `منبّه`, bounded `قناة[ت]` with `على(مخزن)`, the ready-index `اختار` over untyped channel ends («repair 6»), `_بمهلة` twins, `عدد_المعالجات`, `سيب_الدور`, `لكل_متوازي`. `ورشة` and `قفل_قراءة_كتابة[ت]` have their names and signatures fixed and land after the first cut.

**The OS substrate** is twelve `مضيف_*` items added to Topic 1's surface `نظام/مضيف.عين` and to both alternatives (`ويندوز.عين`, `لينكس.عين`; `ماك.عين` when the Mac mini lands), with `ط٣٢` positive-errno results («repair 7»), plus two `@مدمج` builtins (`اعمل_خيط_خام`, `صورة_الخيط`) whose bodies each backend writes — the `نداء_نظام` precedent (`مكتبة/نظام/لينكس_arm64.عين:22-30`). A board's alternative `نظام.معدن` simply omits the thread items, so `خيوط.شغّل` on a board is `not-on-target` at the use site under Topic 1's rule, while `خيط[ت]`/`حضّر`/`طاقم_على` (which touch no host) work there; an RTOS package supplies an alternative that provides them. **`معدن`** is the primitives module and **`نظام.معدن`** is the board's host alternative *over* it — one rationale row settles J §4 (i) («repair 16»).

**Allocators.** `صفة مخصص` gains the supertrait `مشترك` (enforced — supertraits are parsed and not enforced today, `04-semantics.md:220`); `نظام.مخصص_عمومي` takes one uncontended-CAS lock word; the self-host build time is measured before and after, and minimal's `مخصص_مشترك` wrapper is the recorded fallback («repair 5»). This is the decision that lets a `قايمة[ت]` cross a thread at all.

**Process semantics.** A trap or `وقّف` on any thread ends the process after one thread wins a compare-and-swap election on `__ain_panicking`; `نظام.اطلع` is `exit_group`/`ExitProcess`; the per-thread `exit` lives only in the trampoline; `نظام.عند_الوقف` runs on the trapping thread while the others still run; returning from `ابدأ` ends every thread.

**Async** is not designed; five shapes are kept so nothing has to be undone (§2.12).

**Order of work** (§6): `&ثابت ده` → intrinsics + `ذرّيات` → `معدن` and the kernel spinlock on QEMU `-smp 2` → descriptor field → `@محلي_للخيط` → host substrate → `خيوط` → checker rules → allocator → oracles → spec. About 10 measured days, ≈ 52 conventional days, in two milestones: the language half before M10 (it is a D-11 item and Topic 3's M11 needs the `@مدمج` IRQ pair), the library half after Topic 1's surface binder.

**The three sentences a hobbyist needs** (Part 7 §9 opens with them): «افتح طاقم، شغّل فيه اللي انت عايزه، والطاقم مش بيرجع غير لما الكل يخلص»؛ «القفل بيملك بياناته — مفيش طريق للبيانات غير من جوه القفل»؛ «القناة بتبعت وبتستلم، و`اختار` بتستنى أي واحدة تجهز».

---

## 2. The design (final)

### 2.1 Atomics and the memory model

Signatures (all five gated by `على مسؤوليتي` exactly as `@اقرا_متقلب` is, `مترجم/مدقق.عين:10403-10406`):

```
@ذرّي_اقرا(م: *ت، ترتيب): ت
@ذرّي_اكتب(م: *ت، ق: ت، ترتيب)
@ذرّي_زوّد(م: *ت، ن: ت، ترتيب): ت                 // جيب وزوّد — بترجّع القديم
@ذرّي_بدّل(م: *ت، ق: ت، ترتيب): ت                 // بدّل — بترجّع القديم
@ذرّي_بدّل_لو(م: *ت، قديم: ت، جديد: ت، ترتيب): ت  // قارن وبدّل، قوي — بترجّع اللي كان موجود
```

- **A1 (operands).** `ت` is `ط٨ ط١٦ ط٣٢ ط٦٤ ص٨ ص١٦ ص٣٢ ص٦٤ مقاس فرق منطقي` or any pointer type (`منطقي` is a byte: C11 has `atomic_bool`, arm64 `ldaxrb`, x64 `lock cmpxchg` on a byte). Not `حرف`, floats, `ص١٢٨`, structs. `@ذرّي_زوّد` excludes pointers and `منطقي`. `م` may be `*ثابت ت` for `@ذرّي_اقرا` only.
- **A2 (ordering is a name).** The last argument is a bare identifier matched by folded key against the five names, the way `صنف_الحاجز` matches `@حاجز`'s kind (`مترجم/مدقق.عين:183-190`); anything else — a variable, a string, a path — is «`x`: مش ترتيب ذرّي» in the shape of `غلط_حاجز_مش_معروف` (`:1662-1668`). The word `ترتيب` in the signature is the *position*, as `نوع` is in `@حاجز(نوع)`; it never names a type or a value.
- **A3 (illegal combinations are compile errors, not UB).** `اقرا` accepts `مرتاح اكتساب متتابع`; `اكتب` accepts `مرتاح إطلاق متتابع`; the three read-modify-writes accept all five. «`إطلاق` مالهاش معنى على قراية».
- **A4 (CAS is strong).** `@ذرّي_بدّل_لو` returns the value found; success is `النتيجة == قديم`; LL/SC backends retry spurious failures inside the loop; the failure ordering is the success ordering with release stripped (C++17's single-order rule). There is no weak variant — one concept, not two.
- **A5 (alignment and width).** Natural alignment or undefined; a `@مضغوط` field is refused as an operand. Under strategy `عتاد`, `@حجم(ت)` may not exceed the descriptor's `أكبر_ذرّية` («٦٤ بت ذرّي مفيش على الهدف ده») — no M-profile core has `ldrexd`, RV32 has no 64-bit AMO (Topic 3's A-2); under `مقاطعات`/`قفل_عتاد` any width up to 8 bytes is legal because the bracket makes it so.
- **A6 (the model).** C11's, "no more and no less" (`docs/spec-en/04-semantics.md:444`): a release operation synchronizes-with an acquire operation on the same location that reads the value it (or a later RMW in its release sequence) wrote; `متتابع` operations and `@حاجز(كامل)` fences form one total order. Data races remain undefined and unchecked outside what §2.6–2.7 catch (`:357`).
- **A7 (no runtime orderings, anywhere).** There is no `ترتيب_ذرّي` enum and no method that switches on an ordering value: there is no optimizer before M10 (`docs/roadmap-en.md:603`), so such a switch would be a real branch on every atomic in a kernel's hot path — the opposite of «كود النواة ينفع يتوقّع من المصدر». `ذرّي[ت]` exposes the seq-cst default plus named twins for the pairs a kernel and the library actually write (§3.2); anything rarer is the intrinsic itself through `خام()`. F2 is struck everywhere: default parameter values *do* exist (`03-grammar.md:28`, `مترجم/اختبارات/وسائط/01_افتراضي.عين:1-2`), so the year-two `_بترتيب` form is `اقرا(&ثابت ده، ر: ترتيب_ذرّي = متتابع)` and waits for the optimizer to fold `شوف` on a constant argument, not for the grammar (O-15).

Why `بدّل` is the one addition: the lock's release (`بدّل(٠، إطلاق)` to learn whether a waiter must be woken — Zig's mutex, R2 §2.4) and the channel's close both want an exchange; it is one instruction on every ISA that has RMW at all (`swp`/`xchg`/`amoswap`) and a CAS loop on the rest. `نقّص`, `و_بتّي`, `أو_بتّي`, `إما_بتّي` are CAS loops written once in `ذرّيات.عين`; no more intrinsics.

### 2.2 `@حاجز` — what it means in C11 terms

Instructions unchanged (`مترجم/مولّد.عين:8830-8845`, `مترجم/خلفية/مشفر_س٦٤.عين:831-845`, `مترجم/خلفية/سي.عين:5157-5163`); one paragraph added to Part 4 §15 so the memory model is complete (minimal §2.2, adopted over embedded's "at least acquire/release" wording, which is wrong for `كتابة`):

- `@حاجز(قراءة)` is the C11 **acquire fence** (`dmb ishld` orders earlier loads before later loads *and* stores).
- `@حاجز(كامل)` is the **release fence and the seq_cst fence** (`dmb ish`, `mfence`, `fence rw,rw`).
- `@حاجز(كتابة)` is a **store-store barrier** (`dmb ishst`) for MMIO sequences; it is *not* a release fence, because a release fence must also order earlier loads. Code that means "release" writes `كامل` or uses an `إطلاق` store.
- `@حاجز(مترجم)` is the signal fence.

On x64 `lfence`/`sfence` are stronger than C11 needs on TSO and are kept; they are not wrong.

### 2.3 One atomics strategy per binary

`ذرّيات = عتاد | مقاطعات | قفل_عتاد` is a field of Topic 1's `وصف_الهدف` and a `.هدف` key; in the library `هدف.الذرّيات: طريقة_ذرّيات` (`نوع طريقة_ذرّيات { يا عتاد يا مقاطعات يا قفل_عتاد }`, a `@مدمج عام ثابت` like `هدف.الآلة`).

- **Derivation.** `عتاد` when `أكبر_ذرّية ≥ ٤` (arm64, x64, v7-M/v8-M, RV32 with Zalrsc, wasm32); `مقاطعات` when `أكبر_ذرّية == ٠` and `الأنوية == ١` (v6-M); `قفل_عتاد` when `أكبر_ذرّية == ٠` and `الأنوية > ١` (RP2040). A Zaamo-only RV32 core sets `ذرّيات = "مقاطعات"` in its own `.هدف` (AMOs without LR/SC cannot do `بدّل_لو`; a strategy is never mixed per operation).
- **Override.** `عين.حزمة`: `ذرّيات = "مقاطعات"`; CLI `--ذرّيات=`; `شغّل`/`اختبر` forward it with `--هدف` (they drop `--هدف` today, `مترجم/سواق.عين:1827-1837` — a bug fixed in passing).
- **Refusals.** `مقاطعات` with `الأنوية > ١` («`مقاطعات` مش سليمة على أكتر من نواة — portable-atomic's rule, R2 §2.10»); `عتاد` with `أكبر_ذرّية == ٠`; `قفل_عتاد` without the two exported symbols `__ain_atomic_enter`/`__ain_atomic_exit` (an undefined symbol at image time, refused by name).
- **What each means.** `عتاد`: the ISA table (§4.1). `مقاطعات`: every RMW, and every access wider than the word, is `امنع_المقاطعات; plain op; استرجع_المقاطعات`. `قفل_عتاد`: the same bracket around calls to `__ain_atomic_enter(): ط٣٢` / `__ain_atomic_exit(ط٣٢)`, which the board module exports (RP2040: mask IRQs, then spin on an SIO spinlock — the compiler never learns what SIO is). Loads and stores of at most word width are plain single-copy-atomic accesses under every strategy.
- The C witness prints `/* ذرّيات: … */` at the top of its header so the differential harness sees what it judged. Year one implements `عتاد` on arm64 and x64; the other two land with Topic 3's first board, exercised on `mps2-an385` via the C route with a fake `__ain_atomic_enter` that counts calls.

### 2.4 `@محلي_للخيط`

- **L1.** Allowed on a top-level `حط`/`خلي` whose initializer folds (the existing global rule, `04-semantics.md:326`); never on a `ثابت`, a field or a function; not with `@قسم` (the template has its own section on every format); the type must be an integer, float, `منطقي`, `حرف`, pointer, array or `@تخطيط(سي)` struct of those — no `تنضيف` types, since nothing runs at thread exit. Visibility rules unchanged.
- **L2.** One copy per thread, bit-copied from the template when the thread starts, never destroyed. Reading it from a closure running on another thread reads *that* thread's copy. In a freestanding image the "thread" is whatever owns the thread pointer — on a kernel, the CPU: **`@محلي_للخيط` is the per-CPU variable**, and a `@نداء(مقاطعة)` handler sees the copy of the CPU it runs on.
- **L3 (where the pointer comes from — «repair 8»).** A descriptor key `مؤشر_الخيط` («مؤشر الخيط» is the ELF TLS document's own term, *thread pointer*) with values `"tpidr_el0"` (Linux arm64, variant I), `"tpidr_el1"` (the arm64 kernel), `"teb"` (Windows: `x18`→TEB→`ThreadLocalStoragePointer[_tls_index]` on arm64, `gs:[0x58]` on x64), `"fs"` (Linux x64, variant II, `fs:0` holds its own address), `"gs"` (x64 freestanding), `"tp"` (RISC-V), `"دالة"` (call `__ain_tp()`, whose default body returns the global word `__ain_tls_base` the startup sets — Cortex-M, wasm32, and any target with no thread register). The hosted rows are shipped in `مترجم/أهداف/*.هدف`; a board's descriptor sets it explicitly. This replaces embedded's "if the image exports `__ain_tp`" — the `__ain_panic_hook` precedent it cited is a *runtime* slot check (`مترجم/بيئة_التشغيل.عين:437-449`), and an access sequence must be chosen at compile time.
- **L4.** `&` of a thread-local yields `&ت`/`&ثابت ت` of a type that is never `مبعوت` (§2.6), so it cannot cross a checked spawn; storing it and reading it from another thread is the rule-3 gap the language already declares (`04-semantics.md:318`).
- **L5 (the C route — «departure 1» from J §9 (4)).** The C emitter knows every `@محلي_للخيط` global, so it emits one `struct __ain_tls { … }` template and accesses `((struct __ain_tls*)__ain_tp())->x`; `__ain_tp()` is a per-arch inline-asm read of the register named by `مؤشر_الخيط`, and the C `_start` copies the template into a static main-thread block and sets the register (`arch_prctl(ARCH_SET_FS)` / `msr tpidr_el0`) before `ain_entry`; children get their copy from the library through `اعمل_خيط_خام`'s `tls` argument exactly as the native path does. About 60–80 lines in `سي.عين` next to the `_start` stub (`:803-813`), no `_Thread_local`, no libc, the same on static Linux and freestanding. On Windows the C route uses `_Thread_local` (clang supplies the `.tls` directory). The judge asked for a refusal by name on static Linux; the refusal is the fallback if this part of W-4 slips, and the corpus scores it as a refusal, never a differ.

### 2.5 `&ثابت ده` — pulled into year one («repair 1», option (a))

The receiver production becomes `receiver = "ده" | "&" "ده" | "&" "ثابت" "ده" | "حط" "ده"` (`03-grammar.md:29`). Rules:

- **R1.** A method with receiver `&ثابت ده` may be called on any place — `خلي` binding, `حط` binding, `&ثابت ت`, `&ت`, a parameter — and inside its body `ده` has type `&ثابت ده`: field assignment and `&ده.حقل` as `&ت` are refused («`ده` مرجع ثابت هنا»). The `immutable-borrow` refusal (`مترجم/مدقق.عين:1076-1082`, raised on receivers at `:12613-12617`) is raised only for `&ده` methods, as today.
- **R2.** A trait object `&أي ص` may be formed from an immutable place (a `خلي` binding or a `&ثابت ت`) iff every required method of `ص` takes `ده` or `&ثابت ده`; today every object is treated as mutable (`:12608-12612`), which stays true for objects formed from mutable places.
- **R3.** Interior mutability is the library's business: a sync type's `&ثابت ده` method reaches its state through `على مسؤوليتي` (`&ثابت ده.حالة زي *ط٣٢` is an unrelated-pointer cast the block already unlocks, `04-semantics.md:335`) and hands `&ت` to the payload the same way. That is `UnsafeCell`, in the one place UB is allowed to live.
- **R4 (D-15).** The compiler's own source stays عين-٠ and may not use `&ثابت ده` until a second seed exists; the library may, and does. The R-7 case: three compiler modules recorded wanting it (`04-semantics.md:53`), and without it every sync type must be a `حط` binding and every child must hold `&ت` — which admits `*ق = قفل[ت].جديد(٠)` through a shared reference (the whole-value overwrite the judge found in minimal). The fallback if W-0 slips is recorded in §10, not offered here.

### 2.6 Markers: `مبعوت`, `مشترك`, `مستقل`

Computed structurally by the checker, memoised per type id, coinductive through structs (a cycle through a struct is "assume yes", a cycle through a pointer is "no" — Rust's auto-trait rule); declared as three empty prelude traits in `مكتبة/نواة.عين` so they can be named in bounds and diagnostics.

| Type | `مبعوت` | `مشترك` |
|---|---|---|
| scalars, `منطقي`, `حرف`, `فاضي`, `نص`, function pointers `دالة(أ): ب` | yes | yes |
| `*ت`, `*ثابت ت`, `*فاضي` | **no** | **no** |
| `&ت` | **no** (a mutable reference aliases freely) | **no** |
| `&ثابت ت` | iff `ت: مشترك` | iff `ت: مشترك` |
| `[]ت` | iff `ت: مشترك` | iff `ت: مشترك` |
| `[]ثابت ت` | iff `ت: مشترك` | iff `ت: مشترك` |
| `[ن]ت`, `ت؟`, `أ والا ب`, tuples, structs, tagged unions | iff every component is | iff every component is |
| closure environment | iff every field is, **and** R-C2 holds for its by-reference fields | iff every field is |
| `&أي ص` | iff `ص` declares `مشترك` as a supertrait | same |
| `ذرّي[ت]`, `علم`, `مرة_واحدة`, `كسول[ت]`, `حلقة[ت]`, `قفل[ت]`, `قفل_دوّار[ت]`, `منبّه`, `قناة[ت]`, `طاقم[غ]`, `إلغاء` | yes (library `على مسؤوليتي` impls) | yes; `قفل`, `قفل_دوّار`, `حلقة`, `قناة`, `كسول` require `ت: مبعوت` |
| `قايمة[ت]`, `قاموس[م، ق]`, `مسودة`, `صندوق[ت]` | iff `ت: مبعوت` (library impl over their raw pointer; their `&أي مخصص` is `مبعوت` by M2) | **no** |
| a `@محلي_للخيط` global's reference | **no** | **no** |

- **M1.** A user type gets the markers structurally. To override: `على مسؤوليتي طبّق مبعوت على ت { }` — legal only with the prefix, only in the module that declares `ت` (the orphan rule, `04-semantics.md:142`), only with an empty body; without the prefix: «تطبيق `مبعوت` بالإيد وعد — اكتبه `على مسؤوليتي طبّق`». `مستقل` can never be implemented by hand. To opt *out* of a structural yes, add a field of type `ذرّيات.محلي_بس` (one `*فاضي؟`, the `PhantomData<*const ()>` trick).
- **M2.** `عام صفة مخصص: مشترك` (`مكتبة/ذاكرة.عين:16`), and supertraits become enforced at `طبّق` (today parsed and stored only, `04-semantics.md:220`). Consequences in §2.11.
- **M3.** A bound is checked at each instantiation with the call site as the span (`04-semantics.md:250`); the message names the offending field: «الإغلاق ده مش مبعوت: بيمسك «عدّاد» بالمرجع وهو بيتغيّر — حطّه في `ذرّي` أو `قفل`، أو خده بالقيمة بـ«ياخد(…)»».
- **M4 (what is not checked, stated honestly).** A reference *stored inside a value* that is captured by value (`ياخد(ر)` with `ر: &ثابت ص٦٤` pointing at a local of the current frame) crosses threads unchecked — the rule-3 gap `04-semantics.md:318` already declares for references in struct fields. The README's D-2 sentence gets its second half: «سباقات البيانات من خلال `حط` محلي ممسوك بالمرجع، أو مؤشر خام، أو نوع لخيط واحد، أو `استنى` من معالج مقاطعة — أغلاط ترجمة؛ ومن خلال مراجع متخزّنة جوه قيم — لأ».

### 2.7 Closure rules for threads and scopes («repair 2»)

The checker types a by-reference capture from the binding's mutability — `خلي` → `&ثابت ت`, `حط` → `&ت` (`مترجم/مدقق.عين:11242-11246`) — and marks the environment `محبوس` when any capture is by reference (`:11293`).

- **R-C1 (detached spawn).** `شغّل`, `شغّل_على`, `حضّر` require `ف: دالة(): ت + مبعوت + مستقل`: every capture by value (the spec's "must `ياخد`", `07-stdlib-core.md:226`, now a library bound) and nothing single-threaded inside. The diagnostic is the existing `closure-escapes` message with its `ياخد` note (`:1488-1496`) followed by the bound failure.
- **R-C2 (scoped spawn — the year-one `'scope`).** `طاقم.شغّل` and `لكل_متوازي` require only `+ مبعوت`. A closure literal `ك` with by-reference captures satisfies `مبعوت` iff (i) every capture is `مبعوت` by the table, and (ii) `ك` is lexically inside the body argument `ب` of a call to the prelude functions `طاقم`/`طاقم_على`, and every by-reference capture of `ك` resolves — through R-C3 — to a binding declared **outside** that call. Never a local of `ب`, never a local of a helper that received `&ثابت طاقم`, never a local of a child (grand-children root outside the same call; a child that opens its own nested `طاقم` roots its grand-children outside *that* call, which is sound because the nested scope joins first). Message: «الدالة دي ماسكة «س» بالمرجع من جوه الطاقم — اعلنها بره `طاقم(…)` أو خدها بالقيمة بـ«ياخد»». The checker knows the prelude names `طاقم`/`طاقم_على`; that is the whole special case, kept with minimal's honesty. Ergonomic's C3 (body-top-level locals admitted) is unsound — the body returns before the join — and embedded's C2 had no containment rule.
- **R-C3 (look-through, F4).** A closure nested in a capturing closure captures the enclosing closure's *environment* by reference (`مترجم/اختبارات/إغلاقات/08_متداخلة_وحلقات.عين:1-2`; `سجّل_حر` registers only locals of the current function, `مترجم/مدقق.عين:11201-11205`, and captured names are rewritten to `*ده.س`). For R-C1/R-C2 and the marker check the checker looks through `ده`: a mention of an outer *by-reference* capture is typed as that capture's own type (`&ثابت ت` stays `&ثابت ت`) and its root binding is the outer one; a mention of an outer *by-value* capture is a by-reference capture of an environment field (`&ت`, never `مبعوت`) and the message names the field and says «خدها بالقيمة بـ«ياخد» تاني». ~150–250 lines in `إغلاق_ماسك` (`:11221-11296`); none of the three proposals costed it.
- **R-C4.** The body `ب` runs on the calling thread and is an ordinary non-escaping closure: it may capture anything by reference, including `حط` locals — «الجسم على خيط `ابدأ`، يقدر يغيّر `مجموع`». `&ثابت طاقم[غ]` obeys the ordinary reference rule (`04-semantics.md:311`): it cannot be returned, stored or captured into an escaping closure, so a child cannot smuggle the crew out.
- **R-C5.** A `ياخد` capture copies in year one and moves for owning types in year two (`٠٤-الدلالة.md:279`); "use after send" becomes checkable then.

What R-C1..R-C5 prevent today: sending a raw pointer, a mutable reference, a `قايمة` of non-sendable elements or a single-threaded type to another thread through a checked spawn; mutating a plain local from two threads; a body-local or loop-local dying under a running child; blocking from an interrupt handler (H1). What they do not: two children deadlocking on one lock; overlapping `[]ت` sub-slices handed by value; the M4 stored-reference gap.

### 2.8 Spawn, join, exit, and the process

- **S1 (two spawn forms, one payload).** `حضّر(&خ، مكدس، ف)` writes the environment copy and the initial frame into caller storage and starts nothing — the core-start and RTOS payload. `شغّل_على(&خ، مكدس، ف)` = `حضّر` + `مضيف_اعمل_خيط`: the caller owns the control block `خ: خيط[ت]` and the stack slice. `شغّل(مخ، خيارات، ف)`: `مخ` supplies one allocation holding the block, the environment copy and (Linux) the TLS copy; the **stack is host memory** from `مضيف_احجز_مكدس(حجم)` (`mmap` + a `PROT_NONE` guard page on Linux; on Windows `CreateThread` reserves it, sized by `STACK_SIZE_PARAM_IS_A_RESERVATION`) and is returned by the joiner with `مضيف_سيب_مكدس`. A thread's stack is an OS object like the main thread's, which nobody allocates either; `مخ` names the only allocation that goes through an allocator. Returns `&خيط[ت]` («repair 11»).
- **S2 (Windows asymmetry, documented).** `شغّل_على` on Windows reads only `مكدس.طول` as the reservation and uses the slice for the block and environment; on Linux, RTOSes and kernels the slice *is* the stack (R2 §7.1).
- **S3 (join).** `خ.استنى(&ده): ت` joins once, moves the result out, and — for a `شغّل`-made thread — frees the block and stack; a second `استنى` traps («الخيط ده اتاستنى قبل كده»); `خ.خلص(&ثابت ده): منطقي` polls. Thread exit never touches its own stack: the joiner frees (R2 §6 rule 4).
- **S4 (no detach verb).** A thread never joined keeps its block and stack forever; a fire-and-forget thread puts `خيط[فاضي] { }` and a static stack in globals — the honest statement of that thread's lifetime («departure 2»: the empty struct literal replaces minimal's `ساكن` constant; field defaults are real (`مترجم/مدقق.عين:3957-3959`, `:5025`) and a second spelling for one value is against «كلمة واحدة، معنى واحد»; the rule that a literal may omit private defaulted fields from another module gets its test first, §6).
- **S5 (spawn failure is a value).** `مشكلة_خيط { يا مفيش_ذاكرة يا النظام_رفض(كود: ط٣٢) يا مكدس_صغير يا مفيش_مكان }` — `مكدس_صغير` when a caller-supplied stack is smaller than the TLS image plus 16 KiB; `مفيش_مكان` when `طاقم_على` runs out of caller blocks.
- **S6 (traps — one trapper wins).** `__ain_trap` gains an election: a compare-and-swap on the runtime word `__ain_panicking` (0 → 1, `اكتساب_إطلاق`). The winner writes the one stderr line and exits the process (`ExitProcess(3)` / `exit_group`, already what `__ain_exit` does: `مترجم/بيئة_التشغيل.عين:1136-1139`, `مترجم/خلفية/تشغيل_س٦٤.عين:648-652`, `مترجم/خلفية/سي.عين:822`) or calls the hook; a loser parks — `wfi` loop freestanding (`:428-449`), `مضيف_استنى_على` on a word that never changes when hosted. Nothing unwinds, no `بعدين` runs on any thread (`٠٤-الدلالة.md:462`), hence no lock poisoning — there is nothing to detect.
- **S7 (`نظام.عند_الوقف`).** When written, the hook runs on the trapping thread while the others keep running; it must not take a lock the trapping thread might hold; stopping other cores is the kernel's IPI business. Documented, not enforced.
- **S8 (`نظام.اطلع`, `ابدأ`).** Process-wide (`مكتبة/نظام/لينكس.عين:254-262` already uses `exit_group`); threads die where they stand; no `بعدين` anywhere (`04-semantics.md:422`). The per-thread `exit` (93/60) / `ExitThread` is used only inside `مضيف_اطلع_خيط`, which only the trampoline calls; there is no user-callable thread exit — returning from the closure is the exit. Returning from `ابدأ` ends every thread (Rust's rule); with `طاقم` this cannot happen by accident.
- **S9.** `اطبع` from two threads interleaves at `WriteFile`/`write` granularity; the runtime routines are reentrant (the trap table is `.rdata`, `مترجم/مولّد.عين:724`); the library adds no stdout lock — a kernel author wants the raw write. Installing `__ain_panic_hook` while another thread traps is a benign race on one word.

### 2.9 The structured scope `طاقم[غ]`

```
@بيستنى عام دالة طاقم[غ، ف: دالة(&ثابت طاقم[غ]): فاضي والا غ](مخ: &أي مخصص، ف: ف): فاضي والا غ
@بيستنى عام دالة طاقم_على[غ، ف: …](كتل: []خيط[فاضي]، مكادس: [][]بايت، ف: ف): فاضي والا غ
```

- **P1 (a function that joins — Leakpocalypse).** `طاقم(مخ، ف)` runs `ف(&ط)` on the calling thread, then joins every child spawned into `ط`, then returns — always, including when the body returned early with `؟`. There is no crew *value* whose cleanup joins: عين has no destructors, so a value-based scope would be the pre-1.0 Rust `JoinGuard` (R2 §2.1). Forgetting to join is impossible because there is nothing to forget.
- **P2 (children and errors).** Every child returns `فاضي والا غ`. Under the default policy `أول_مشكلة_توقّف` the first `مشكلة` stored (CAS on a slot) calls `الغي()`, every child is still joined, and that first `غ` is returned; `استنى_الكل` returns the first error after all finished without cancelling; `أول_نجاح` cancels the rest on the first `تمام`. A `تمام` from the body with a stored child error still returns the child error. `ط.سياسة(س)` before the first spawn.
- **P3 (spawn is from anywhere inside the crew — «departure 3» from minimal's owner rule).** `ط.شغّل(ك): فاضي والا مشكلة_خيط` may be called from the body or from any child (Rust's `Scope` is `Sync`, Trio and Kotlin allow it); the live count is atomic and can never reach zero while a caller exists, so the final join cannot race a late spawn. Minimal's reason for the owner rule — keeping `مخ` on one thread — is void once `مخصص: مشترك` (M2). Spawn failure is handled at the spawn site and does not cancel the crew.
- **P4 (cancellation is a token).** `ط.الإلغاء(&ثابت ده): &ثابت إلغاء` hands a token to library code that should not carry the crew's error type; `ط.الغي()`/`ط.اتلغى()` are the same flag; `إلغاء.استنى_الإلغاء()` blocks until it is raised; `اختار` accepts an `إلغاء` case; every blocking wait has a `_بمهلة` twin. Cooperative and explicit — C++20 `stop_token`, not Trio's implicit checkpoints, which need a runtime notion of "the current task".
- **P5.** A trap in any child ends the process (S6); no partial recovery, said in the doc comment.
- **P6.** `طاقم_على` takes caller storage so a kernel task or RTOS thread can open a crew with no allocator at all.

### 2.10 Lock, condition variable, channel, select

- **K1 (`قفل[ت]` owns its data).** `قفل[ت] { حالة: ذرّي[ط٣٢] = …؛ عام(قراءة) محمي: ت }` — zero = unlocked, so a lock is a legal global written as a struct literal. Access is `جوه(ف)` (documented form: lock, run `ف(&ت)`, unlock), `امسك(): ماسك[ت]`, `جرّب(): ماسك[ت]؟`, `ماسك.قيمة(): &ت`, `ماسك.سيب(ده)`. Writes to `محمي` from outside the module are impossible — `&س.محمي` yields `&ثابت` there (`04-semantics.md:142-143`); an unsynchronised *read* of `محمي` is a race the type system allows and `عين افحص` flags (lint `lock-bypassed`). Non-recursive, unfair (SRW's own words), no poisoning. A guard used after `سيب()` in the same frame is the rule-3 gap.
- **K2 (`منبّه`).** `استنى(&ماسك)` releases, sleeps, reacquires; `استنى_لحد(&ماسك، شرط)` loops on the predicate (futex and `SleepConditionVariableSRW` both wake spuriously, R2 §7); `استنى_بمهلة(&ماسك، ملي): منطقي`; `نبّه()`, `نبّه_الكل()`.
- **K3 (`قناة[ت]`).** Bounded, blocking, closable; `جديد(مخ، سعة)` or `على(مخزن: []ت)` (a caller ring buffer — kernels, boards, `[١٦]ص٦٤` on the stack in a test); `ابعت(ق): فاضي والا مقفولة`; `استلم(): ت؟` (`مفيش` = closed and drained, Go's semantics); `جرّب_ابعت`, `جرّب_استلم`, `ابعت_بمهلة`, `استلم_بمهلة`, `اقفل()`, `سيب()`. Internally a `ذرّيات.حلقة[ت]`, one `قفل[فاضي]` word, two `منبّه`s and a `علم`; no allocation after construction.
- **K4 (`اختار` — ready-index over untyped ends, «repair 6»).** `اختار(حالات: []حالة_اختيار): مقاس` with cases `استلام(&أي طرف_قناة)`, `إرسال(&أي طرف_قناة)`, `إلغاء(&ثابت إلغاء)`, `مهلة(ملي: ص٦٤)`; returns the index of one ready case (uniformly random among several, as Go and crossbeam); the caller then performs the typed `جرّب_*` on that channel and loops if it fails (the `poll(2)` discipline). Because the trait `طرف_قناة` carries no element type, one `اختار` may wait on a `قناة[ص٦٤]` and a `قناة[نص]` together. **Target implementation** («repair 13»): a waiter node on `اختار`'s frame linked into each channel's intrusive list under that channel's lock — the Linux `wait_queue` shape, no allocation; every `ابعت`/`استلم`/`اقفل` walks its list and wakes each node's word. The first cut may register on one process-wide wake word; the signature does not change. An empty case list traps; a list with no `مهلة` and nothing that can ever become ready blocks forever — documented. A `select` *statement* is a language question for the day `async` is (O-14).

### 2.11 Allocators under threads («repair 5»)

- `عام صفة مخصص: مشترك` (M2), enforced at `طبّق`. Reason: every container carries `&أي مخصص` (`مكتبة/قايمة.عين:5-9`), and a trait object is `مبعوت` only if the trait says so; without M2 no `قايمة` could ever cross a thread.
- `نظام.مخصص_عمومي` takes one lock word (`ذرّي[ط٣٢]`: CAS 0→1 on the fast path, release store on the way out, `مضيف_استنى_على` only when contended); the comment «المخصص ده مش آمن مع الخيوط» (`مكتبة/نظام.عين:11`) is replaced by the word. **The cost is measured, not argued**: the self-hosted compiler's build time before and after W-8 is the oracle; if it exceeds 2 %, the fallback is minimal's `خيوط.مخصص_مشترك { قفل: قفل[&أي مخصص] }` wrapper and `نظام.مخصص_عمومي` stays single-threaded and non-`مشترك` — the reopening clause of D-31. `bootstrap/مكتبة٠/نظام.عين:11` is frozen (D-13) and untouched.
- `ذاكرة.صفحات` is the OS and already `مشترك`. `ذاكرة.ساحة` and `ذاكرة.مخزن` implement `مشترك` under `على مسؤوليتي` with the documented contract «واحد بس يستعملها في الوقت الواحد — تتسلّم، ما تتشاركش» — a lie by fiat written into Part 7 §7 until year-two moves make it mechanical; the debug allocator `ذاكرة.مراقب` records the first thread that used the wrapped allocator (a `@محلي_للخيط` id) and traps on use from another one, so the lie is a debug-time trap. A per-thread arena is the fast path a hot thread should prefer: `@محلي_للخيط حط ساحتي: كسول[ساحة] = كسول[ساحة] { }`.
- A kernel supplies its own allocator with its own `قفل_دوّار` and none of this applies.

### 2.12 Kernels, boards, RTOSes — `معدن`, and its relation to `نظام.معدن`

- **Two modules, one word, one rationale row («repair 16»).** `معدن` is the *machine-primitives* module — interrupt masking, the spinning lock, the atomics hooks — and loads in every build; `نظام.معدن` is Topic 3's *host alternative* for boards (`S-targets.md` §3.7: the write hook, the panic hook, the static heap, «مفيش ملفات»), selected by `@على(…) هات` on the `نظام.مضيف` surface and implemented *over* `معدن`. «النواة على المعدن» (D-16) is the sentence for both: the first is what the metal offers, the second is how a program stands on it when there is no OS. Neither is `نواة` (the prelude root, `مكتبة/نواة.عين:1`, which forced the kernel file's rename).
- **K-M1 (the `@مدمج` IRQ family — Topic 3's A-5).** `امنع_المقاطعات(): حالة_مقاطعات`, `استرجع_المقاطعات(ح)`, `افتح_المقاطعات()` (boot-only unconditional enable, the kernel's existing name at `نواة/بداية.عين:469-473`) and `نام_لحد_مقاطعة()` are `@مدمج` with a body per backend: A64 `mrs x, daif; msr daifset, #2` / `msr daif, x` / `msr daifclr, #2` / `wfi`; x64 `pushfq; pop; cli` / `push; popfq` / `sti` / `hlt`; Thumb `mrs r, primask; cpsid i` / `msr primask, r` / `cpsie i` / `wfi`; RV32 `csrrci t, mstatus, 8` / `csrs` / `csrsi` / `wfi`; the C backend an `__asm__ volatile` stub per arch beside the fence stubs (`مترجم/خلفية/سي.عين:1812-1828`). Not `@تجميع`, because `@تجميع` text is A64-only and refuses on x64 and on the C route (`مترجم/مدقق.عين:10560-10566`; `docs/roadmap-en.md:501-504`), and the C route is the witness for every board until its native backend exists. On a hosted target they are refused *when reached* — the `بره`-on-static-Linux shape (`مترجم/مولّد.عين:5973-5985`): «معدن: تقنيع المقاطعات مالوش مكان تحت نظام تشغيل» — so `ذرّيات.حلقة` and `ذرّي` work everywhere and only the privileged instructions refuse.
- **K-M2 (`من_غير_مقاطعات(ف)`).** Save, mask, run `ف`, restore; nests correctly because the state travels with the call.
- **K-M3 (`قفل_دوّار[ت]`).** `امسك()` masks local interrupts first and saves the previous state in the guard, then spins with `بدّل_اكتساب(١)` and an inner `اقرا_مرتاح` loop on `استنى_شوية()`; `سيب()` stores with release, `صحّي_المستنيين()`, restores the state. Correct from a handler, from thread code on the same core, and from another core — Zephyr's `k_spin_lock` key. Under `ذرّيات = مقاطعات` the spin is dead by construction (after masking nobody else can hold it) and the library does not special-case it. Never block while holding a `ماسك_دوّار` (H1 catches the handler case; the thread case is unchecked).
- **H1 (handlers do not block).** For every `@نداء(مقاطعة)` function (`مترجم/مدقق.عين:7054-7070`) the checker walks the call graph and refuses if it reaches a function tagged `@بيستنى` («معالج المقاطعة ده بيوصل لـ`قفل.امسك` — وهي بتستنى»). The attribute is library-only like `@مدمج` (`:1209`), feminine because it describes a `دالة`. Indirect calls through function pointers are the honest gap and the message says so.
- **K-M4 (static sync objects).** Every sync type has default-valued private state fields and a `عام(قراءة)` payload, so `عام حط إحصائيات: معدن.قفل_دوّار[إحصاء] = معدن.قفل_دوّار[إحصاء] { محمي: إحصاء { … } }` is a folded constant today (`04-semantics.md:326`). Two sentences go into Part 4 §5: a struct literal may name a `عام(قراءة)` field from any module (construction is not assignment), and may omit any field that has a default, private or not. A ring or channel that must point at a global buffer is constructed empty (`حلقة[ط٨] { }`) and given its storage at boot with `استعمل(مخزن)` until the constant evaluator learns `&global`/`global[..]` (W-6a; today it folds strings and function pointers only, `مترجم/برنامج.عين:56-72`).
- **K-M5 (secondary cores are user code).** PSCI `CPU_ON` on `virt`, the SIO FIFO handshake on RP2040: `حضّر(&خ، مكدس، ف)` writes the payload and the entry symbol `__ain_thread_entry` is what such a routine passes to the new core; the kernel sets the core's `tpidr_el1` to its per-CPU block (sized by `صورة_الخيط()`) before the first `@محلي_للخيط` access.
- **K-M6 (RTOS bindings).** `شغّل_على(&خ، مكدس، ف)` is the shape of `xTaskCreateStatic`, `k_thread_create`, `osThreadNew` (R2 §9.3). An RTOS package provides an alternative for the `نظام.مضيف` surface (`@على("rtos_free") هات …` on a package surface, `J-cc-1.md` §9.13) whose `مضيف_اعمل_خيط` calls the static-create with `__ain_thread_entry` as the task function, `مضيف_استنى_على`/`مضيف_صحّي_*` over task notifications, `مضيف_استنى_خيط` over its join. `خيارات_خيط.أولوية` is honoured there and ignored by desktop OSes. Affinity and memory pinning are Linux verbs in `خيوط.لينكس` (`ثبّت_على_معالج`, `ثبّت_الذاكرة`), not spawn options — Topic 3's A-6.

### 2.13 Staying compatible with a compile-time async

Nothing is designed; five shapes are kept so nothing has to be undone. (1) Every blocking operation in `خيوط` is "check, then wait on a word, then re-check" over `مضيف_استنى_على`; an executor can drive the same wait words from an interrupt with `مضيف_صحّي_*` — Embassy's waker and Zig's `std.Io` both reduce to this. (2) `طاقم` is already the task group (Swift `withTaskGroup`, JEP 505) and `إلغاء` the token every async design carries; `&ثابت طاقم` is the handle an executor would receive. (3) `شغّل_على`'s block is static task storage; environments are by-value structs of known size (`04-semantics.md:275`) — the "task storage computed at compile time" a state-machine transform needs. (4) `حلقة[ت]` is the ISR→task channel an interrupt-driven executor needs. (5) `اختار`'s ready-index form is the primitive a `select` transform would target. A state-machine transform would produce an ordinary struct whose markers are computed by the same rules, so **an async task is sendable exactly when its captures are**. What year two must add before such a transform: linear moves (pinning) and the executor trait, reserved as the name `منفّذ`; `قفل`/`قناة`/`منبّه` keep their blocking forms and gain executor-parameterised twins only then. No keyword, attribute or syntax is reserved today.

### 2.14 Syntax and names (the spec's form, U2 §4.2)

**Grammar delta — two tokens, no keyword.** `docs/spec-en/03-grammar.md:29`: `receiver = "ده" | "&" "ده" | "&" "ثابت" "ده" | "حط" "ده"`; `:42`: `impl_decl = [ UNSAFE ] "طبّق" [ generics ] ( type "على" type | "على" type ) "{" … "}"`, mirroring `fn_decl = [ UNSAFE ] "دالة" …` (`:21`; the parser's `على مسؤوليتي` merge before `دالة` is reused before `طبّق`, `مترجم/محلل_نحوي.عين:1178-1181`). The designed-out-ambiguities table gains one row: «`على مسؤوليتي` before `طبّق`: the same merge as before `دالة`». Bounds already join with `+` (`:25`, parser loop at `محلل_نحوي.عين:1098-1101`); a spawn signature reads `[ف: دالة(): ت + مبعوت + مستقل]` and `دالة(&ثابت طاقم[غ]): فاضي والا غ + مبعوت` parses because `حلل_نوع` stops after the result type and `+` continues the bound list (a golden holds it). Keyword count stays 41 (`02-lexical.md:63`). Attribute arguments stay identifiers (`:16`).

| Name | Translit. | Literal | Programming meaning | Rationale / rejected |
|---|---|---|---|---|
| `مبعوت` | mabʿūt | sent | marker: may cross to another thread | «الحاجة دي مبعوتة لخيط تاني» — passive participle, the pattern of `مطبوع` (`مكتبة/صفات.عين:17`); every shipped trait is an adjective or participle. Rejected: `ابعت` (the spec's verb; already the channel method), `بيتبعت` (minimal; present passive reads as a predicate in `[ف: دالة(): ت + بيتبعت]`), `قابل_للبعت` (two words), `منقول` (legal vocabulary) |
| `مشترك` | mushtarak | shared | marker: a reference may be used from several threads at once | «الذاكرة دي مشتركة بين الخيوط» — the everyday word. Rejected: `شارك` (verb), `بيتشارك` (predicate form), `متشارك` (not said of things), `آمن_للمشاركة` (two words) |
| `مستقل` | mustaʾill | self-contained | marker: closure with no by-reference capture | «الإغلاق ده مستقل عن إطاره» — names the `محبوس` mark's opposite. Rejected: `حر` (`سيب`'s noun and Topic 1 rejected it), `مش_محبوس` (negated name), `كامل` (the fence) |
| `اكتساب_إطلاق` | iktisāb-iṭlāʾ | acquire-release | the fifth ordering, RMW only | a distinct row on every ISA (R2 §8) |
| `@ذرّي_بدّل` | — | atomic swap | exchange, returns the old value | `بدّل` is already "swap" in the library's vocabulary (`07-stdlib-core.md:5`) |
| `@بيستنى` | bi-tistanna | it waits | library-only attribute on blocking functions (H1) | feminine, describes a `دالة` (`02-lexical.md:298` pattern); library-only like `@مدمج`. Rejected: `@بيوقف` ("it stops"), `@مانع` (a noun) |
| `&ثابت ده` | — | — | read-only receiver | the spec's own spelling (`04-semantics.md:53`); nothing new |
| `ذرّيات` (module) | zarriyyāt | the atomics | the pure module: `ذرّي[ت]`, `علم`, `مرة_واحدة`, `كسول`, `حلقة`, `قافل`, hints | «هات ذرّيات» — the atomic things; the same word is the descriptor key `ذرّيات = "مقاطعات"` («الذرّيات على الهدف ده بالمقاطعات» — *how* that module's operations are lowered), one concept in two grammatical places. Rejected: `ذرّي` (embedded; type and module identical — `ذرّي.ذرّي[ت]`, unlike `خيوط`/`خيط` which differ by number), `تزامن` (MSA-ish and the umbrella, not atomics) |
| `طريقة_ذرّيات` | ṭarīʾit zarriyyāt | the way of atomics | the strategy enum in `هدف`: `عتاد` `مقاطعات` `قفل_عتاد` | «طريقة الذرّيات» is how one asks how they are done. Rejected: `استراتيجية_ذرّية` (MSA), `ذرّيات` as the enum name (collides with the module when both are imported) |
| `مؤشر_الخيط` (descriptor key) | muʾashshir il-kheiṭ | thread pointer | which register (or call) carries the TLS base | the ELF TLS document's own term. Rejected: `مسجّل_الخيط` (a recorder), `رجيستر_الخيط` (transliterated Latin in an identifier) |
| `معدن` (module) | maʿdan | metal | machine primitives: IRQ masking, `قفل_دوّار`, hooks | «النواة على المعدن» (D-16). Rejected: `نواة` (prelude root), `عتاد` (Topic 3's HAL traits), `نظام.نواة` (a kernel has no `نظام` under it) |
| `نظام.معدن` (host alternative) | — | — | the board's `نظام.مضيف` alternative, over `معدن` | Topic 3's ruling; the rationale row above |
| `طاقم` | ṭāʾim | crew | the structured scope | «الطاقم كله لازم يخلص قبل ما نقفل». Rejected: `مجموعة` (the hash set, `07-stdlib-core.md:122`), `حضانة` (kindergarten), `فرقة`/`فريق` (MSA), `نطاق` (lexical scope), `شلّة` (social), `دفعة` (payment), `وردية` (a time span) |
| `سياسة_الطاقم` | siyāsit iṭ-ṭaʾm | crew policy | `أول_مشكلة_توقّف` / `استنى_الكل` / `أول_نجاح` | JEP 505's `Joiner` as a value, not three scope types |
| `إلغاء` / `الغي` / `اتلغى` / `استنى_الإلغاء` | ilghāʾ / ilghi / itlagha | cancellation / cancel / got cancelled / wait for it | token type / request / poll / block | «الغي الطلب» at a restaurant; «الرحلة اتلغت» on the news. Rejected: `وقّف`/`طلب_وقف` (the panic builtin's name), `توقيف` (police vocabulary), `اقطع` (kill) |
| `جوه` | gowwa | inside | `قفل.جوه(ف)`: lock, run `ف(&ت)`, unlock | «اعمل كده جوه القفل» — the opposite of `بره`. Rejected: `بـ` (R2's; a tatweel folds away, `02-lexical.md:35`), `امسك_وسيب` (two verbs), `تحت` (calque) |
| `محمي` (field) | maḥmi | protected | the `عام(قراءة)` payload of the two locks | «البيانات المحمية» — a reviewer who sees `ق.محمي` outside `جوه` sees the bug. Rejected: `قيمة` (the `ذرّي` field, where reading is legitimate), `بيانات` (generic) |
| `منبّه` | menabbeh | alarm clock | condition variable | «المنبّه بينبّه اللي نايم» — the noun of the spec's `نبّه`/`نبّه_الكل`; closes U2's fourth collision (`إشارة` stays free for POSIX signals; sample §5's function `إشارة`, `05-samples.md:145`). Rejected: `إشارة` (the spec's), `شرط` (the predicate is the argument) |
| `اختار` / `حالة_اختيار` / `طرف_قناة` | ikhtār / ḥālit ikhtiyār / ṭaraf ʾanāh | choose / a case / a channel end | ready-index select / its cases / the untyped trait the cases hold | «اختار اللي جاهز» — Go's `select` said aloud; «الطرفين» is what one says of any link. Rejected: `استنى_أي` (two words), `راقب` (watch), `باعت`/`مستلم` (two traits where one untyped predicate does) |
| `مهلة(ملي)` (case) / `_بمهلة` | muhla / bi-muhla | deadline / with a deadline | the timeout case of `اختار`; the timed twins | «إدّيني مهلة». Rejected: a trailing `ت؟` argument (an optional one must still write), overloads (non-goal) |
| `حضّر(&خ، مكدس، ف)` | ḥaḍḍar | prepare | write environment and initial frame into caller storage; start nothing | «حضّر الخيط وأنا هشغّله بنفسي» — the core-start and RTOS payload. Rejected: `جهّز`, `ابني_خيط` |
| `شغّل_على(&خ، مكدس، ف)` | shaghghal ʿala | run on | spawn onto caller-supplied block and stack | «شغّله على المكدس ده». Rejected: `شغّل_بمكدس` (hides the block), `ابدأ_خيط` (a second verb) |
| `خيارات_خيط` / `مشكلة_خيط` | — | — | `{ اسم، حجم_المكدس، أولوية }` with defaults / the error union | the conventions; `مشكلة_خيط` is the spec's |
| `عدد_المعالجات()` / `سيب_الدور()` | — | processor count / give up the turn | parallelism query / OS yield | «سيب الدور لغيرك». Rejected: `توازي_متاح` (calque) |
| `استنى_شوية()` / `صحّي_المستنيين()` | istanna shwayya / ṣaḥḥi l-mistanniyyīn | wait a bit / wake the waiters | spin hint (`wfe`/`pause`/`yield`) and its pair (`sev`/nothing) — distinct from the OS `سيب_الدور` | «استنى شوية» in a queue. Rejected: `تلميح_لفة` (a noun nobody says), `ارتاح` (conflicts with `مرتاح`) |
| `علم` (`ارفع/نزّل/مرفوع/ارفع_لو_نازل`) | ʿalam | flag | `ذرّي[منطقي]` with the handler-to-main idiom | «ارفع العلم» / «العلم مرفوع». Rejected: `راية` (MSA), `إشارة` (the collision) |
| `حلقة[ت]` | ḥalaʾa | ring | single-producer single-consumer ring: two atomic indices, no CAS | «حط في الحلقة وهات من الحلقة»; works on M0+. Rejected: `طابور` (Part 7's single-threaded queue, `07-stdlib-core.md:122` — `حلقة` is the two-index lock-free SPSC form, `طابور` the plain queue), `دائرة` (geometry), `مخزن_دائري` (two words) |
| `قافل[ت]` | ʾāfil | the one that locks | trait with `جوه`; both locks implement it | «القافل» — what the two locks share; generic driver code takes `&أي قافل[ت]`. Rejected: `مقفول` (the state) |
| `مرة_واحدة` / `كسول[ت]` | marra waḥda / kasūl | one time / lazy | run-once cell / computed on first `جيب`, stored inline | «ده بيتعمل مرة واحدة بس»; «الحساب ده كسول». Rejected: `أول_مرة` (an event), `بعدين[ت]` (keyword), `متأخر` (sounds like a bug) |
| `محلي_بس` | maḥalli bass | local only | opt-out field type for the markers | «ده محلي بس، ما يتبعتش» |
| `خام()` on `ذرّي[ت]` | khām | raw | `*ت` to the cell, for the intrinsics | «الخام» is the allocator's word for the untyped form (`احجز_خام`) |
| the ordering twins `_مرتاح` `_اكتساب` `_إطلاق` `_اكتساب_إطلاق` | — | — | named per-ordering methods of `ذرّي[ت]` | A7; each is one line over the intrinsic |
| `من_غير_مقاطعات(ف)` | min gheir muʾāṭʿāt | without interrupts | run `ف` masked, restore the saved state; nestable | «شغّل ده من غير مقاطعات» — the flag family says `--من_غير_نظام`. Rejected: `قسم_حرج` (R2's calque engineers say in English), `بدون_مقاطعات` (`بدون` is the attribute negator) |
| `امنع_المقاطعات()` / `استرجع_المقاطعات(ح)` / `افتح_المقاطعات()` / `حالة_مقاطعات` | imnaʿ / istargaʿ / iftaḥ | forbid / get back / open / the state | mask and return the saved state / restore / boot-only enable / `DAIF`/`PRIMASK`/`mstatus.MIE`/`RFLAGS.IF` | `امنع_المقاطعات` is the spec's; «استرجع اللي حفظته»; `افتح_المقاطعات` is the kernel's name (`نواة/بداية.عين:469`) kept for the one place that enables from a never-saved state. Rejected: `ارجع_المقاطعات` ("go back"), `رجّع_…` (the return keyword), `فكّ_المقاطعات` |
| `نام_لحد_مقاطعة()` | nām li-ḥadd muʾāṭʿa | sleep until an interrupt | `wfi`/`hlt` | Topic 3's row, adopted verbatim |
| `قفل_دوّار[ت]` / `ماسك_دوّار[ت]` | ʾifl dawwār / māsik dawwār | spinning lock / its guard | IRQ-save + LL/SC spin + `wfe`/`sev`; the guard carries the saved state | the spec's name, now owning like `قفل[ت]` |
| `__ain_tp` `__ain_tls_base` `__ain_atomic_enter` `__ain_atomic_exit` `__ain_thread_entry` `__ain_panicking` | — | — | runtime symbols a kernel/board may export or the runtime defines | Latin inside `@اسم("…")` strings only; the `__ain_panic_hook` family |
| `مضيف_اعمل_خيط` `مضيف_استنى_خيط` `مضيف_اطلع_خيط` `مضيف_استنى_على` `مضيف_صحّي_واحد` `مضيف_صحّي_الكل` `مضيف_عدد_المعالجات` `مضيف_سيب_الدور` `مضيف_سمّي_الخيط` `مضيف_احجز_مكدس` `مضيف_سيب_مكدس` `مضيف_احمي_صفحة` | — | — | the host-surface additions | the `مضيف_*` convention (`مكتبة/نظام/ويندوز.عين:344-352`) |
| `اعمل_خيط_خام` / `صورة_الخيط` / `صورة_محلية` | — | — | `@مدمج`: the clone trampoline (Linux) / the TLS template descriptor | the `نداء_نظام` precedent; `اعمل_خيط_خام` matches the `مضيف_اعمل_خيط` family (over minimal's `خيط_خام`) |
| `مخصص_مشترك` | mukhaṣṣiṣ mushtarak | shared allocator | the D-31 fallback wrapper (name reserved) | «مخصص مشترك بين الخيوط». Rejected: `مخصص_مقفول` (reads as closed), `مخصص_آمن` (`@آمن` is the extern word) |
| `ورشة` / `قفل_قراءة_كتابة[ت]` | warsha / — | workshop / read-write lock | names and signatures reserved; land after the first cut | «ابعت الشغلانة للورشة». Rejected: `مجمّع` (the Tahrir building), `بركة` (pond), `فريق` (MSA) |
| `لكل_متوازي` / `على(مخزن)` | li-kull mutawāzi / ʿala | for each in parallel / on | chunked parallel-for over a crew / channel over a caller buffer | «لكل جزء بالتوازي»؛ «قناة على المخزن ده» |
| `ثبّت_على_معالج` / `ثبّت_الذاكرة` (`خيوط.لينكس`) | — | pin to a processor / pin memory | affinity, `mlockall` — Linux-only extension | Topic 3's A-6, adopted |

**Kept verbatim from the spec:** `خيوط خيط شغّل استنى ابعت استلم اقفل قفل امسك سيب ماسك ذرّي اقرا اكتب زوّد بدّل_لو نبّه نبّه_الكل مرتاح اكتساب إطلاق متتابع @محلي_للخيط @حاجز @ذرّي_اقرا @ذرّي_اكتب @ذرّي_زوّد @ذرّي_بدّل_لو امنع_المقاطعات قفل_دوّار مشكلة_خيط`. **Replaced:** `مجموعة`→`طاقم`, `إشارة`→`منبّه`, `ابعت`/`شارك` as traits→`مبعوت`/`مشترك`, `ترتيب` as an ordering→bare names, `نواة.*`→`معدن.*`. The four collisions of U2 §4.1 are closed: `نواة` (kernel module is `معدن`), `ترتيب` (no ordering type exists), `مجموعة` (the scope is `طاقم`), `إشارة` (the condvar is `منبّه`). **Glossary** (`docs/معجم-المصطلحات.md`): thread → خيط; atomic → ذرّي; memory ordering → ترتيب ذرّي (prose only, never an identifier); structured scope → طاقم; cancellation → إلغاء; condition variable → منبّه; critical section → من غير مقاطعات; ring buffer → حلقة; bare metal → المعدن; thread pointer → مؤشر الخيط; per-CPU → محلي للخيط (في النواة: للمعالج); thread pool → ورشة.

### 2.15 Library signatures (final)

`مكتبة/ذرّيات.عين` — loads in every build; its only host use is behind a Topic 1 constant branch:

```
//! ذرّيات: الأنواع الذرّية فوق العمليات الجوّانية (٠٤ §٢١). بتتحمّل في أي بناء —
//! نواة، أو لوحة، أو برنامج على نظام. الحاجة الوحيدة اللي بتستنى فيها على
//! النظام هي البطء بتاع `مرة_واحدة`، وهي ورا `لو هدف.فيه_نظام`.
هات هدف
هات نظام.مضيف

عام نوع ذرّي[ت] { عام(قراءة) قيمة: ت = ٠ }          // في العام: `ذرّي[ط٣٢] { }` أو `{ قيمة: ٥ }`
طبّق[ت] على ذرّي[ت] {
    عام دالة جديد(ق: ت): ده
    // الافتراضي متتابع
    عام دالة اقرا(&ثابت ده): ت ؛ عام دالة اكتب(&ثابت ده، ق: ت)
    عام دالة زوّد(&ثابت ده، ن: ت): ت ؛ عام دالة نقّص(&ثابت ده، ن: ت): ت      // بيرجّعوا القديم
    عام دالة بدّل(&ثابت ده، ق: ت): ت
    عام دالة بدّل_لو(&ثابت ده، قديم: ت، جديد: ت): ت                        // ساوي القديم = نجحت
    عام دالة و_بتّي(&ثابت ده، ن: ت): ت ؛ عام دالة أو_بتّي(&ثابت ده، ن: ت): ت ؛ عام دالة إما_بتّي(&ثابت ده، ن: ت): ت
    // التوائم المسمّاة — الأزواج اللي النواة والمكتبة بيكتبوها
    عام دالة اقرا_مرتاح(&ثابت ده): ت ؛ عام دالة اكتب_مرتاح(&ثابت ده، ق: ت)
    عام دالة زوّد_مرتاح(&ثابت ده، ن: ت): ت ؛ عام دالة نقّص_مرتاح(&ثابت ده، ن: ت): ت
    عام دالة اقرا_اكتساب(&ثابت ده): ت ؛ عام دالة اكتب_إطلاق(&ثابت ده، ق: ت)
    عام دالة بدّل_اكتساب(&ثابت ده، ق: ت): ت ؛ عام دالة بدّل_إطلاق(&ثابت ده، ق: ت): ت
    عام دالة نقّص_إطلاق(&ثابت ده، ن: ت): ت
    عام دالة بدّل_لو_اكتساب(&ثابت ده، قديم: ت، جديد: ت): ت
    عام دالة بدّل_لو_اكتساب_إطلاق(&ثابت ده، قديم: ت، جديد: ت): ت
    عام دالة زوّد_اكتساب_إطلاق(&ثابت ده، ن: ت): ت ؛ عام دالة بدّل_اكتساب_إطلاق(&ثابت ده، ق: ت): ت
    عام دالة خام(&ثابت ده): *ت                          // لأي زوج تاني، جوه «على مسؤوليتي»
}
على مسؤوليتي طبّق[ت] مشترك على ذرّي[ت] { }

عام نوع علم { ع: ذرّي[منطقي] = ذرّي[منطقي] { } }
طبّق على علم { عام دالة ارفع(&ثابت ده) ؛ عام دالة نزّل(&ثابت ده) ؛ عام دالة مرفوع(&ثابت ده): منطقي ؛ عام دالة ارفع_لو_نازل(&ثابت ده): منطقي }

عام نوع مرة_واحدة { حالة: ذرّي[ط٣٢] = ذرّي[ط٣٢] { } }        // ٠ لسه، ١ شغّالة، ٢ خلصت
طبّق على مرة_واحدة {
    @بيستنى عام دالة نفّذ[ف: دالة()](&ثابت ده، ف: ف)         // لو هدف.فيه_نظام: مضيف_استنى_على؛ غير كده استنى_شوية
    عام دالة خلصت(&ثابت ده): منطقي
}
عام نوع كسول[ت] { مرة: مرة_واحدة = مرة_واحدة { } ؛ قيمة: ت؟ = مفيش }
طبّق[ت] على كسول[ت] { @بيستنى عام دالة جيب[ف: دالة(): ت](&ثابت ده، ف: ف): &ثابت ت }

/// حلقة بمنتج واحد ومستهلك واحد: الكاتب بيحرّك الراس والقارئ بيحرّك الديل.
/// مفيش قفل ومفيش `بدّل_لو` — فبتشتغل على M0+، ومن معالج مقاطعة.
عام نوع حلقة[ت] { مؤشر: *ت؟ = مفيش ؛ سعة: مقاس = ٠ ؛ راس: ذرّي[مقاس] = ذرّي[مقاس] { } ؛ ديل: ذرّي[مقاس] = ذرّي[مقاس] { } }
طبّق[ت] على حلقة[ت] {
    عام دالة على(مخزن: []ت): ده
    عام دالة استعمل(&ثابت ده، مخزن: []ت)                 // للعام اللي اتكتب `حلقة[ت] { }` — قبل فتح المقاطعات
    عام دالة جرّب_ابعت(&ثابت ده، ق: ت): منطقي ؛ عام دالة جرّب_استلم(&ثابت ده): ت؟ ؛ عام دالة عددها(&ثابت ده): مقاس
}
عام صفة قافل[ت] { دالة جوه[ن، ف: دالة(&ت): ن](&ثابت ده، ف: ف): ن }
عام نوع محلي_بس { _: *فاضي؟ = مفيش }
@مدمج عام دالة استنى_شوية()                               // wfe / pause / yield / nop
@مدمج عام دالة صحّي_المستنيين()                           // sev على arm64، ومفيش حاجة على غيره
```

`مكتبة/معدن.عين` — bare metal; the privileged four refuse when reached on a hosted target:

```
هات ذرّيات
عام نوع حالة_مقاطعات { كانت: ط٦٤ }
@مدمج عام دالة امنع_المقاطعات(): حالة_مقاطعات
@مدمج عام دالة استرجع_المقاطعات(ح: حالة_مقاطعات)
@مدمج عام دالة افتح_المقاطعات()                             // للإقلاع بس
@مدمج عام دالة نام_لحد_مقاطعة()                             // wfi / hlt
عام دالة من_غير_مقاطعات[ن، ف: دالة(): ن](ف: ف): ن
عام نوع قفل_دوّار[ت] { حالة: ذرّيات.ذرّي[ط٣٢] = ذرّيات.ذرّي[ط٣٢] { } ؛ عام(قراءة) محمي: ت }
عام نوع ماسك_دوّار[ت] { القفل: &ثابت قفل_دوّار[ت] ؛ مقاطعات: حالة_مقاطعات }
طبّق[ت] على قفل_دوّار[ت] { عام دالة جديد(ق: ت): ده ؛ عام دالة امسك(&ثابت ده): ماسك_دوّار[ت] ؛ عام دالة جرّب(&ثابت ده): ماسك_دوّار[ت]؟ }
طبّق[ت] على ماسك_دوّار[ت] { عام دالة قيمة(&ثابت ده): &ت ؛ عام دالة سيب(ده) }
طبّق[ت] ذرّيات.قافل[ت] على قفل_دوّار[ت] { دالة جوه[ن، ف: دالة(&ت): ن](&ثابت ده، ف: ف): ن }
على مسؤوليتي طبّق[ت: مبعوت] مشترك على قفل_دوّار[ت] { }
```

`مكتبة/خيوط.عين` — over the `نظام.مضيف` surface:

```
هات ذرّيات
هات نظام.مضيف

عام نوع خيارات_خيط { اسم: نص = "" ؛ حجم_المكدس: مقاس = ٠ ؛ أولوية: ص٣٢ = ٠ }   // ٠ = افتراضي الهدف
عام نوع مشكلة_خيط { يا مفيش_ذاكرة  يا النظام_رفض(كود: ط٣٢)  يا مكدس_صغير  يا مفيش_مكان }

/// كتلة التحكّم. اللي نادى بيملكها، ولازم ما تتحركش طول ما الخيط شغّال.
عام نوع خيط[ت] {
    مقبض: مقاس = ٠ ؛ خلص: ذرّيات.ذرّي[ط٣٢] = ذرّيات.ذرّي[ط٣٢] { } ؛ النتيجة: ت؟ = مفيش
    منفّذ: دالة(*فاضي)؟ = مفيش ؛ البيئة: *فاضي؟ = مفيش ؛ المكدس: []بايت = [] ؛ المخصص: &أي مخصص؟ = مفيش
}
عام دالة حضّر[ت، ف: دالة(): ت + مبعوت + مستقل](خ: &خيط[ت]، مكدس: []بايت، ف: ف): فاضي والا مشكلة_خيط
عام دالة شغّل_على[ت، ف: دالة(): ت + مبعوت + مستقل](خ: &خيط[ت]، مكدس: []بايت، ف: ف): فاضي والا مشكلة_خيط
عام دالة شغّل[ت، ف: دالة(): ت + مبعوت + مستقل](مخ: &أي مخصص، خيارات: خيارات_خيط، ف: ف): &خيط[ت] والا مشكلة_خيط
@نداء(سي) @تصدير @اسم("__ain_thread_entry")
عام دالة دخول_الخيط(كتلة: *فاضي)                       // بينده `منفّذ`، بيحط النتيجة، بينشر `خلص` بإطلاق، بيصحّي، وبيطلع
طبّق[ت] على خيط[ت] { @بيستنى عام دالة استنى(&ده): ت ؛ عام دالة خلص_؟(&ثابت ده): منطقي }
عام دالة عدد_المعالجات(): مقاس ؛ عام دالة سيب_الدور()

// ── الطاقم ──
عام نوع سياسة_الطاقم { يا أول_مشكلة_توقّف  يا استنى_الكل  يا أول_نجاح }
عام نوع طاقم[غ] { … }                                    // الإلغاء، عدّاد الأحياء، أول مشكلة تحت قفل، المخصص أو الكتل
@بيستنى عام دالة طاقم[غ، ف: دالة(&ثابت طاقم[غ]): فاضي والا غ](مخ: &أي مخصص، ف: ف): فاضي والا غ
@بيستنى عام دالة طاقم_على[غ، ف: دالة(&ثابت طاقم[غ]): فاضي والا غ](كتل: []خيط[فاضي]، مكادس: [][]بايت، ف: ف): فاضي والا غ
طبّق[غ] على طاقم[غ] {
    عام دالة شغّل[ف: دالة(&ثابت طاقم[غ]): فاضي والا غ + مبعوت](&ثابت ده، ف: ف): فاضي والا مشكلة_خيط
    عام دالة شغّل_بخيارات[ف: …](&ثابت ده، خيارات: خيارات_خيط، ف: ف): فاضي والا مشكلة_خيط
    عام دالة الغي(&ثابت ده) ؛ عام دالة اتلغى(&ثابت ده): منطقي ؛ عام دالة الإلغاء(&ثابت ده): &ثابت إلغاء
    عام دالة سياسة(&ثابت ده، س: سياسة_الطاقم)
}
على مسؤوليتي طبّق[غ] مشترك على طاقم[غ] { }
عام نوع إلغاء { علم: ذرّيات.علم = ذرّيات.علم { } ؛ كلمة: ذرّيات.ذرّي[ط٣٢] = ذرّيات.ذرّي[ط٣٢] { } }
طبّق على إلغاء { عام دالة الغي(&ثابت ده) ؛ عام دالة اتلغى(&ثابت ده): منطقي ؛ @بيستنى عام دالة استنى_الإلغاء(&ثابت ده) ؛ @بيستنى عام دالة استنى_الإلغاء_بمهلة(&ثابت ده، ملي: ص٦٤): منطقي }

// ── القفل والمنبّه ──
عام نوع قفل[ت] { حالة: ذرّيات.ذرّي[ط٣٢] = ذرّيات.ذرّي[ط٣٢] { } ؛ عام(قراءة) محمي: ت }   // ٠ مفتوح، ١ ماسك، ٢ فيه مستنيين
عام نوع ماسك[ت] { القفل: &ثابت قفل[ت] }
طبّق[ت] على قفل[ت] { عام دالة جديد(ق: ت): ده ؛ @بيستنى عام دالة امسك(&ثابت ده): ماسك[ت] ؛ عام دالة جرّب(&ثابت ده): ماسك[ت]؟ }
طبّق[ت] على ماسك[ت] { عام دالة قيمة(&ثابت ده): &ت ؛ عام دالة سيب(ده) }
طبّق[ت] ذرّيات.قافل[ت] على قفل[ت] { @بيستنى دالة جوه[ن، ف: دالة(&ت): ن](&ثابت ده، ف: ف): ن }
على مسؤوليتي طبّق[ت: مبعوت] مشترك على قفل[ت] { }

عام نوع منبّه { كلمة: ذرّيات.ذرّي[ط٣٢] = ذرّيات.ذرّي[ط٣٢] { } }
طبّق على منبّه {
    @بيستنى عام دالة استنى[ت](&ثابت ده، م: &ماسك[ت])
    @بيستنى عام دالة استنى_لحد[ت، ش: دالة(&ت): منطقي](&ثابت ده، م: &ماسك[ت]، شرط: ش)
    @بيستنى عام دالة استنى_بمهلة[ت](&ثابت ده، م: &ماسك[ت]، ملي: ص٦٤): منطقي      // غلط = المهلة خلصت
    عام دالة نبّه(&ثابت ده) ؛ عام دالة نبّه_الكل(&ثابت ده)
}

// ── القناة و«اختار» ──
عام نوع مقفولة { }
عام صفة طرف_قناة { دالة فيه_حاجة(&ثابت ده): منطقي ؛ دالة فيه_مكان(&ثابت ده): منطقي ؛ دالة علّق(&ثابت ده، م: &مستني) ؛ دالة شيل(&ثابت ده، م: &مستني) }
عام نوع قناة[ت] { الحلقة: ذرّيات.حلقة[ت] ؛ القفل: قفل[فاضي] ؛ مش_فاضية: منبّه ؛ مش_مليانة: منبّه ؛ مقفولة: ذرّيات.علم ؛ المستنيين: … ؛ المخصص: &أي مخصص؟ }
طبّق[ت] على قناة[ت] {
    عام دالة جديد(مخ: &أي مخصص، سعة: مقاس): ده والا مشكلة_ذاكرة
    عام دالة على(مخزن: []ت): ده
    @بيستنى عام دالة ابعت(&ثابت ده، ق: ت): فاضي والا مقفولة
    @بيستنى عام دالة استلم(&ثابت ده): ت؟                    // مفيش = اتقفلت وفضيت
    عام دالة جرّب_ابعت(&ثابت ده، ق: ت): منطقي ؛ عام دالة جرّب_استلم(&ثابت ده): ت؟
    @بيستنى عام دالة ابعت_بمهلة(&ثابت ده، ق: ت، ملي: ص٦٤): فاضي والا مقفولة
    @بيستنى عام دالة استلم_بمهلة(&ثابت ده، ملي: ص٦٤): ت؟
    عام دالة اقفل(&ثابت ده) ؛ عام دالة سيب(ده)                // بيرجّع المخزن لو من جديد(مخ، …)
}
طبّق[ت] طرف_قناة على قناة[ت] { … }
على مسؤوليتي طبّق[ت: مبعوت] مشترك على قناة[ت] { }
عام نوع حالة_اختيار { يا استلام(&أي طرف_قناة)  يا إرسال(&أي طرف_قناة)  يا إلغاء(&ثابت إلغاء)  يا مهلة(ملي: ص٦٤) }
/// بترجّع رقم حالة جاهزة (عشوائي لو أكتر من واحدة). بعدها نادي جرّب_… على القناة دي ولفّ لو فشلت.
@بيستنى عام دالة اختار(حالات: []حالة_اختيار): مقاس

// ── التوازي ──
/// بتقسم الشريحة على عدد_المعالجات() وبتشغّل ف على كل جزء جوه الطاقم ده؛ الأجزاء للقراية.
@بيستنى عام دالة لكل_متوازي[غ، ت، ف: دالة(&ثابت طاقم[غ]، []ثابت ت): فاضي والا غ + مبعوت](ط: &ثابت طاقم[غ]، ش: []ثابت ت، ف: ف): فاضي والا مشكلة_خيط
/// نفس الحاجة بأجزاء بتتكتب؛ التقسيم متنافي داخل المكتبة تحت «على مسؤوليتي».
@بيستنى عام دالة لكل_متوازي_بكتابة[غ، ت، ف: دالة(&ثابت طاقم[غ]، []ت): فاضي والا غ + مبعوت](ط: &ثابت طاقم[غ]، ش: []ت، ف: ف): فاضي والا مشكلة_خيط
// محجوزين، بيتكتبوا بعد الشوط الأول: ورشة { جديد(مخ، عدد، خيارات)، شغّل(ف)، استنى_الكل()، اقفل(ده) }، قفل_قراءة_كتابة[ت] { اقرا()، اكتب()، جوه_قراءة، جوه_كتابة }
```

The `نظام.مضيف` surface additions (`مكتبة/نظام/مضيف.عين`, body-less, per `J-cc-1.md` §8.5), provided identically by `ويندوز.عين` and `لينكس.عين`; errors are `ط٣٢` positive errno («repair 7», `مكتبة/نظام/لينكس.عين:264-272`):

```
عام دالة مضيف_اعمل_خيط(دخول: دالة(*فاضي)، كتلة: *فاضي، مكدس: []بايت، حجم_المكدس: مقاس، محلي: *بايت؟): مقاس والا ط٣٢   // المقبض
عام دالة مضيف_استنى_خيط(مقبض: مقاس، كلمة: *ط٣٢)
@مش_بترجع عام دالة مضيف_اطلع_خيط()                                    // ExitThread / exit (93|60)
عام دالة مضيف_استنى_على(كلمة: *ط٣٢، متوقع: ط٣٢، مهلة_ملي: ص٦٤): منطقي   // WaitOnAddress / futex؛ غلط = المهلة
عام دالة مضيف_صحّي_واحد(كلمة: *ط٣٢) ؛ عام دالة مضيف_صحّي_الكل(كلمة: *ط٣٢)
عام دالة مضيف_عدد_المعالجات(): مقاس                                   // GetActiveProcessorCount(ALL_PROCESSOR_GROUPS) / sched_getaffinity
عام دالة مضيف_سيب_الدور()                                             // SwitchToThread / sched_yield
عام دالة مضيف_سمّي_الخيط(اسم: نص)                                     // SetThreadDescription / prctl(PR_SET_NAME)
عام دالة مضيف_احجز_مكدس(حجم: مقاس): []بايت؟                            // mmap + صفحة حماية؛ مفيش على ويندوز (CreateThread بيحجز)
عام دالة مضيف_سيب_مكدس(مكدس: []بايت)
عام دالة مضيف_احمي_صفحة(عنوان: *بايت)                                 // mprotect / VirtualProtect PROT_NONE — لمكدس من عند اللي نادى
```

Two more are **not** surface items — a `@مدمج` has no provider, the compiler fills it — and live in `خيوط.عين` (the TLS descriptor) and `نظام/لينكس.عين` (the trampoline):

```
@مدمج عام دالة صورة_الخيط(): صورة_محلية                               // {مؤشر، طول_ملف، طول_ذاكرة، محاذاة} — المولّد بيعرفها
@مدمج عام دالة اعمل_خيط_خام(رايات: ط٦٤، مكدس: *بايت، محلي: *بايت، كلمة: *ط٣٢، دخول: دالة(*فاضي)، وسيط: *فاضي): ص٦٤   // لينكس بس
```

`اعمل_خيط_خام` is the one routine that cannot be written in عين on x64 (no x64 text assembler, U1 §2.2): the child returns from `clone` on a fresh stack and must jump to `دخول` without touching the parent's frame. It is a `@مدمج` whose ~15-instruction body each native runtime emits and the C header supplies as an `__asm__` stub next to `ain_sys` (`مترجم/خلفية/سي.عين:803-813`). The clone flags are Zig's: `CLONE_VM|FS|FILES|SIGHAND|THREAD|SYSVSEM|SETTLS|PARENT_SETTID|CHILD_CLEARTID`; join is `futex(FUTEX_WAIT|PRIVATE, &كلمة, tid)` until the kernel clears the word.

---

## 3. Worked examples in عين

Every program below type-checks under §2 as written: sync objects are `خلي` bindings, children hold `&ثابت`, every by-reference child capture is rooted outside the `طاقم(…)` call, and no `على مسؤوليتي` appears outside the library and the kernel's MMIO.

### 3.1 The spec's §22 program, rewritten (hosted; replaces `٠٥-أمثلة.md:1038-1070`)

```
هات خيوط

دالة ابدأ() {
    حط مخزن: [١٦]ص٦٤ = [٠؛ ١٦]
    خلي ق = خيوط.قناة[ص٦٤].على(مخزن[..])          // مفيش حجز: المخزن على المكدس
    حط مجموع: ص٦٤ = ٠

    خلي ن = خيوط.طاقم(&نظام.مخصص_عمومي، دالة(ط: &ثابت خيوط.طاقم[خيوط.مشكلة_خيط]): فاضي والا خيوط.مشكلة_خيط {
        // المنتجين بيمسكوا «ق» بالمرجع: «خلي» ونوعها مشترك ومعلنة بره الطاقم — مسموح
        ط.شغّل(دالة(_: &ثابت خيوط.طاقم[خيوط.مشكلة_خيط]): فاضي والا خيوط.مشكلة_خيط {
            لكل ي في ٠..١٠ { _ = ق.ابعت(ي) }
            رجّع تمام(فاضي)
        })؟
        ط.شغّل(دالة(_: &ثابت خيوط.طاقم[خيوط.مشكلة_خيط]): فاضي والا خيوط.مشكلة_خيط {
            لكل ي في ١٠..٢٠ { _ = ق.ابعت(ي) }
            رجّع تمام(فاضي)
        })؟
        // المستهلك هو خيط «ابدأ» نفسه: «مجموع» بـ«حط»، والجسم مش بيهرب — مسموح
        لكل _ في ٠..٢٠ { مجموع += أكيد(ق.استلم()) }
        رجّع تمام(فاضي)
    })
    شوف ن { مشكلة(_) يبقى اطبع_خطأ("النظام رفض يعمل خيط") ؛ _ يبقى {} }
    اطبع("{مجموع}")                                   // 190 — ومفيش لفة استنى

    خلي عدّاد = ذرّيات.ذرّي[ص٦٤].جديد(٠)
    _ = عدّاد.زوّد(١)
    خلي ع = خيوط.قفل[ص٦٤].جديد(٠)
    ع.جوه(دالة(م: &ص٦٤) { *م += عدّاد.اقرا() })                 // القفل بيملك الرقم؛ مفيش طريق ليه من بره
    اطبع("{ع.جوه(دالة(م: &ص٦٤): ص٦٤ = *م)}")                     // 1
}
```

What the checker does: `ق` is captured by the body as `&ثابت قناة[ص٦٤]`; each child mentions `ق` → R-C3 looks through `ده` to that field → `&ثابت قناة[ص٦٤]`, `مبعوت` since `قناة: مشترك`; the root binding `ق` is declared in `ابدأ`, outside the `طاقم(…)` call → R-C2 passes. Replace the body's `مجموع += …` with a child doing it and the error is M3's: «الإغلاق ده مش مبعوت: بيمسك «مجموع» بالمرجع وهو بيتغيّر — حطّه في `ذرّي` أو `قفل`، أو خده بالقيمة بـ«ياخد(…)»». Move `خلي ق` inside the body and the error is R-C2's. Output `190` / `1` unchanged.

### 3.2 Parallel sum — `لكل_متوازي`, an atomic, then a lock owning a struct

```
هات خيوط
هات ذرّيات

نوع إحصاء { عدد: مقاس ؛ أكبر: ص٦٤ }

دالة ابدأ() {
    خلي أرقام: [١٠٠٠٠]ص٦٤ = [٧؛ ١٠٠٠٠]
    خلي المجموع = ذرّيات.ذرّي[ص٦٤].جديد(٠)
    خلي الإحصاء = خيوط.قفل[إحصاء].جديد(إحصاء { عدد: ٠، أكبر: ٠ })

    _ = خيوط.طاقم(&نظام.مخصص_عمومي، دالة(ط: &ثابت خيوط.طاقم[خيوط.مشكلة_خيط]): فاضي والا خيوط.مشكلة_خيط {
        خيوط.لكل_متوازي(ط، أرقام[..]، دالة(_: &ثابت خيوط.طاقم[خيوط.مشكلة_خيط]، جزء: []ثابت ص٦٤): فاضي والا خيوط.مشكلة_خيط {
            حط محلي: ص٦٤ = ٠ ؛ حط أ: ص٦٤ = ٠
            لكل س في جزء { محلي += س ؛ لو س > أ { أ = س } }
            _ = المجموع.زوّد_مرتاح(محلي)                                  // العدّاد: مرتاح يكفي
            الإحصاء.جوه(دالة(إ: &إحصاء) { إ.عدد += جزء.طول ؛ لو أ > إ.أكبر { إ.أكبر = أ } })
            رجّع تمام(فاضي)
        })؟
        رجّع تمام(فاضي)
    })
    اطبع("{المجموع.اقرا()}")                                              // 70000
    اطبع("{الإحصاء.جوه(دالة(إ: &إحصاء): ص٦٤ = إ.أكبر)}")                   // 7
}
```

`لكل_متوازي` splits `أرقام[..]` into `عدد_المعالجات()` disjoint `[]ثابت` chunks and spawns one child per chunk with `ياخد(ف، جزء)` inside the library; the user closure's environment is `{المجموع: &ثابت ذرّي[ص٦٤]، الإحصاء: &ثابت قفل[إحصاء]}` — both `مبعوت`, both rooted in `ابدأ`. **The helper form.** A helper that receives `&ثابت طاقم[غ]` and spawns cannot capture its own locals or parameters by reference (R-C2: they are locals of a helper); it writes `ياخد(المجموع)` where `المجموع: &ثابت ذرّي[ص٦٤]` is a parameter — a by-value capture of a `مبعوت` reference — and the closure is then `مستقل` as well. Minimal's §4.2 helper does not compile under its own R-C2; this is the corrected shape.

### 3.3 Cancellation with a timeout — `اختار`, `إلغاء`, `الغي`

```
هات خيوط

نوع مشكلة_بحث { يا المهلة_خلصت }

/// بيدوّر على «هدف» في الشريحة، وبيبص على الإلغاء كل ألف عنصر.
دالة دوّر(ش: []ثابت ص٦٤، هدف: ص٦٤، إلغ: &ثابت خيوط.إلغاء، نتايج: &ثابت خيوط.قناة[مقاس]) {
    لكل س، ي في ش.مرقّم() {
        لو ي % ١٠٠٠ == ٠ و إلغ.اتلغى() { رجّع }
        لو س == هدف { _ = نتايج.جرّب_ابعت(ي) }
    }
}

دالة ابدأ() {
    خلي بيانات: [١٠٠٠٠٠٠]ص٦٤ = [٧؛ ١٠٠٠٠٠٠]
    حط مخزن: [٨]مقاس = [٠؛ ٨]
    خلي نتايج = خيوط.قناة[مقاس].على(مخزن[..])

    خلي ن = خيوط.طاقم(&نظام.مخصص_عمومي، دالة(ط: &ثابت خيوط.طاقم[مشكلة_بحث]): فاضي والا مشكلة_بحث {
        خلي إلغ = ط.الإلغاء()                                  // محلي في الجسم: العيال ياخدوه بالقيمة
        خيوط.لكل_متوازي(ط، بيانات[..]، دالة(_: &ثابت خيوط.طاقم[مشكلة_بحث]، جزء: []ثابت ص٦٤) ياخد(إلغ): فاضي والا مشكلة_بحث {
            دوّر(جزء، ٩، إلغ، نتايج)                            // «نتايج» بالمرجع من بره الطاقم؛ «إلغ» بالقيمة
            رجّع تمام(فاضي)
        }) والا { رجّع مشكلة(مشكلة_بحث.المهلة_خلصت) }

        خلي حالات = [ خيوط.حالة_اختيار.استلام(&نتايج)، خيوط.حالة_اختيار.مهلة(٥٠٠) ]
        طول ما صح {
            شوف خيوط.اختار(حالات[..]) {
                ٠ يبقى { لو فيه مكان = نتايج.جرّب_استلم() { اطبع("لقيته عند {مكان}") ؛ ط.الغي() ؛ رجّع تمام(فاضي) } }
                _ يبقى { ط.الغي() ؛ رجّع مشكلة(مشكلة_بحث.المهلة_خلصت) }
            }
        }
    })
    شوف ن { مشكلة(مشكلة_بحث.المهلة_خلصت) يبقى اطبع("مفيش ٩ في نص ثانية") ؛ _ يبقى {} }
}
```

The only two ways to wait on cancellation are visible: the worker polls `اتلغى()` at a granularity it chooses; the coordinator waits with `اختار` on a channel and a deadline. `إلغ` is a body-local, so the children take it by value (`ياخد(إلغ)` copies the reference; `&ثابت إلغاء: مبعوت`); `نتايج` is rooted in `ابدأ` and is captured by reference. When `طاقم` returns, every worker has already returned — the timeout cannot leave a thread behind.

### 3.4 The kernel: a tick counter, a UART ring, a per-CPU statistic, a spinlock (`نواة/بداية.عين`, rewritten parts)

```
هات ذرّيات
هات معدن

/// الدقّات — بتتزوّد في المعالج وبتتقرا في الرئيسية. مفيش «على مسؤوليتي» بقى.
حط الدقّات: ذرّيات.ذرّي[ص٦٤] = ذرّيات.ذرّي[ص٦٤] { }

/// بايتات جاية من الطرفية: المعالج بيحط والرئيسية بتاخد — منتج واحد ومستهلك واحد، يعني حلقة.
حط مخزن_الاستقبال: [٢٥٦]ط٨ = [٠؛ ٢٥٦]
حط استقبال: ذرّيات.حلقة[ط٨] = ذرّيات.حلقة[ط٨] { }

/// إحصائيات بيتكتب فيها من أكتر من مكان — فقفل دوّار بيملكها.
نوع إحصاء { مقاطعات: ص٦٤ ؛ بايتات_ضايعة: ص٦٤ }
حط إحصائيات: معدن.قفل_دوّار[إحصاء] = معدن.قفل_دوّار[إحصاء] { محمي: إحصاء { مقاطعات: ٠، بايتات_ضايعة: ٠ } }

/// لكل معالج نسخته: `tpidr_el1` بتشاور على كتلة المعالج اللي الإقلاع ظبطها من `صورة_الخيط()`.
@محلي_للخيط حط مقاطعات_المعالج_ده: ص٦٤ = ٠

@نداء(مقاطعة)
دالة معالج_المقاطعة() {
    خلي رقمها = اقرا_جهاز(واجهة_المقاطعات + 0xC)               // GICC_IAR
    _ = الدقّات.زوّد_مرتاح(١)
    مقاطعات_المعالج_ده += ١
    لو رقمها == مقاطعة_الطرفية {
        خلي ب = اقرا_بايت_الطرفية()
        لو مش استقبال.جرّب_ابعت(ب) { إحصائيات.جوه(دالة(إ: &إحصاء) { إ.بايتات_ضايعة += ١ }) }
    }
    إحصائيات.جوه(دالة(إ: &إحصاء) { إ.مقاطعات += ١ })
    اكتب_جهاز(واجهة_المقاطعات + 0x10، رقمها)                      // GICC_EOIR
}

دالة الرئيسية() {
    استقبال.استعمل(مخزن_الاستقبال[..])                            // قبل فتح المقاطعات (لحد W-6a)
    شغّل_المقاطعات() ؛ شغّل_المؤقّت()
    معدن.افتح_المقاطعات()
    طول ما صح {
        طول ما فيه ب = استقبال.جرّب_استلم() { اكتب_بايت(ب) }
        لو الدقّات.اقرا_مرتاح() ≥ ٤ { اخرج }
        معدن.نام_لحد_مقاطعة()
    }
    خلي ك = إحصائيات.جوه(دالة(إ: &إحصاء): ص٦٤ = إ.مقاطعات)
    اكتب_سطر("خلصنا")
}
```

Under `--من_غير_نظام` on arm64 with `ذرّيات = عتاد`, `الدقّات.زوّد_مرتاح(١)` is `ldxr/add/stxr/cbnz`; `إحصائيات.جوه` is `mrs daif; msr daifset,#2; ldaxr/stlxr` spin, body, `stlr; sev; msr daif`. With `-smp 2` and a PSCI bring-up of core 1 (K-M5) the same source is correct on both cores; the negative twin with `حط الدقّات: ص٦٤` and `+=` prints a wrong total.

### 3.5 Two cores without exclusives — an RP2040 board module exports the hooks, and starts core 1 with `حضّر`

```
//! لوحة بيكو (RP2040): نواتين M0+ من غير `ldrex`، فـ`ذرّيات = "قفل_عتاد"` في `عين.حزمة`.
//! المترجم بينده الرمزين دول حوالين كل قراية-تعديل-كتابة، ومش عارف حاجة عن `SIO`.
هات معدن
هات ذرّيات
هات خيوط

خلي قفل_الذرّيات: ط٣٢ = 0xD000_017C          // SIO SPINLOCK31

@تصدير @اسم("__ain_atomic_enter") @نداء(سي)
دالة ادخل_الذرّية(): ط٣٢ {
    خلي ح = معدن.امنع_المقاطعات()
    على مسؤوليتي { طول ما @اقرا_متقلب(قفل_الذرّيات زي *ط٣٢) == ٠ { ذرّيات.استنى_شوية() } }   // القراية بتمسك
    رجّع ح.كانت زي ط٣٢
}
@تصدير @اسم("__ain_atomic_exit") @نداء(سي)
دالة اطلع_من_الذرّية(كانت: ط٣٢) {
    على مسؤوليتي { @اكتب_متقلب(قفل_الذرّيات زي *ط٣٢، ١) }                              // الكتابة بتسيب
    معدن.استرجع_المقاطعات(معدن.حالة_مقاطعات { كانت: كانت زي ط٦٤ })
}

/// بدء النواة التانية: الحمولة هي اللي `حضّر` كتبته، والمصافحة على الـFIFO كود اللوحة.
حط كتلة_النواة_التانية: خيوط.خيط[فاضي] = خيوط.خيط[فاضي] { }
حط مكدس_النواة_التانية: [٤٠٩٦]بايت = [٠؛ ٤٠٩٦]
دالة ابدأ_النواة_التانية[ف: دالة() + مبعوت + مستقل](ف: ف) {
    أكيد(خيوط.حضّر(&كتلة_النواة_التانية، مكدس_النواة_التانية[..]، ف))
    مصافحة_الفيفو(عنوان_دالة("__ain_thread_entry")، &كتلة_النواة_التانية زي *فاضي، قمة(مكدس_النواة_التانية[..]))
}
```

`حضّر` and `خيط[ت]` touch no host item, so `هات خيوط` is legal on a board: only a call to `شغّل`, `قفل.امسك` or `قناة.استلم` would be `not-on-target` there.

### 3.6 A FreeRTOS task, a detached thread, and a thread-local

```
//! الحزمة `rtos_free` بتقدّم بديل لـ`نظام.مضيف` فيه `مضيف_اعمل_خيط` بتنده `xTaskCreateStatic` بـ`__ain_thread_entry`.
هات خيوط
حط كتلة_القارئ: خيوط.خيط[فاضي] = خيوط.خيط[فاضي] { }
حط مكدس_القارئ: [٢٠٤٨]بايت = [٠؛ ٢٠٤٨]
خلي قراءات: خيوط.قفل[[٨]ط١٦] = خيوط.قفل[[٨]ط١٦] { محمي: [٠؛ ٨] }

دالة ابدأ_المهام() {
    أكيد(خيوط.شغّل_على(&كتلة_القارئ، مكدس_القارئ[..]، دالة() {        // ماسكة حاجة بالمرجع؟ لأ — «قراءات» عامة، مش محلية
        طول ما صح { خلي ق = اقرا_الحساس() ؛ قراءات.جوه(دالة(ر: &[٨]ط١٦) { ر[٠] = ق }) ؛ وقت.نام(١٠) }
    }))
}
```

The closure captures nothing (a global is not a capture), so it is `مستقل` without `ياخد` — embedded's `ياخد()` was not a grammar production («repair 3»). A hosted detached thread is the same shape with `شغّل_على` on two globals, and ends when `ابدأ` returns (S8). A thread-local counter: `@محلي_للخيط حط عدّاد_الخيط: ط٦٤ = ٠` then `عدّاد_الخيط += ١` — TP-relative code, four threads print four distinct values.

### 3.7 What the library is made of — a ticket spinlock from the intrinsics (this is `مترجم/اختبارات/تجميع/26_قفل_دوّار.عين:13-24` without the assembler)

```
نوع تذاكر { دور: ط٣٢ ؛ بيخدم: ط٣٢ }
دالة امسك_تذكرة(ق: *تذاكر): ط٣٢ {
    على مسؤوليتي {
        خلي تذكرتي = @ذرّي_زوّد(&(*ق).دور، ١، مرتاح)
        طول ما @ذرّي_اقرا(&(*ق).بيخدم، اكتساب) ≠ تذكرتي { ذرّيات.استنى_شوية() }
        رجّع تذكرتي
    }
}
دالة سيب_تذكرة(ق: *تذاكر، تذكرتي: ط٣٢) { على مسؤوليتي { @ذرّي_اكتب(&(*ق).بيخدم، تذكرتي + ١، إطلاق) ؛ ذرّيات.صحّي_المستنيين() } }
```

On arm64 this is the same `ldaxr … stlxr` shape as the assembler golden; on x64 `lock xadd` and a `mov`; on Cortex-M0+ under `مقاطعات` the `@ذرّي_زوّد` becomes `mrs r, primask; cpsid i; ldr; add; str; msr primask, r` and the load and store stay plain. The pool that is not in the library: twelve lines over `طاقم` + `قناة[شغلانة].على(مخزن)` (minimal §4.6) — `ورشة` adds only work stealing, which is year-two library work either way.

---

## 4. Lowering per backend

### 4.1 Where the intrinsics enter, and the per-ISA table

Checker: names beside `عد_حاجز` (`مترجم/مدقق.عين:133`), dispatch beside it (`:10290-10294`), a `ذرّية_(ن، م، وسائط)` routine modelled on `حاجز_ذاكرة` (`:10433-10452`) that resolves the bare ordering like `صنف_الحاجز` (`:183-190`), types the pointer and value arguments, applies A1–A5, gates on `مش_آمن` like `اقرا_متقلب` (`:10403-10406`), and records a resolution kind `ح_ذرّي` beside `ح_حاجز` (`:385-386`) with operation, ordering and width in the payload; constants beside `حاجز_قراءة…` in `مترجم/برنامج.عين:472-482` with `اسم_الحاجز`'s twin for `--اطبع_الوسيط`. IR: the atomics *read* their arguments, so they take the normal `ع_داخلية` passthrough (`مترجم/تمثيل.عين:271-279`) and are **not** added to the four argument-less kinds at `مترجم/بناء_تمثيل.عين:1838-1843`. Generators: `اطلّع_ذرّية` beside `اطلّع_حاجز` (`مترجم/مولّد.عين:8830`, dispatched at `:8928`).

| Operation | arm64 v8.0 (today's encoder) | x64 (new encodings) | C backend | Cortex-M v7/v8-M | v6-M (`مقاطعات`) | RP2040 (`قفل_عتاد`) | RV32 Zalrsc / Zaamo-only | wasm32 |
|---|---|---|---|---|---|---|---|---|
| `اقرا` مرتاح / اكتساب / متتابع | `ldr` / `ldar` / `ldar` (`حمّل_مكتسب`, `مرمّز.عين:1237`) | `mov` | `__atomic_load_n(p, __ATOMIC_*)` | `ldr` / `ldr; dmb` | `ldr` (+`dmb`) | same | `lw` / `lw; fence r,rw` / `fence rw,rw; lw; fence r,rw` | `i32.load` |
| `اكتب` مرتاح / إطلاق / متتابع | `str` / `stlr` / `stlr` (`خزّن_محرّر`, `:1242`) | `mov` / `mov` / `xchg` | `__atomic_store_n` | `str` / `dmb; str` | `str` (+`dmb`) | same | `sw` / `fence rw,w; sw` / + `fence rw,rw` | `i32.store` |
| `زوّد`, `بدّل`, bit ops | `ld[a]xr; op; st[l]xr; cbnz` (`حصري`, `:1207`; `حمّل_حصري`/`خزّن_حصري`, `:1220-1235`, 16/32-bit widths added) | `lock xadd` / `xchg` / `lock cmpxchg` loop | `__atomic_fetch_add/exchange/and/or/xor` | `ldrex; op; strex; cmp; bne` | `mrs r, primask; cpsid i; op; msr primask, r` | `bl __ain_atomic_enter; op; bl __ain_atomic_exit` | `amoadd.w.{aq,rl,aqrl}` / `amoswap.w`; Zaamo-only → `مقاطعات` | plain RMW |
| `بدّل_لو` | `ld[a]xr; cmp; b.ne; st[l]xr` loop | `lock cmpxchg` | `__atomic_compare_exchange_n` (strong) | `ldrex/strex` loop | mask | hooks | `lr.w; bne; sc.w` loop (Zalrsc); Zaamo-only → refused under `عتاد` | `i32.atomic.rmw.cmpxchg` (single-thread: plain) |
| RMW ordering | `اكتساب`→`ldaxr/stxr`, `إطلاق`→`ldxr/stlxr`, `اكتساب_إطلاق`/`متتابع`→`ldaxr/stlxr`, `مرتاح`→`ldxr/stxr` | one encoding | `__ATOMIC_*` | `dmb` before/after per ordering | — | — | `.aq/.rl/.aqrl` | seq_cst |
| `@حاجز` كامل / قراءة / كتابة | `dmb ish` / `ishld` / `ishst` (implemented) | `mfence` / `lfence` / `sfence` (implemented) | `ain_fence_*` stubs (today; `__atomic_thread_fence` later) | `dmb` | `dmb` | `dmb` | `fence rw,rw / r,rw / rw,w` | nothing |
| `استنى_شوية` / `صحّي_المستنيين` | `wfe` (`استنى_حدث`, `:1179`) / `sev` (`ابعت_حدث`, `:1189`) | `pause` / nothing | `__asm__` stubs | `wfe` / `sev` | same | same | `pause` (Zihintpause) or `nop` / nothing | `nop` / nothing |
| `امنع_المقاطعات` / `استرجع` / `افتح` / `نام_لحد_مقاطعة` | `mrs x, daif; msr daifset, #2` / `msr daif, x` / `msr daifclr, #2` / `wfi` (`استنى_مقاطعة`, `:1184`) | `pushfq; pop; cli` / `push; popfq` / `sti` / `hlt` | `__asm__ volatile` per arch | `mrs r, primask; cpsid i` / `msr primask, r` / `cpsie i` / `wfi` | same | same | `csrrci t, mstatus, 8` / `csrs` / `csrsi` / `wfi` | refused |

Notes. (1) The x64 encoder has fences only (`مشفر_س٦٤.عين:831-845`); `lock xadd` (`F0 [66|REX.W] 0F C1 /r`), `lock cmpxchg` (`F0 … 0F B1 /r`), `xchg` (`[66|REX.W] 87 /r`) and the byte forms (`0F C0`, `0F B0`, `86`) are ~120 lines beside the SSE encoders, judged by capstone byte-for-byte. (2) The C backend uses GCC/clang `__atomic_*` builtins on the byte-slot model (a plain `uint32_t*` — no `_Atomic`, no `<stdatomic.h>`, so `__STDC_NO_ATOMICS__` never matters), the dialect the route already requires for `__builtin_*_overflow` (U2 G-C7); under `مقاطعات`/`قفل_عتاد` it emits the bracket itself, so the witness never depends on `libatomic`. (3) On arm64 the seq_cst default is one instruction per load/store — `ذرّي[ت]` without twins costs nothing there; on x64 it costs one `xchg` per seq_cst store (D-29's reopening clause measures it). LSE (`ldadd`/`cas`/`swp`) is a later `--ميزات=lse`; the C route gets it from clang. (4) 32-bit rows land with their backends (Topic 3's D-24 order); until then the C route is the witness for Cortex-M and RV32.

### 4.2 Threads, stacks and TLS per OS

| Concern | Windows arm64 / x64 (`بره "kernel32"`) | Linux arm64 / x64 (raw syscalls) | macOS (parked to 2026-09-22, `بره "libSystem"`) | freestanding / RTOS |
|---|---|---|---|---|
| create / join / exit | `CreateThread` (`STACK_SIZE_PARAM_IS_A_RESERVATION`), `WaitForSingleObject`, `ExitThread`, `CloseHandle` | `clone` (220/56, present in the tables) with Zig's flags through `@مدمج اعمل_خيط_خام`; join = `futex` on the `CLONE_CHILD_CLEARTID` word (= `خيط.خلص`); exit = `exit` (93/60) | `pthread_create` / `pthread_attr_setstacksize` / `pthread_join` | the core-start routine or the RTOS; `حضّر`'s payload |
| wait / wake | `WaitOnAddress`, `WakeByAddressSingle/All` — `dumpbin /exports kernel32.dll` on this machine says which DLL exports the trio before a line is written (D-18) | `futex` 98/202 `FUTEX_WAIT|WAKE|PRIVATE`; 32-bit 4-aligned words everywhere in the library | `__ulock_wait2` / `__ulock_wake` | `wfe`/`sev` spin, or the RTOS's notifications |
| stack | `CreateThread` reserves; guard from the loader; `شغّل_على` uses the slice for block + env only (S2) | `mmap` + `mprotect(PROT_NONE)` (226/10) on the lowest page in `مضيف_احجز_مكدس`; joiner unmaps | `pthread_attr` | caller slice |
| cpu count / yield / name | `GetActiveProcessorCount(ALL_PROCESSOR_GROUPS)` / `SwitchToThread` / `SetThreadDescription` | `sched_getaffinity` 123/204 (bit count; cgroup quota later) / `sched_yield` 124/24 / `prctl(PR_SET_NAME)` 167/157 | `sysctlbyname("hw.logicalcpu")` / `sched_yield` / `pthread_setname_np` | descriptor `الأنوية` / `استنى_شوية` / — |
| TLS storage | `.tls` section (init image + zero-fill) and an `IMAGE_TLS_DIRECTORY64` in `.rdata`, data directory 9 (`دليل_الخيوط`, `مترجم/ملف_تنفيذي.عين:139`); `_tls_index` | `PT_TLS` beside `PT_GNU_STACK` (`مترجم/ملف_إلف.عين:948-958`); variant I on aarch64, variant II on x86-64 | `__DATA,__thread_vars` descriptors, call through the thunk | the same `PT_TLS`/raw image; the kernel copies it per CPU |
| TLS access | arm64: `ldr x8,[x18,#0x58]; ldr w9,[_tls_index]; ldr x8,[x8,x9,lsl #3]; add x8,x8,#off` (`x18` reserved at `مرمّز.عين:87`); x64: `mov rax,gs:[0x58]; mov ecx,[_tls_index]; mov rax,[rax+rcx*8]; lea rax,[rax+off]` | aarch64: `mrs x8,tpidr_el0; add x8,x8,#(16+off)`; x86-64: `mov rax,fs:0; lea rax,[rax-size+off]` | thunk | `مؤشر_الخيط`: `mrs tpidr_el1` / `gs` / `tp` / `bl __ain_tp` |
| per-thread setup | the loader, for `ابدأ` and every `CreateThread` | `_start` allocates the main block (`.bss`, sized from the writer), copies `p_filesz`, zeroes the rest, `msr tpidr_el0` / `arch_prctl(ARCH_SET_FS)` (158) before `__ain_init` (`بيئة_التشغيل.عين:100`, `تشغيل_س٦٤.عين:392-403`); children get a copy in the `مخ` block and `CLONE_SETTLS` | dyld / pthreads | the kernel sets TP per core before the first access |
| C backend | `_Thread_local` | the `struct __ain_tls` template + `__ain_tp()` + `_start` TCB setup (L5); fallback = refusal by name | clang's | template + `__ain_tp()` |
| trampoline | `__ain_thread_entry` is the `LPTHREAD_START_ROUTINE` | the child branch after `clone` in `اعمل_خيط_خام` jumps to `__ain_thread_entry` | pthread start routine | the core's first frame |

### 4.3 The trap election

`اطلّع_فخ_من_غير_نظام` (`بيئة_التشغيل.عين:428-449`) and the hosted `__ain_trap` gain P1's election: an LL/SC loop on `__ain_panicking` emitted with `مرمّز.حصري` (~15 words), `lock cmpxchg` on x64, `__atomic_compare_exchange_n` in the C runtime; the loser parks in the existing `wfi` loop freestanding and on `WaitOnAddress`/`futex` over a constant word hosted.

---

## 5. Migration of existing code and tests

No user program has threads, so nothing breaks; what changes is listed so it is done, not discovered.

1. **The compiler** (`مترجم/`, عين-٠ by D-15) uses none of this and cannot; the byte-identical fixpoints (`test_c_selfhost.py`, `test_x64_selfhost.py`, `test_linux_selfhost.py`) are the guard that W-0…W-7 changed nothing they should not. One measured exception: the self-hosted compiler links `مكتبة/`, so W-8's lock word is on its allocation path — the build time before/after is D-31's oracle. `bootstrap/مكتبة٠/` is untouched (D-13).
2. **`نواة/بداية.عين`**: `الدقّات: ص٦٤` (`:397`) → `ذرّيات.ذرّي[ص٦٤]`; the handler's `على مسؤوليتي { الدقّات = الدقّات + ١ }` (`:448`) → `الدقّات.زوّد_مرتاح(١)`; `دقّاتها()` (`:226-228`) loses its `على مسؤوليتي`; `افتح_المقاطعات` (`:469-473`) → `معدن.افتح_المقاطعات()` (kept as the boot-only enable — minimal's replacement by `استرجع_المقاطعات` cannot enable from a never-saved state); `وقّف_للأبد`'s `wfi` (`:231-235`) → `معدن.نام_لحد_مقاطعة()`. The 23 `@تجميع` blocks for `mrs/msr/tlbi/dc` stay — they are not concurrency. `--خام --أساس_الصورة` and `test_kernel_qemu.py:88-90` stay; `boot(extra)` (`:105-118`) takes `-smp 2` after the PSCI bring-up.
3. **`مترجم/اختبارات/تجميع/26_قفل_دوّار.عين`** stays as the assembler's golden and becomes the oracle for the intrinsic path: `اختبارات/ذرّيات/01_قفل_بالجوّانية.عين` prints the same `0 1` from `@ذرّي_بدّل_لو` on all three backends, and the decoder walk asserts the words are `ldaxr`/`stlxr`. The 41 `@تجميع` programs and the 22 `بدون_نظام` programs are unaffected; `SUITES_AGREED_AT_LEAST` and `AGREED_AT_LEAST` keep their floors when `ذرّيات/` and `خيوط/` are added, and the ratchet starts from the new corpora's first green run. `اختبارات/حواجز/04_حوالين_المتقلب.عين` gains a sibling pairing `@اكتب_متقلب` with `@ذرّي_اكتب(…، إطلاق)`. `بدون_نظام/06_معالج_مقاطعة.عين` gains a twin sharing a `حلقة[ط٨]` with the handler (H1's positive case) and a negative twin calling `قفل.امسك` from a handler.
4. **`مكتبة/نظام/`**: the twelve items go on the surface `نظام/مضيف.عين` (Topic 1's) and into `ويندوز.عين` (kernel32 block `:7-59` gains the nine imports) and `لينكس.عين` (tables `لينكس_arm64.عين:40-62`, `لينكس_x64.عين:20-41` gain `futex`, `sched_getaffinity`, `sched_yield`, `mprotect`, `set_tid_address`, `prctl`, `nanosleep`, `arch_prctl`); `نظام/معدن.عين` omits them. `مكتبة/نظام.عين:11`'s comment becomes the lock word (or, under the D-31 fallback, the rule «المخصص ده لخيط واحد — للخيوط استعمل `خيوط.مخصص_مشترك`»). `مكتبة/ذاكرة.عين:16` gains `: مشترك`.
5. **`مكتبة/README.md:377-383`**: `خيوط.*` leaves the "not here" list; `ذرّيات`, `معدن`, `خيوط` get sections in the README's table form.
6. **Spec sample §22** (`٠٥-أمثلة.md:1038-1070`) is replaced by §3.1 (hosted) and §3.4 (kernel) side by side; `test_spec_samples.py` picks up the hosted one as a host-only sample (D-14 makes samples the completeness gauge).
7. **`مترجم/سواق.عين:229-231`** help text gains `--ذرّيات=`; `شغّل`/`اختبر` forward it and `--هدف` (`:1827-1837`, `:2006-2015`).
8. **Existing programs**: no keyword, no operator and no prelude *function* is added or renamed; the only new prelude names are three trait names, and a user type named `مبعوت` shadows the prelude legally (`02-lexical.md:69`). `&ثابت ده` changes no existing program: no program can contain it today.

---

## 6. Work items

**Calibration** (U3 §1.4, Appendix B): x64 ≈ 4,450 lines of عين to corpus parity in 13 h and full parity in ~46 h; the C backend 6,261 lines to a fixpoint in ~26 h. What made that fast was reuse of the word size, the IR, the ABI shape, the writers and the local CPU. Threads reuse the IR and the writers' *shape* but not their content — TLS is a new segment/directory in each writer and a new access sequence in each selector; the host substrate is new imports plus one trampoline with three bodies; the library is ~1,700 lines of *concurrent* code whose bugs are interleavings. The honest band is 3–8× the x64 per-line rate; the rows below are priced at it. "Cadence" = one measured day of the log's working mode (an oracle at hand, one file per concern, corpus green before the next slice); "conventional" = one engineer at ordinary pace.

| # | Item | Anchors | Lines (عين / py) | Cadence | Conv. | Depends on | Oracle |
|---|---|---|---|---|---|---|---|
| **W-0** | `&ثابت ده`: `receiver` production, receiver kind in the checker, R1–R4 of §2.5 (method call on immutable places, `ده` typed `&ثابت` in the body, field-assign refusal, object formation from immutable places), `@اشتق`/vtable wrapper unchanged | `03-grammar.md:29`; `مترجم/محلل_نحوي.عين` (params/receiver); `مدقق.عين:1076-1082`, `:12600-12620` (receiver check), `:220`-region of `04` for objects | 300 / 120 | 0.75 | 4 | — | 8 goldens (`اختبارات/مستقبل_ثابت/`), 5 negatives matched by form; **the three self-host fixpoints unchanged** (the compiler contains no `&ثابت ده`) |
| **W-1** | Five intrinsics + `اكتساب_إطلاق`: checker (`ذرّية_`, `ح_ذرّي`, A1–A5, `مش_آمن` gate), IR passthrough, arm64 LL/SC selection + 16/32-bit widths, x64 `lock` encodings + selector, C `__atomic_*`; `مكتبة/ذرّيات.عين` (`ذرّي[ت]` + twins, `علم`, `مرة_واحدة`, `كسول`, `حلقة`, `قافل`, `محلي_بس`, `@مدمج` hints); goldens | `مدقق.عين:133, 183-190, 385-386, 10290-10294, 10403-10406, 10433-10452, 1888-1894`; `برنامج.عين:472-482`; `بناء_تمثيل.عين:1838-1843`; `مولّد.عين:8830-8845, 8928`; `مرمّز.عين:1174-1247`; `مشفر_س٦٤.عين:831-845`; `سي.عين:1812-1828, 5155-5166` | 1,300 / 350 | 1 | 6 | W-0 (for `&ثابت ده` methods) | decoder walk asserting `ldar/stlr/ldaxr/stlxr` per ordering (`arm64_decoder.py`, written from the manual, `test_stage1_barriers.py:9-20` pattern) + `مفكّك.عين` round trip; capstone on every `lock`-prefixed byte; clang `-S` on the C output; `Stage0StillRefuses` for `@ذرّي_*`; `اختبارات/ذرّيات/` ≥ 10 programs on five targets |
| **W-2** | `مكتبة/معدن.عين`: `@مدمج` IRQ four with three backend bodies, `من_غير_مقاطعات`, `قفل_دوّار`, reached-only refusal on hosted targets; kernel migration (§5.2); PSCI `CPU_ON` bring-up of core 1 in `نواة/` (conduit verified from the device tree before a line is written) + the `-smp 2` spinlock test; the racy twin | `مولّد.عين:1141-1148` (`صنف_المدمج`), `:5973-5985` (lazy refusal shape); `سي.عين:2943-2950`; `نواة/بداية.عين:226-236, 397, 443-473`; `test_kernel_qemu.py:105-118` | 550 + 150 kernel / 150 | 1 | 5 | W-1 | QEMU `virt -smp 2`: both cores increment one `قفل_دوّار[ص٦٤]`-protected counter 10⁵ times, UART prints `200000`, with `-m` perturbation; the twin without the lock **must print a wrong total before the harness is trusted**; IRQ nesting: `mrs daif` after the handler equals the value before; `mps2-an385` via the C route with `--ذرّيات=مقاطعات` and a fake `__ain_atomic_enter` that counts calls |
| **W-3** | Descriptor: `ذرّيات` field + `.هدف` key + `عين.حزمة` key + `--ذرّيات=` + refusals (§2.3); `مؤشر_الخيط` key; `هدف.الذرّيات`/`طريقة_ذرّيات`; strategy comment in emitted C; `شغّل`/`اختبر` forwarding | Topic 1's `وصف_الهدف` and `مكتبة/هدف.عين`; `سواق.عين:89-103, 229-231, 1827-1837, 2006-2015`; `سي.عين:791-848` | 170 / 60 | 0.25 | 1 | Topic 1 W-1 (descriptor) | negative goldens for each refusal; `--ذرّيات=مقاطعات` on `arm64` refused by form; the C header shows the strategy |
| **W-4** | `@محلي_للخيط`: registry (`مدقق.عين:193-207`), L1 checks, TP-relative access in both selectors keyed on `مؤشر_الخيط`, PE `.tls` + directory 9, ELF `PT_TLS`, `_start` TCB setup on two ISAs, `صورة_الخيط` builtin, C-route template struct + `__ain_tp()` + C `_start` (L5), `__ain_tp` default body for `"دالة"` | `مدقق.عين:193-207`; `مولّد.عين:785`; `ملف_تنفيذي.عين:139`; `ملف_إلف.عين:33-38, 948-958`; `بيئة_التشغيل.عين:100`; `تشغيل_س٦٤.عين:392-403`; `سي.عين:803-813` | 750 / 220 | 1.25 | 6 | W-3 | a program writing a thread-local from four threads prints four distinct values on each OS; `dumpbin /headers` shows directory 9; `readelf -l` (WSL) shows `PT_TLS` with the expected `p_memsz`/`p_align`; `gdb` reads the variable per thread (`test_dwarf_linux.py` already talks to gdb); the main-thread block is tested alone first |
| **W-5** | Host substrate: the twelve surface items in `نظام/مضيف.عين`, `ويندوز.عين`, `لينكس.عين`; syscall numbers in both tables; `@مدمج اعمل_خيط_خام` with three bodies; guard-page stacks; the trap election in both runtimes and the C runtime | `ويندوز.عين:7-59, 344-352`; `لينكس.عين:264-272`; `لينكس_arm64.عين:40-62`; `لينكس_x64.عين:20-41`; `بيئة_التشغيل.عين:426-456, 1134-1140`; `تشغيل_س٦٤.عين:646-653`; `سي.عين:795-835` | 750 / 150 | 1.25 | 6 | W-4, Topic 1's surface binder | `dumpbin /exports kernel32.dll` before writing `WaitOnAddress`; a two-thread program on Windows arm64/x64, WSL arm64, `ainbox` x64 (never with a pty), and the C route; two threads trapping together print one line |
| **W-6** | `مكتبة/خيوط.عين`: `خيط`, `حضّر`, `شغّل_على`, `شغّل`, `دخول_الخيط`, `طاقم`/`طاقم_على`/`سياسة_الطاقم`, `إلغاء`, `قفل`/`ماسك`/`جوه`, `منبّه`, `قناة` (+`على`, `_بمهلة`), `طرف_قناة`, `اختار` (per-case waiter lists), `لكل_متوازي`/`_بكتابة`, `عدد_المعالجات`, `سيب_الدور`, `خيوط.لينكس`; **W-6a** constant evaluator learns `&global`/`global[..]` (a `ث_عنوان_عام` kind with `ث_مؤشر_دالة`'s fixup) | `برنامج.عين:56-74`; `مكتبة/README.md:377-383`; the surface | 1,650 / 450 | 2 | 12 | W-5, W-7 | the `خيوط/` corpus (§3's programs + crew error propagation, close semantics, `اختار` with a deadline, `مرة_واحدة` from eight threads) on five targets, three outcomes, hang = crash by timeout; the stress corpus (W-9) |
| **W-7** | Checker: structural `مبعوت`/`مشترك`/`مستقل` (memoised, coinductive), `[UNSAFE] "طبّق"`, `محلي_بس`, supertrait enforcement (`مخصص: مشترك`), R-C1/R-C2 as bound checks, **R-C3 look-through (F4)**, `@بيستنى` + H1, lint `lock-bypassed`, the private-defaulted-field and `عام(قراءة)`-in-literal rules of K-M4 | `مدقق.عين:11201-11205` (`سجّل_حر`), `:11221-11296` (`إغلاق_ماسك`), `:11242-11246`, `:11293`, `:11429-11437`, `:1488-1496`, `:1207-1211`, `:7054-7070`, `:3955-3960`; `محلل_نحوي.عين:1178-1181`; `04-semantics.md:220` | 900 / 250 | 1 | 5 | W-0, W-1 | `test_stage1_checker.py`-style negatives for A2, A3, M1, R-C1, R-C2 (body-local, loop-local, helper-local, grand-child), R-C3 (by-value outer capture), H1, the supertrait, each matched by message *form*; "empty program, no error" is itself a failure (`silent-checker-abort.md`); the K4 literal test **before** K-M4 is relied on |
| **W-8** | `نظام.مخصص_عمومي` lock word; `ساحة`/`مخزن` `مشترك` impls with the contract; `مراقب` owner-thread trap | `مكتبة/نظام.عين:8-22`; `ذاكرة.عين:16-27, 146-180` | 100 / 40 | 0.15 | 1 | W-7 | **self-host build time before/after** (three runs each, median); > 2 % triggers D-31's fallback; `مراقب` over a `ساحة` used from two threads traps |
| **W-9** | Oracles: `ذرّيات/` + `خيوط/` corpora on five targets; the deterministic-output stress corpus (N×M `زوّد` = N·M; producers/consumer sums; `مرة_واحدة` once; `قفل[قايمة]` length; crew first-error survivor count; `اختار` no case starves over 10⁵ rounds) at 1/2/64 threads × 20 runs; **the racy twin** (`+=` for `زوّد`, direct write for `جوه`) must fail on at least one target; **TSan through the C route** (`--هدف سي-لينكس-x64`, `clang -fsanitize=thread` on `ainbox`, one seeded race confirmed first) as the fourth witness, never a gate (O-1) | `bootstrap/tests/test_linux_corpus.py:18-30`; `sweep.py`; `linux-x64-test-box.md` | 0 / 900 | 0.75 | 4 | W-6 | itself |
| **W-10** | Spec and roadmap text (§7), glossary rows, README sentence | `docs/مواصفة/٠٢ ٠٣ ٠٤ ٠٥ ٠٦ ٠٧`, `docs/spec-en/*`, `docs/خريطة-الطريق.md:945`, `docs/roadmap-en.md`, `docs/معجم-المصطلحات.md` | — | 0.5 | 2 | all | `test_spec_samples.py` on §3.1 |
| **W-11** | macOS: `نظام/ماك.عين` over `libSystem` (`pthread_*`, `__ulock_*`, `sysctlbyname`), Mach-O `__thread_vars` | after 2026-09-22 and the Mach-O writer | 350 / 100 | 0.5 | 3 | W-5, Mach-O | the Mac judges (D-18) |
| **W-12** | 32-bit rows: Thumb-2, v6-M `مقاطعات`, RP2040 `قفل_عتاد`, RV32 with/without A, wasm32 single-thread | with their backends (Topic 3's D-24/D-26); C route first | per backend | — | — | Topic 3 | `lm3s6965evb`, `mps2-an385`, `sifive_e`, Pico 2 by UF2 |

**Totals** (W-0…W-10): ≈ 6,500 lines of عين (incl. 150 kernel) and ≈ 2,700 of Python; **≈ 9.9 cadence days**, ≈ 52 conventional days — inside the judge's 8–10 / 45–55 band, with W-0 (0.75) and R-C3 (+0.3, inside W-7) added on top of the winner's rows and W-1/W-6 re-costed toward minimal's. **Order**: W-0 → W-1 → W-2 (the kernel consumes atomics the same day and `-smp 2` is the first multi-core witness) → W-3 → W-4 → W-7 (markers and rules before any thread exists, so the `خيوط` goldens are written against the final rules) → W-5 → W-6/W-6a → W-8 → W-9 → W-10; W-11/W-12 when their oracles exist. Every oracle exists before the code it judges (D-18; `verify-the-oracle-first`); every corpus program is scored with three outcomes and a hang is a crash (`crash-is-a-third-outcome`).

---

## 7. Spec amendments and the roadmap decisions

Arabic first (D-10, «repair 14»): the normative text goes into `docs/مواصفة/`; `docs/spec-en/` mirrors it. Each entry gives the Arabic gist of the new text and what it replaces.

### 7.1 Specification

- **٠٤ §21 (`٠٤-الدلالة.md:464-466`; mirror `04-semantics.md:442-444`) — rewrite; the title loses «(مش في السنة الأولى)».** «**التزامن.** اللغة فيها خمس دوال جوّانية وصفتين وقاعدة واحدة، ومفيش غير كده. `@ذرّي_اقرا(م، ترتيب)` و`@ذرّي_اكتب(م، ق، ترتيب)` و`@ذرّي_زوّد(م، ن، ترتيب)` و`@ذرّي_بدّل(م، ق، ترتيب)` و`@ذرّي_بدّل_لو(م، قديم، جديد، ترتيب)` على `*ت` من نوع صحيح أو مؤشر أو `منطقي`، جوه `على مسؤوليتي`، والقراية-التعديل-الكتابة بترجّع القديم؛ والترتيب **اسم مجرّد** من خمسة — `مرتاح` `اكتساب` `إطلاق` `اكتساب_إطلاق` `متتابع` — زي `@حاجز(نوع)` بالظبط، ومفيش نوع في اللغة بيوصف ترتيب؛ وقراية بإطلاق أو كتابة باكتساب غلط ترجمة. المحاذاة طبيعية وإلا السلوك غير معرّف. نموذج الذاكرة هو بتاع C11 لا أكتر ولا أقل، وحواجز §15 هي حواجزه (`قراءة` اكتساب، `كامل` إطلاق ومتتابع، `كتابة` تخزين-تخزين بس، `مترجم` إشارة). طريقة تنزيل الذرّيات صفة البناء كله — `ذرّيات = عتاد | مقاطعات | قفل_عتاد` — مش صفة مكان النداء؛ `مقاطعات` مرفوضة على أكتر من نواة، و`قفل_عتاد` بتنده `__ain_atomic_enter`/`__ain_atomic_exit` اللي اللوحة بتصدّرهم. `@محلي_للخيط` على متغير عام بمهيّئ ثابت مطوي بيدّي نسخة لكل خيط — لكل معالج في صورة من غير نظام — بتتوصل من مؤشر الخيط اللي الواصف بيسمّيه (`مؤشر_الخيط`). تلات صفات علامة بتتحسب من تركيب النوع وبتتسمّى في القيود: `مبعوت` و`مشترك` و`مستقل` (الجدول في الجزء ٧ §9)؛ وتطبيقها بالإيد `على مسؤوليتي طبّق … { }` في وحدة النوع نفسه وبجسم فاضي. الإغلاق اللي ماسك بالمرجع بيتقبل مكان `مبعوت` **بس** جوه جسم `طاقم(…)` و**بس** للأسامي اللي الجسم نفسه ماسكها من بره النداء (§9). الدالة اللي بيوصل لها معالج `@نداء(مقاطعة)` ما تنفعش تنده دالة عليها `@بيستنى`. الفخ أو `وقّف` على أي خيط بينهي العملية بعد ما خيط واحد يكسب حق الإبلاغ؛ مفيش فكّ. الباقي — الخيوط والطاقم والأقفال والقنوات — مكتبة (الجزء ٧ §9)، ونفس الأسامي بتشتغل فوق الأقفال الدوّارة وتقنيع المقاطعات في `معدن`. سباقات البيانات مش ممنوعة في السنة الأولى؛ اللي ممنوع: بعت مؤشر خام أو مرجع بيتغيّر أو نوع لخيط واحد لخيط تاني من تشغيل مفحوص، ومسك متغيّر محلي بيتغيّر بالمرجع في عيل طاقم، والاستنى من معالج مقاطعة. لو `async` نزلت يوماً ما هتكون تحويل صافي وقت الترجمة لآلة حالات فوق `طاقم`/`إلغاء`/كلمات الاستنى مع منفّذين من عند المستخدم. مفيش خيوط خضرا، ومفيش مجدول وقت تشغيل.»
- **٠٤ §1.3 (`04-semantics.md:49-53`)** — the "known limitation" paragraph is replaced by the fourth receiver: «`&ثابت ده` (مرجع للقراية بس: بيتنده على `خلي` وعلى `&ثابت`)»; the sentence «first on the list of things to add» becomes «اتضافت في قرار D-30».
- **٠٤ §5 (structs)** — two sentences (K-M4): «الحرفية تقدر تسمّي حقل `عام(قراءة)` من أي وحدة (الإنشاء مش إسناد)، وتقدر تسيب أي حقل ليه قيمة افتراضية، خاص أو عام».
- **٠٤ §7 (traits/objects)** — one sentence: «كائن صفة من مكان ثابت (`خلي` أو `&ثابت`) بيتكوّن لو كل دوال الصفة المطلوبة مستقبِلها `ده` أو `&ثابت ده`»; and «الصفات الأم بتتفحص عند `طبّق`» (supertraits enforced).
- **٠٤ §9 (closures, `:258`)** — «أو تمررها لخيط» → «أو تمررها لمكان عايز `مستقل`؛ وجوه جسم `طاقم` مكان عايز `مبعوت` — بس للأسامي اللي الجسم ماسكها من بره النداء، ولا محلي في الجسم ولا في مساعد استلم `&ثابت طاقم`»; plus the look-through decision paragraph (R-C3) in the *Decision (stage 1)* form the section already uses.
- **٠٤ §13.1 rule 3** — add «(قيد `مبعوت`/`مستقل` هو اللي بيوصّل الحكم ده للخيوط؛ والمرجع المتخزّن جوه قيمة لسه بيعدّي من غير فحص)». **§13.2** — the year-two list gains «المسك المتغيّر بالمرجع جوه الطاقم، والاستعمال بعد البعت، والماسك بعد `سيب` في نفس الإطار».
- **٠٤ §14** — «يعني `ذرّي[ط٣٢] { }` و`قفل[ت] { محمي: … }` حرفيات ثابتة تنفع في العام».
- **٠٤ §15** — the fence paragraph of §2.2; the list of what `على مسؤوليتي` unlocks gains «الدوال الجوّانية الذرّية، وتطبيق `مبعوت`/`مشترك` بالإيد».
- **٠٤ §19** — the four sentences of S6–S8 (the election, `exit_group`, the hook on the trapping thread, `ابدأ` ends every thread).
- **٠٢ §9.5 (`٠٢-البنية-اللفظية.md:296`, `:311`)** — attribute row: `@محلي_للخيط` «نسخة لكل خيط (لكل معالج من غير نظام)؛ مهيّئ ثابت مطوي؛ مفيش تنضيف؛ من `مؤشر_الخيط`»; new row `@بيستنى` «للمكتبة بس: الدالة ممكن تستنى؛ مرفوضة على طريق من `@نداء(مقاطعة)`»; intrinsic row: the five with `@ذرّي_بدّل` and «الترتيب اسم مجرّد من خمسة: `مرتاح اكتساب إطلاق اكتساب_إطلاق متتابع`». The prelude list §9.4 gains `مبعوت مشترك مستقل`.
- **٠٣ (`03-grammar.md:29`, `:42`)** — `receiver` with `"&" "ثابت" "ده"`; `impl_decl = [ UNSAFE ] "طبّق" …`; the designed-out-ambiguities row «`على مسؤوليتي` قبل `طبّق`: نفس الدمج اللي قبل `دالة`».
- **٠٦ §2.9 / §3 (`06-bootstrap-subset.md:87`)** — «`&ثابت ده`، و`@بيستنى`، وصفات العلامة» join «`@محلي_للخيط`، والخيوط والذرّيات» in the not-in-عين-٠ list; D-15's sentence: the compiler may implement them and may not use them.
- **٠٧ §7 (allocators)** — «`مخصص: مشترك`: كل مخصص بيتشحن آمن للخيوط؛ `نظام.مخصص_عمومي` مقفول بكلمة واحدة؛ `ساحة` و`مخزن` بيسلّموا ما يتشاركوش — عقد مكتوب لحد ما النقل الخطي يخلّيه ميكانيكي — و`مراقب` بيوقع لو خيط تاني استعملهم».
- **٠٧ §9 (`٠٧-المكتبة-الأساسية.md:226-239`) — rewrite as three tables** (`ذرّيات`، `معدن`، `خيوط`) with the signatures of §2.15 in the `الحاجة | التوقيع | معناها` form, a "Reads as" column («اعمل كده جوه القفل»، «الطاقم كله لازم يخلص»، «حط في الحلقة وهات من الحلقة»، «ابعتلي وأنا هستلم»، «اختار اللي جاهز»، «الغي الباقي»، «المنبّه بينبّه اللي نايم»، «شغّله على المكدس ده»), the marker-derivation table of §2.6, the three hobbyist sentences as the opening, the title without «(السنة التانية)», and the closing sentence: «والنوى بتكتب كل حاجة زي دي كمتغير عام بحرفية؛ القفل بيملك بياناته للكتابة بـ`عام(قراءة)`؛ `قفل_دوّار.امسك` بتمنع المقاطعات المحلية وبتحفظ الحالة في الماسك؛ و`حلقة[ت]` هي طابور المعالج للرئيسية ومش محتاجة قارن-وبدّل».
- **٠٧ §10** — the `عين.حزمة` table gains `ذرّيات = "…"`; the CLI gains `--ذرّيات=`.
- **٠٥ §22 (`٠٥-أمثلة.md:1038-1070`)** — replaced by §3.1 and §3.4 side by side, outputs `190` / `1` and the kernel's UART lines; closing sentence: «خيوط النظام والقنوات والأقفال والذرّيات كلها أنواع مكتبة فوق خمس دوال جوّانية وسطح مضيف من اتناشر دالة (وفوق أقفال الدوران وتقنيع المقاطعات للنوى)؛ الطاقم بيستنى قبل ما يرجع؛ والإغلاق اللي بيروح لخيط منفصل بياخد اللي بيلقطه بالقيمة (`ياخد`)، واللي بيروح للطاقم بيمسك بس أنواع التزامن والبيانات اللي للقراية. مفيش خيوط خضرا، ومفيش بيئة تشغيل غير متزامنة».
- **Targets appendix (Topic 3's `ملحق-الأهداف.md`)** — rows for `ذرّيات` defaults and `مؤشر_الخيط` per target; the per-ISA table of §4.1.
- **`README.md`** — the D-2 sentence with M4's second half.

### 7.2 Roadmap (`docs/خريطة-الطريق.md` §5 after D-19 at `:945`; mirror `docs/roadmap-en.md`)

Numbering («repair 15»): Topic 1 takes D-20 and O-6–O-7, Topic 3 takes D-21–D-28 and O-8–O-13 (its D-20–D-27/O-6–O-11 shifted by one), Topic 2 takes **D-29–D-31 and O-14–O-15**; if the merge order differs, only the numerals change.

> **D-29 — الخيوط: خمس عمليات ذرّية وصفتين وقاعدة في اللغة، والباقي مكتبة على تلات وحدات، والنواة أولاً.** *اتقرر (٢٠٢٦-٠٩-١٣).* اللغة بتاخد `@ذرّي_اقرا/اكتب/زوّد/بدّل/بدّل_لو` بترتيب اسم مجرّد زي `@حاجز`، و`@محلي_للخيط` من `مؤشر_الخيط` بتاع الواصف، و`@بيستنى` مع قاعدة معالج المقاطعة، وتلات صفات علامة (`مبعوت`/`مشترك`/`مستقل`) بتتحسب من التركيب وبتتفحص كقيود عادية عند مكان النداء، و`على مسؤوليتي طبّق` لتطبيقها بالإيد — ومفيش غير كده. `ذرّيات = عتاد | مقاطعات | قفل_عتاد` صفة البناء كله. المكتبة: `ذرّيات` (نقية)، و`معدن` (تقنيع المقاطعات بـ`@مدمج`، والقفل الدوّار اللي ماسكه بيحفظ الحالة)، و`خيوط` فوق سطح `نظام.مضيف` — والباب الرئيسي `طاقم`: **دالة** بتشغّل وبتستنى الكل قبل ما ترجع وأول مشكلة بتلغي الباقي؛ القفل بيملك بياناته (`قفل[ت]` و`جوه`)؛ والقناة ليها `اختار` على أطراف من غير نوع؛ والإلغاء رمز تعاوني صريح؛ وكل حجز باين: `شغّل(مخ، …)` أو `شغّل_على(&خ، مكدس، …)` أو `حضّر`. **البدايل اللي اترفضت:** (١) `خيوط.شغّل(ف)` زي المواصفة — بتحجز من غير ما تسمّي مخصص، ضد ٠٤ §١٣ حكم ١؛ (٢) نطاق كقيمة بتستنى في تنضيفها — مفيش تنضيف، والقيمة ممكن تتساب (درس `JoinGuard`)؛ (٣) قفل من غير بيانات وحلقة `استنى` يدوية — رسم ٠٧ §٩ القديم؛ (٤) تأجيل العلامات للسنة التانية — هي محمول تركيبي، مش فاحص استعارة؛ (٥) نوع للترتيب وتوائم `_بترتيب(ر)` — مفيش محسّن قبل M10 فالتبديل فرع حقيقي في مسار النواة الساخن (**مش** لأن الوسايط الافتراضية مش موجودة — هي موجودة)؛ (٦) `@تجميع` لتقنيع المقاطعات — بترفض على `x64` وسي، وسي هي الشاهد لكل لوحة لحد ما خلفيتها تيجي؛ (٧) `مجموعة`/`إشارة`/`نواة.*` كأسامي — التصادمات الأربعة في U2 §4.1؛ (٨) قاعدة «صاحب الطاقم بس هو اللي يشغّل» — مش لازمة بعد `مخصص: مشترك`، والعدّاد الذرّي كفاية. **اللي بيغيّر القرار ده:** لو المتتابع الافتراضي طلع بيكلّف على `x64` في برنامج حقيقي (ساعتها `_بترتيب` بوسيط افتراضي — إضافة مش تغيير، O-15)؛ لو مدقق الاستعارة المحلي في السنة التانية سمح بالمسك المتغيّر بالمرجع جوه الطاقم بأمان (ساعتها قاعدة R-C2 تتوسّع والأسامي ما تتغيّرش). **الحَكَم (D-18):** مدوّنة `ذرّيات/` و`خيوط/` بتتفق على ويندوز `arm64`/`x64` ولينكس عبر WSL و`ainbox` والطريق `C`؛ المدوّنة الضاغطة وتوأمها العطلان اللي لازم يقع؛ `ThreadSanitizer` على ناتج سي على لينكس كشاهد رابع مش بوّابة؛ والنواة على `QEMU` بمعالجين بيتخانقوا على `قفل_دوّار`.
>
> **D-30 — `&ثابت ده` بتتقدّم للسنة الأولى.** *اتقرر (٢٠٢٦-٠٩-١٣).* المستقبِل الرابع: بيتنده على `خلي` وعلى `&ثابت`، وجواه `ده` مرجع للقراية بس. السبب المكتوب (R-7): تلات وحدات في المترجم سجّلت إنها عايزاه (٠٤ §١٫٣)، ومن غيره كل نوع تزامن لازم يبقى `حط` وكل عيل طاقم يمسك `&ت` — وده بيسمح بكتابة القيمة كلها من ورا المرجع المشترك؛ معاه جدول العلامات هو قاعدة Vale بالحرف. المترجم نفسه (عين-٠، D-15) بينفّذه وما يستعملوش لحد ما تيجي بذرة تانية. **البديل اللي اترفض:** الإبقاء على `حط` + `&ت` مبعوتة لو `ت: مشترك` + منع إسناد القيمة كلها من بره الوحدة — بيشتغل، بس بيخلّي كل مثال يقرا غلط لحد ما المستقبِل ييجي. **اللي بيغيّره:** مفيش؛ لو W-0 اتأخّر، البديل ده هو الطريق المؤقت والتواقيع ما بتتغيّرش.
>
> **D-31 — `مخصص: مشترك`، و`نظام.مخصص_عمومي` مقفول بكلمة واحدة، والتكلفة بتتقاس.** *اتقرر (٢٠٢٦-٠٩-١٣).* من غير كده مفيش `قايمة` تعدّي لخيط تاني أبداً (كل حاوية شايلة `&أي مخصص`). الكلمة: قارن-وبدّل واحدة في المسار الخالي، و`futex` عند التزاحم. **الحَكَم:** زمن بناء المترجم لنفسه قبل وبعد (ثلاث مرات، الوسيط). **اللي بيغيّره:** لو الفرق عدّى ٢٪ — ساعتها `خيوط.مخصص_مشترك` (لفّافة بقفل باينة في المصدر) و`نظام.مخصص_عمومي` يفضل لخيط واحد ومش `مشترك`، والسطر اللي في `نظام.عين:11` يبقى قاعدة. **البديل اللي اترفض:** اعتبار `&أي مخصص` مبعوت بالكلام — كذبة بتتحوّل انجراف.
>
> **O-14 — `اختار` كجملة؟** الرأي: لأ لحد ما `async` تتصمّم؛ الفهرس الجاهز هو اللي أي جملة `select` هتتحوّل ليه. يتقرر مع `async`.
>
> **O-15 — توائم `_بترتيب` بوسيط افتراضي (`ر: ترتيب_ذرّي = متتابع`).** ممكنة في القواعد النهارده؛ مستنية المحسّن يطوي `شوف` على ثابت. يتقرر عند نهاية M10 بقياس على `x64`.

---

## 8. Milestone proposal

Two milestones, because the two halves have different oracles, different dependencies and different urgency. Names follow the `M8`/`M9` form of `خريطة-الطريق.md` §3; Topic 3 already uses `M10-أ`/`M10-ب`, M11–M14.

**`M9-ب — الذرّيات والمعدن: النواة على معالجين`** (the language half). *Scope:* W-0, W-1, W-2, W-3, W-4, W-7, and the Part 2–4 text of W-10. *Acceptance:* the five intrinsics agree on Windows arm64/x64, Linux arm64 (WSL), Linux x64 (`ainbox`) and the C route, judged by the decoder walk, capstone and clang `-S`; `نواة/بداية.عين` runs on QEMU `virt -smp 2` with both cores contending `معدن.قفل_دوّار` and prints the exact total, the racy twin prints a wrong one; a `@محلي_للخيط` global prints four distinct values on both OSes and `readelf`/`dumpbin` show the segment/directory; the marker and capture negatives refuse by form; the three self-host fixpoints are byte-identical throughout. *Dependencies:* Topic 1's W-1 (`وصف_الهدف`) for W-3 and W-4's `مؤشر_الخيط` — the intrinsics, `معدن` and the kernel test do not wait for it. *Why before M10:* atomics are a D-11 «OS-needed» item (`خريطة-الطريق.md:875-877`), Topic 3's M11 acceptance program requires the `@مدمج` IRQ family (S-targets A-5), and nothing here touches the optimizer's seams. *Effort:* ≈ 5.25 cadence days (≈ 27 conventional).

**`M11-ب — خيوط`** (the library half). *Scope:* W-5, W-6/W-6a, W-8, W-9, the Part 5/7 text of W-10; W-11 when the Mac mini lands. *Acceptance:* the `خيوط/` corpus and the stress corpus green on the five targets at 1/2/64 threads with the racy twin failing; TSan through the C route clean after its seeded race was caught; the self-host build within 2 % of its pre-W-8 time (or D-31's fallback taken and recorded); the spec sample §22 in `test_spec_samples.py`. *Dependencies:* `M9-ب`; Topic 1's surface binder (`نظام/مضيف.عين` with `@على(…) هات بديل`) — the twelve items are surface items; Topic 3's `نظام.معدن` only for the "board omits them" negative. *Effort:* ≈ 4.65 cadence days (≈ 25 conventional). Runs beside Topic 3's M11 (boards via C), not after it.

Where M10 sits: `M9-ب` before `M10-أ`; `M11-ب` after Topic 1's binder and independent of `M10-أ` (`--ذرّيات` and `مؤشر_الخيط` are descriptor plumbing, not selector work). O-15 is the one item that waits for the optimizer.

---

## 9. Questions for the owner

1. **`&ثابت ده` now (D-30) or the `حط`-binding fallback?** *Recommendation:* now. It is the spec's own first item, it costs 0.75 cadence days, and without it every worked example in the two proposals the judge ranked above minimal fails the checker as it exists (F1). The fallback keeps every signature and changes every example's binding to `حط`.
2. **Lock the global allocator (D-31) or ship the `مخصص_مشترك` wrapper?** *Recommendation:* lock and measure. The 2 % threshold on the self-host build is the owner's number to set; the wrapper is one line for the user but makes every container non-sendable.
3. **Names:** `منبّه` for the condition variable over the spec's `إشارة`; `مبعوت`/`مشترك` over minimal's `بيتبعت`/`بيتشارك`; the module `ذرّيات` sharing its word with the descriptor key. *Recommendation:* as written — the collisions U2 named are closed and the participles match `مطبوع`.
4. **Scope cut:** `ورشة` and `قفل_قراءة_كتابة[ت]` after the first cut, with signatures fixed now. *Recommendation:* after; the pool is twelve lines over `طاقم` + `قناة` and the RW lock has no consumer in the tree.
5. **Milestone placement:** `M9-ب` before `M10-أ` (recommended) versus everything after the optimizer. The kernel test on two cores and Topic 3's M11 are the two consumers that argue for "before".
6. **The ordering twins on `ذرّي[ت]`:** thirteen named methods (as written) versus the seq-cst default plus `خام()` only. *Recommendation:* the thirteen — a kernel author should not need `على مسؤوليتي` for `زوّد_مرتاح`.

---

## 10. Risks

1. **TLS layout is the piece with the most ways to be silently wrong** (a wrong offset reads a neighbour's bytes, not a crash), on two formats, two variants and now the C route. Mitigation: the main-thread block is judged alone by `gdb`/the loader before any thread exists; `readelf`/`dumpbin` assert the structural facts; the C-route template is judged by the same program.
2. **R-C3 (F4) is new checker territory** that none of the proposals costed; if the look-through proves deeper than 250 lines, the interim rule is "a child may not mention a body capture at all — pass it as a parameter or `ياخد` it", which every example above can be rewritten to, and the goldens say which rule is live.
3. **W-0 touches method dispatch**; the fixpoint guard catches any change to existing programs, but a regression in receiver typing would show as new refusals in the library. Order it first so everything after is written against it.
4. **The allocator lock's cost** is argued on both sides; D-31 makes it a measurement with a stated fallback.
5. **`اختار`'s per-case waiter lists** are the most intricate piece of W-6; the ready-index API lets the single-word first cut ship and be replaced without a signature change.
6. **Two facts to verify on this machine before writing** (D-18): which DLL exports `WaitOnAddress`/`WakeByAddress*` (`dumpbin /exports`), and the PSCI conduit QEMU `virt` advertises for an EL1 guest (its device tree).
7. **Dependency on Topic 1**: `مؤشر_الخيط`, `ذرّيات` and the surface form assume `وصف_الهدف` and `@على(…) هات بديل` land first; the intrinsics, `معدن` and the kernel oracle do not, and the library-module leniency of today's `اربط_المضيف` (`مدقق.عين:2663-2684`) would carry `خيوط` in the interim.
8. **H1 sees direct calls only**; a handler calling a blocking function through a function pointer is not caught, and the message says so.
9. **The `ساحة`/`مخزن` `مشترك` contract is a documented lie** until year-two moves; `مراقب`'s owner-thread trap turns it into a debug-time trap, not a compile-time one.
10. **The seq-cst default costs an `xchg` per atomic store on x64**; measured before argued (D-29's clause; O-15).
11. **`مقاطعات` correctness rests on the descriptor's core count**; a wrong `.هدف` for a dual-core part is silently unsound — the refusal is only as good as Topic 3's data.
12. **RP2040's `قفل_عتاد` has no upstream QEMU model**; the hook protocol is exercised on `mps2-an385` with a counting fake until Renode or a Pico by UF2 (Topic 3's D-26 buys the board in M11).
13. **The M4 stored-reference gap** will surprise users who read `طاقم` as fully safe; the spec text names the gap in the same paragraph as the guarantee.

**Departures from the judge, collected:** (1) the C route on static Linux gets a TLS template + `_start` setup instead of a refusal by name (§2.4 L5; refusal is the fallback); (2) `خيط[ت] { }` replaces minimal's `ساكن` constant (§2.8 S4; one spelling per value, defaults exist); (3) spawning from any thread inside the crew replaces the owner-only rule (§2.9 P3; sound with an atomic count, moot after D-31); (4) `حلقة[ت]` lives in `ذرّيات`, not `معدن` (§2.15; it needs only atomic loads and stores and `قناة` builds on it), and `مرة_واحدة`/`كسول` wait on the host futex behind a Topic 1 constant branch instead of spinning everywhere. Everything else in J §7–§10 is adopted as written.

**Deliberately excluded, with reasons** (each additive later): green threads, work-stealing schedulers, actors, `async` (vocabulary reserved, §2.13); lock poisoning (nothing unwinds); recursive locks and fairness promises (2026 stopped asking); thread killing; a detach verb and self-freeing detached threads (the asm tail R2 §6 describes — year two if a user needs it); a `select` statement (O-14); timed `استنى` on a `خيط` (a different join-word protocol on Windows); priorities on desktop OSes; 128-bit, float and `حرف` atomics; fetch-and/or/xor *intrinsics* (CAS loops until M10 asks); weak CAS (one concept); `_بترتيب` twins (O-15); per-element parallel iterators (`لفّاف` adapters first); a runtime ordering type; `ورشة` and `قفل_قراءة_كتابة` in the first cut (names and signatures fixed); ARC (D-2's reason stands); a stdout lock in the library.
