# S — Conditional compilation and per-target code from one codebase (final design)

*Synthesis for Topic 1, 2026-09-13. Spine: `D-cc-ergonomic.md` (the judge's winner, `J-cc-1.md`). Grafted from `D-cc-minimal.md`: the `@على(…) هات بديل` surface form, the exact deferral set, fill-by-variant-name with the error at the declaration, the `نظام.مضيف` sketch with the signatures that match `مكتبة/نظام/ويندوز.عين:342-572`, the `نظام.نواة_لينكس` surface with shared bodies, `وصف_الهدف`, `وحدة_التشغيل`, `not-on-target`, the "verify the oracle first" discipline, the checked-where table, the D-20 clauses. Grafted from `D-cc-embedded.md`: the `.هدف` file with R5 §6's content, the board package, the C header emitted for one machine, check-only rows before their encoders, `نواة/آلة.عين`, the two-note diagnostic, `Stage0StillRefuses` extended, the driver threading list. Every must-fix in J §10 is repaired and marked «repair n». Where this document departs from the judge it says so under «Departure from J» with the evidence. Tree read at `e2ad8a8`; every `file:line` was re-opened. Nothing in the repository was modified. New names follow U2 §4.2; every normative clause is given in Arabic first (D-10), English mirror in `docs/spec-en/`.*

---

## 1. Decision summary (one page)

**The target is one value.** A record `وصف_الهدف` (new module `مترجم/وصف_الهدف.عين`, field `خيارات.الهدف`) replaces the PE machine id plus three booleans on the driver (`مترجم/سواق.عين:89-103`), the three checker flags (`مترجم/مدقق.عين:609-620`), and every downstream copy (`برنامج.عين:714`, `مولّد.عين:481-495`, `خلفية/سي.عين:95`, `بيئة_التشغيل.عين:365-367`). It is built once by the driver from a built-in row or a `*.هدف` file and never mutated; `أنواع.جدول_جديد` takes it, so `حجم_المؤشر`/`محاذاة_المؤشر` (`أنواع.عين:133-134`) and the `مقاس`/`فرق` width (`:486-487`) become fields; the six IR word literals (`بناء_تمثيل.عين:788, 2234, 2243, 3127, 3189, 3447`) read it. This record is the one Topic 3 (`S-targets.md` §2.1) and Topic 2 (`ذرّيات`) key on; the byte-identity of the compiler's own build is the guard that threading it changed nothing.

**Ordinary code reads the target as constants.** A library module `مكتبة/هدف.عين` declares four closed unions (`آلة`, `نظام_تشغيل`, `خلفية`, `طرف`) and `@مدمج عام ثابت` declarations with no initialiser that the checker fills *by variant name* — the contract `@مدمج` already gives body-less functions (`docs/مواصفة/٠٦-مجموعة-البناء-المبدئي.md:58-64`): the library says the name and type, the compiler says the value, and a name the two disagree on is an error at the declaration. Identities (`الآلة`, `النظام`, `الخلفية`, `الطرف`) exist so `شوف` can be exhaustive; capabilities are positive `فيه_…` booleans so a library asks «فيه ملفات؟», never «ده مش ويندوز؟» (D's lesson, R1 §2.7). `عرض_المؤشر = @حجم(مقاس)` is derived in the library so the type table stays the single source of width.

**One rule, three granularities, no new keyword.** كل بديل — فرع `لو`/`شوف` ثابت مش متاخد، أو بديل سطح مش مختار، أو جسم بالهدف مش مختار — بيتحلل ويتفحص أسماءً وأنواعاً في كل بناء تحت وصف الهدف الحالي؛ المختار بس هو اللي بيتجمّع ويتخفّض؛ والرفض بالاسم بيبقى غلط لما كود مختار **يوصل** له؛ و`--كل_الأهداف` بتعيد الفحص تحت كل وصف عشان قواعد العرض ونص التجميع يتفحصوا بصدق.

| Granularity | Form | New surface |
|---|---|---|
| expression / statement | an ordinary `لو`/`شوف` whose condition folds to a constant carrying the *target flag* — a **target branch** (فرع هدف) | none |
| item (asm, naked, intrinsics, vector tables) | a target branch at the top of one body; or **per-target bodies** (أجسام بالهدف): same-named declarations each carrying `@على(…)`, one selected | the attribute `@على(…)` on a declaration |
| module (a different *set of names*: the OS layer, boards, FFI) | a **surface** module (سطح): body-less `عام` items plus `@على(…) هات بديل` lines naming the module that supplies bodies on that target; every alternative (بديل) checked against the surface by full nominal type equality in every build | the same attribute on a `هات` line |
| "no meaning here" | absence — refused by name at the reached use (`not-on-target`); or the intrinsic `@مش_مدعوم("…")` of type `أبدا`, refused where reached | one intrinsic |
| the honest cross-width check | `عين افحص ملف --كل_الأهداف`: one parse, one checker pass per descriptor in the package's `أهداف` list | one driver flag |

No filename tags, no `مش`/`أو` in selectors (conjunction plus `_`), no file-scope `لو`, no token skipping of any kind, `@متاح` reserved and nothing else, `@مدمج` unchanged in scope (library-only; now also on a `ثابت`). Keyword count stays 41. Attribute arguments stay `IDENT | STRING` plus the one token `_`.

**The C backend is the fourth architecture, as a fact.** `فيه_تجميع` is `غلط` on `الخلفية == سي` (and on native `x64` until an x64 text assembler exists, and on `واسم٣٢` forever). A `@تجميع` in *selected* code when `مش فيه_تجميع` is a check-time refusal with a location and the fix, replacing the two late messages `x64: تعليمة arm64 في الاختيار` (`مولّد.عين:1770-1794`) and `سي: تجميع مضمّن لسه` (`سي.عين:5165`), which stay as safety nets. The three silent drops of the C emitter (`@نداء(مقاطعة)`, `@قسم`, `@تصدير` — zero hits, U1 §2.6) become refusals by name, and the C header is emitted for the descriptor's machine only.

**Migration is additive and guarded.** The 58 arm64-asm programs and `نواة/بداية.عين` compile unchanged; on x64/C they refuse earlier and better and the harness matchers change to the new *form*. `مكتبة/نظام/` gains two surface files and loses three comment-enforced contracts; the bootstrap overlay carries byte-identical copies of the five `نظام/` files (stage 0 never parses the overlay), so `اربط_المضيف` is deleted rather than kept as a second binding path. `مترجم/منصة.عين` and `--تراكب` stay untouched on the bootstrap path (D-15); `مكتبة٠` untouched (D-13). macOS becomes one descriptor row, one `نظام/ماك.عين`, one overlay directory — and its library half is type-checked on this laptop from 2026-09-14.

**Cost.** ≈ 2,400–3,000 lines of عين + ≈ 600 of Python; ≈ 60–75 h at this project's measured cadence (6–8 days), ≈ 22–32 conventional days. One milestone, two landings: the hobbyist half (descriptor, constants, branches, refusals) first under the byte-identity guard; the surface half (binder, library, overlay) second under the self-host guard.

**Departures from J (summary; each argued at the point).** (1) `يتوسع` needs no width change: `مدقق.عين:6397-6425` has no `ت_ط٦٤ → ت_مقاس` rule, so widening already stops at 32 bits into `مقاس` on every target (Topic 3's C-2 says the same); the `--كل_الأهداف` width claim holds as soon as the type table is built from the descriptor, and the golden `15_كل_الأهداف_عرض` is a literal-overflow case, not a conversion. (2) `فيه_نظام` is compiler-filled, not derived, and `فيه_لوحة`/`فيه_مقاطعات` are added: selector identifiers resolve against the **compiler's** vocabulary (which `مكتبة/هدف.عين` must mirror, H1), so a surface line can be checked with no `هدف` module loaded — that is what lets the bootstrap overlay carry the surfaces without carrying `هدف.عين`. (3) Per-target bodies get no Arabic noun ("group" would be `مجموعة`, the hash set — U2 §4.1's collision); prose and diagnostics say «أجسام بالهدف» / «مفيش جسم ليها على الهدف ده». (4) The parser accepts *any* attribute before `هات` and the checker refuses all but `@على` — one generic `حلل_صفات` call, no parse-time whitelist; the diagnostics are the same. (5) One rule none of the three wrote is added: a call inside unselected code does not make its callee *reached* — the callee (including a generic instance with its concrete arguments) is specialised in the sweep's discard region, and `بره` items referenced there are not recorded into `الخارجيات`; without this the Windows arm of a Linux build drags `kernel32` slots into the ELF. (6) The `layer-leak` lint is cut from this milestone to a Python grep test (owner question Q5).

---

## 2. The design (final)

"Descriptor" below is the `وصف_الهدف` value of the current compilation. Rules are numbered for the spec text (§7); the Arabic sentence is normative, the English gloss follows.

### 2.1 The target model — الهدف قيمة واحدة

**T-1 — وصف واحد.** «المترجم كله بيقرا وصف هدف واحد: الآلة، ونظام التشغيل، والخلفية، والصيغة، وعرض المؤشر، والطرف، والإمكانيات، واللوحة والمعالج، وبيانات التموضع؛ بيتبني مرة من صف مدمج أو من ملف `.هدف`، وعمره ما بيتغيّر.» Fields the compiler consumes, in `مترجم/وصف_الهدف.عين` (written in عين-٠, D-15):

| Field | Values | Read by |
|---|---|---|
| `الاسم: نص` | the `--هدف` spelling (`لينكس-x64`, `سي-لينكس-arm64`, `pico2`) | every diagnostic's «(الاسم)» suffix |
| `الآلة` | `أرم٦٤ س٦٤ أرم٣٢ ريسك٣٢ واسم٣٢` | writers' machine id (`سواق.عين:1088-1089`), selector choice (`مولّد.عين:1719 على_٦٤`), `@تجميع` assembler choice, `نداء_نظام` body |
| `النظام` | `ويندوز لينكس ماك من_غير_نظام` | surface binding, entry stub, runtime flavour, `--من_غير_نظام` sets it |
| `الخلفية` | `أصلية سي` | the driver's fork after the checker (`--بالسي`/`--هدف سي…` sets `سي`) |
| `الصيغة` | `بي_إي إلف ماخ خام سي` (+ Topic 3's `إلف٣٢ هيكس يوإف٢ مشترك كائن واسم`) | writer choice (`سواق.عين:980-1009`); `--خام` sets `خام` |
| `عرض_المؤشر`, `محاذاة_ط٦٤` | `٨/٨` today; `٤/٨` on the 32-bit rows | `أنواع.جدول_جديد` (`:133-134`, `:486-487`) |
| `الطرف` | `صغير` (a `كبير` descriptor is refused at load, Topic 3 R-B4) | nothing else, by construction |
| `أصغر_تعليمة` | 4 arm64, 1 x64, 2 Thumb, 4 RV32 | DWARF (`سواق.عين:1038`, `دوارف.عين:324`) |
| capabilities `فيه_نظام فيه_لوحة فيه_ملفات فيه_مجرى_خطأ فيه_استيراد فيه_تجميع فيه_مقاطعات فيه_عشري فيه_عشري٦٤ فيه_قسمة فيه_مكتبة_نظام` | `منطقي` | the checker's refusals (T-3), the selectors, `هدف` |
| `أكبر_ذرّية`, `الأنوية` | bytes (`٠` = none), core count (`٠` = the OS decides) | Topic 2's lowering; `هدف` |
| `اللوحة`, `المعالج` | `""` or the descriptor's Latin name (`"pico2"`, `"cortex-m33"`) | `هدف`; Topic 3's driver verbs |
| `وحدة_التشغيل: نص`, `استيرادات_التشغيل: []نص` | `"نظام.ويندوز"` + `WriteFile IsDebuggerPresent ExitProcess`; `""` on Linux/raw; `"نظام.ماك"` + `write exit …` later | `استيرادات_وقت_التشغيل` (`مدقق.عين:6228-6241`), replacing the literal `مسار_ويندوز()` at `:6239-6241` |
| placement subset (`أصل فلاش رام مكدس كومة متجهات مقدمة_الصورة جهاز_الخرج محاكي حارق عند_الفخ …`) | Topic 3 §2.3 | driver, placement engine, writers, `احرق` — **never** `هدف` |

Derived once by the loader, never by hand downstream: `فيه_نظام = النظام ≠ من_غير_نظام`; `فيه_لوحة = اللوحة ≠ ""`; `فيه_تجميع = الخلفية == أصلية و الآلة == أرم٦٤` today (the row flips when `خلفية/مجمّع_س٦٤.عين` lands); `فيه_مقاطعات = الآلة ≠ واسم٣٢`; `فيه_استيراد`, `فيه_ملفات`, `فيه_مجرى_خطأ`, `فيه_مكتبة_نظام` are **descriptor facts** carried in the row/file (repair 11: a dynamic Linux image in Topic 3 imports; a board with a filesystem exists), with the built-in rows setting them from the OS (Windows/macOS import; static Linux and raw do not; every hosted OS has files and stderr; `من_غير_نظام` has neither unless the file says so).

**T-2 — ثوابت، مش صيغة.** «الكود بيعرف الهدف من وحدة `هدف` وبس: أنواع اتحاد مقفولة، وثوابت `@مدمج` من غير قيمة المدقق بيملاها من الوصف **بالاسم**. لو الوصف عارف احتمال والمكتبة ما بتعرفوش — أو العكس — البناء بيقع عند التصريح، مش قيمة صفر في سكات.» The fill happens where `ص_ثابت` is declared (`مدقق.عين:2367`) and read (`ثابت_عنصر`, `:5119`): the checker looks the descriptor's variant name up in the constant's declared union (`اطوِ_احتمال`, `:4835`) and stores a `ث_اتحاد` value (`برنامج.عين:55-73`), or `ث_منطقي`/`ث_عدد`/`ث_نص` for the others. The constants are ordinary `ثابت`s: array lengths, `شوف` scrutinees, `لو` conditions, other constants — folded by `اطوِ` (`:4427`), which gains `==`/`≠` on `ث_اتحاد` (`اطوِ_ثنائي`, `:4544`). `هدف` is not in the prelude; a file writes `هات هدف` or `هات من هدف { … }`. `@مدمج` on a `ثابت` obeys today's gate (`:2452-2456`, `غلط_مدمج_ممنوع` `:1208-1211`): library only, the type annotation mandatory, `=` omitted (`حلل_ثابت`, `محلل_نحوي.عين:1264`, relaxed under the attribute).

**T-3 — الإمكانيات بالإيجاب.** «كل حقيقة عن الهدف اسمها «فيه كذا»؛ مفيش حقيقة منفية.» The three refusals that key on booleans today move to capabilities: `بره` refused when `مش فيه_استيراد` (today `بدون_نظام` at `مدقق.عين:5436-5442` plus the Linux codegen refusal `مولّد.عين:5973-5985`); `اطبع` refused when `مش فيه_مجرى_خطأ` (today `:12716-12723`); `@تجميع`/`@بدون_مقدمة` refused when `مش فيه_تجميع` (today two backend messages); `@نداء(مقاطعة)` refused when `مش فيه_مقاطعات` (Topic 3 C-7). `مقتطف` stays a checker setting, not a target (`:611-616`).

**T-4 — علامة الهدف.** «القيمة اللي جت من ثابت `@مدمج` في `هدف`، أو اتطوت منه، شايلة علامة «هدف»؛ والعلامة دي هي اللي بتخلّي الفرع فرع هدف.» A programmer's own `ثابت` keeps today's semantics (including `unreachable-arm`).

**T-5 — ملف `.هدف` وقايمة `أهداف`.** Descriptor files are `مفتاح = قيمة` lines like `مترجم/عين.حزمة`; shipped rows live in `مترجم/أهداف/`; a package may carry its own; `--هدف` accepts today's seven spellings or a path; `عين أهداف` lists them (proposed verb, marked so until the spec has it). Values: bare Arabic identifiers for variants (`الآلة = أرم٦٤`), bare digits for numbers (`عرض_المؤشر = 4`), bare `صح`/`غلط`, and quoted strings only where Latin belongs (`اسم = "pico2"`, `معالج = "cortex-m33"`, `وحدة_التشغيل = "نظام.ماك"`) — repair 10. A key the reader does not know is an error («مفتاح مش معروف في `pico2.هدف`: `عرض_المؤشرات`»), the same discipline as T-2. Only the identity/capability subset reaches `هدف`; the placement subset is read by the driver and writers (Topic 3). `عين.حزمة` gains `أهداف = "arm64 x64 لينكس-arm64 لينكس-x64 سي-لينكس-arm64 ماك-arm64"` — one space-separated string, because the manifest reader today only locates the file (`تحميل.عين:130-136`) and a key parser is new code either way. A board-name string in a selector must name a descriptor known to this compilation (shipped, or listed in `أهداف`), or the selector is an error (embedded R12): the string never silently fails to match.

### 2.2 Target branches — فروع الهدف (expression and item granularity)

**E-1 — إيه هو فرع الهدف.** «`لو`/`والا لو`/`والا` أو `شوف` شرطها أو مفحوصها بيتطوي لثابت شايل علامة الهدف. الفرع المختار هو اللي القيمة بتختاره؛ الباقي **مش مختار**. ولو الشرط خلط ثابت هدف بقيمة وقت تشغيل، ما بيتطويش — فهي `لو` عادية، فرعيها بيتخفّضوا والرفض بيمشي على الاتنين.» (R1 §9 Q6: mixed = runtime; no special form.)

**E-2 — الفرعين بيتفحصوا.** «كل فرع بيتحلل ويتحل أسماؤه ويتفحص نوعه تحت الوصف الحالي زي النهارده بالظبط (`لو_` `مدقق.عين:9300`، `شوف_` `:9612`): غلط نوع في فرع لينكس في بناء ويندوز غلط في بناء ويندوز. مفيش تحذير «ذراع ميتة» لفرع هدف (`تحذير_ذراع_ميتة` `:1126-1128` بيفضل لثوابت المبرمج). وشمول `شوف` زي ما هو — `شوف الآلة` من غير `_` بيقع يوم ما آلة تتضاف للاتحاد، وده المقصود.»

**E-3 — المختار بس بيتخفّض.** «باني التمثيل بيبني الفرع المختار وبس (`ابن_لو` `بناء_تمثيل.عين:2346`، `ابن_شوف` `:366`)، قبل `خفض_التحكّم` (`خفض.عين:66-85`)، فمفيش خلفية عمرها بتشوف الفرع التاني.» The checker records the selected arm index on the node (`عيّن_حل`, `:1783`); codegen-level refusals become invariants, never the mechanism.

**E-3ب — النداء من كود مش مختار ما بيوصّلش.** (New; departure 5.) «النداء جوه فرع مش متاخد بيتفحص على توقيع الدالة، بس ما بيخلّيش الدالة **موصولة**: جسمها — ومعاه أي تخصيص عام بوسايطه الفعلية — بيتفحص في شوط اللي محدش وصله (`افحص_اللي_محدش_وصله` `:6091-6122`) وبيترمي زي كل اللي هناك؛ وتصريح `بره` اللي بيتشاور عليه من هناك ما بيتسجّلش في `الخارجيات` (`:6364-6367`).» Mechanism: a depth counter `عمق_غير_مختار` beside `مش_آمن`; `خصّص_دالة_عنصر` (`:5487`) under depth > 0 queues the callee as *unselected* (the `خصّص` dedupe key gains the flag, so a later reached call re-queues it as reached); `دالة_برة_عنصر` (`:5434`) under depth > 0 returns the element without recording. Without this, a Windows arm calling `ون.اكتب_ملف` in a Linux build adds a `kernel32` slot to the static ELF, and `مولّد.عين:5973` fires on dropped code.

**E-4 — نص التجميع بيتجمّع لما يكون مختار.** «`تجميع_مضمّن` (`:10456-10566`) بتفحص معاملات عين — المخرجات والمدخلات وشرط «المخرج متغير محلي» و`على مسؤوليتي` — في كل فرع، وبتنادي `تج.جمّع` (`:10562`) **بس** لما الفرع مختار و`فيه_تجميع`. نص الفرع المش مختار بيتشال من غير تجميع في البناء ده، وبيتجمّع تحت وصفه هو في `--كل_الأهداف`.» The `ح_تجميع` resolution (`:10639`) carries `مجمّع: غلط`; the IR builder never reaches it (E-3). This is the deliberate departure from R6 §5 («asm bodies belong in selectors, not in constant branches»): with E-3 the C backend never sees the text, with E-8 the text is still checked somewhere, and the hobbyist learns one form — the Zig idiom (R1 §2.3) with the checking Zig lacks. The judge's ruling (J §5 table) stands: any design carries unassembled foreign text in unselected code anyway.

**E-5 — `@مش_مدعوم("…")`.** «مدمجة نوعها `أبدا` (`أنواع.عين:57, 106`) في موضع تعبير أو جملة. في فرع مش مختار ساكتة. في كود مختار رفض (R-1): «`اقرا_عداد_الدورات` مش متاحة على الهدف ده (`واسم٣٢`): عداد الدورات مش متاح هنا» عند المدمجة، وملحوظة عند أول استعمال موصول.» Its argument is a `STRING`, never an `ISTRING` (`٠٢ §4.1`'s message «النص ده فيه `{…}`، ومش مسموح هنا» applies).

**E-6 — الدالة العارية.** «جسم `@بدون_مقدمة` يا إما جملة `@تجميع` واحدة بالظبط (قاعدة النهارده، `اختبارات/تجميع/19_عارية_فيها_جملة.عين`)، يا إما فرع هدف واحد بالظبط كل ذراع فيه جملة `@تجميع` واحدة أو `@مش_مدعوم` واحدة. الذراع المختار هو الجسم.» `تجميع_مضمّن` already reads `عارية` from `الدالة_الحالية` (`:10555`); `غلط_عاري` (`:1620`) gains the branch shape.

**E-7 — تعابير ثابتة.** «`اطوِ` بتتعلم `لو` و`شوف` كتعبير لما الشرط بيتطوي، فـ`ثابت ن_write: ص٦٤ = شوف الآلة { أرم٦٤ يبقى ٦٤ ؛ س٦٤ يبقى ١ }` ثابت، و`[عرض_المؤشر * ٢]بايت` نوع مصفوفة. والدورات بين الثوابت لسه غلط (٠٤ §١٤).» `لو` is already an expression (`٠٣-القواعد.md:175`, `بناء_تمثيل.عين:1377`); only folding is new.

**E-8 — `--كل_الأهداف`.** «`عين افحص ملف --كل_الأهداف` (و`ابني` بتقبلها: افحص الكل وابني واحد) بتحلل مرة واحدة وبتشغّل المدقق مرة لكل وصف في قايمة `أهداف` بتاعة الحزمة (والقايمة المشحونة لو مفيش `عين.حزمة`)، وبتبني `جدول_أنواع` من كل وصف. تحت كل مرور الفروع المختارة بتتغيّر، فكل نص تجميع بيتجمّع بآلته، وكل رفض مؤجل بيطلع في مكانه، وكل طي بيعتمد على العرض بيتعمل تحت عرضه. التشخيصات متجمّعة تحت اسم الوصف `[الاسم]`؛ وحالة الخروج غير صفر لو أي مرور وقع؛ وملخّص تغطية لكل وصف: أنهي سطح مالوش بديل، وأنهي بديل ناقصه إيه، وأنهي دالة مالهاش جسم. والبناء لهدف واحد بنفس سرعة النهارده.» Cost: N checker passes over one tree, not N builds (~11 s self-build including codegen, `خطة-لينكس.md:65-75`; the general allocator, 311 MB peak, makes N passes affordable). The first work-item task is to prove the tree is not mutated by checking (resolutions go to the side table `جدول_تعليقات`, `سواق.عين:848`; nothing in the three proposals verified this).

### 2.3 Refusals — الرفض بالاسم

**R-1 — الرفض غلط لما كود مختار يوصل له.** «الرفض هو أي تشخيص معناه «ده مالوش معنى على الهدف ده»: `بره` من غير `فيه_استيراد`، و`اطبع` من غير `فيه_مجرى_خطأ`، و`@تجميع`/`@بدون_مقدمة` من غير `فيه_تجميع`، و`@نداء(مقاطعة)` من غير `فيه_مقاطعات`، و`@مش_مدعوم`، واستعمال عنصر سطح مالوش بديل، ونداء دالة مالهاش جسم على الهدف. المدقق شغّال على شوطين — كل اللي نقطة البداية بتوصله، وبعدين شوط للتشخيصات بس بيترمي (`:6003-6037`، `:6091-6122`) — والمولّد بيطلّع الموصول بس (`مولّد.عين:9471-9489`). الرفض اللي بيطلع في شوط المرمي بيتسجّل **ملحوظة** (`unsupported-unreached`)، بتظهر في `افحص` وفي `--كل_الأهداف`، ومش غلط أبدا. والرفض جوه فرع مش مختار ما بيطلعش خالص. أغلاط الأنواع مش متأثرة: غلط في الشوطين.» This generalises the one exemption the checker already has (library modules skipped in the sweep under `بدون_نظام`, `:6099-6102`) into a named rule, and it is what lets a library ship `اقرا_عداد_الدورات` with a `@مش_مدعوم` arm for `واسم٣٢` without breaking every wasm program that never calls it.

*Boundary (repair 5).* The 58 asm programs, `بدون_نظام/02_اطبع_ممنوعة.عين`, `19_بره_من_غير_نظام.عين` and every corpus program are reached from `ابدأ`/`_start` and keep failing. Only *dead* code changes from error to note; `افحص` prints notes prominently and `--كل_الأهداف` counts them per descriptor; a build's exit status ignores notes. The §19 sentence becomes «`اطبع` غلط ترجمة لما كود مختار يوصل لها، وملحوظة غير كده», held by the golden `06_مش_مدعوم_مكنوسة`.

**R-2 — الرسالة بتسمّي الهدف والإمكانية والتصليح.** One diagnostic code, `not-on-target`, one form: «`X` مش متاحة على الهدف ده (`الاسم`): السبب», the reason one of «`السطح` مالوش بديل عليه», «`البديل` ناقصها `X`», «مفيش جسم ليها على الهدف ده», «مفيش مجمّع نصي لـ …», «مفيش استيراد في صورة ثابتة», «مفيش جهاز خرج», «مفيش مقاطعات», or the `@مش_مدعوم` text — plus one note carrying the fix (ergonomic §4.9's sentences). `no-imports` and `no-os` (`:1619-1637`) keep their codes and gain the «(الاسم)» suffix so harnesses match a form, not a substring (memory: crash is a third outcome).

### 2.4 Surfaces and alternatives — السطح والبدايل (module granularity)

**M-1 — السطح.** «الوحدة اللي فيها سطر واحد على الأقل على شكل `@على(…) هات مسار` وحدة **سطح**. السطر ده **ربط مش استعمال**: ما بيدخّلش اسم في نطاق السطح؛ بيقول «على الهدف ده الأجسام من الوحدة دي». والوحدة المسمّاة **بديل** — وحدة عادية، من غير أي علامة.» (minimal S1; replaces ergonomic's `@سطح`/`@تنفيذ` module-header attributes, whose grammar is ambiguous in an import-less file under `حلل_الوحدة`'s interleaving, `محلل_نحوي.عين:379-400` — repair 1.) A package may write its own surfaces the same way (ergonomic M-2's sentence survives).

**M-2 — عناصر السطح.** «في وحدة سطح، `عام دالة` من غير جسم و`عام ثابت` من غير قيمة **عناصر سطح**؛ والعناصر اللي ليها أجسام عناصر مشتركة عادية (زي `وسيطات_مضيف` والسبع دوال `نداء٠..٦`). و`حط` العامة و`نوع` من غير جسم مش عناصر سطح (السنة الأولى).» A surface may `هات` other modules for the types it names; an alternative imports the surface's shared types (`هات من نظام.مضيف { وسيطات_مضيف }`) — cycles between modules are legal for types and functions (`٠٤ §18`).

**M-3 — الاختيار.** «الوصف بيطابق سطر `@على` لما كل وسيط فيه يساوي حقله في الوصف (§2.6). سطر واحد بس ينفع يطابق؛ سطرين بيطابقوا غلط عند السطح («`نظام.مضيف` ليها بديلين على `لينكس-arm64`: … — الاختيارين بيتقاطعوا»)؛ و`_` بتطابق بس لما مفيش غيرها؛ وصفر سطور مطابقة **مسموح** — السطح ساعتها «مش متاح على الهدف ده» (M-6).» Binding depends only on the descriptor and the loaded module set, never on directory order (`٠٤ §18`'s lesson; U2 §1.9).

**M-4 — المطابقة في كل بناء.** «لكل سطح ولكل بديل — مختار أو لأ، على أي مضيف — كل عنصر سطح لازم يبقى موجود في البديل بنفس الاسم وبنفس الصنف وبنوع **مطابق بالحرف**: أنواع المعاملات، ونوع الرجوع، والمستقبِل، ونوع الثابت، و`@نداء`، و`@مش_بترجع` — بمفتاح النوع الاسمي، مش «بالشكل بس» بتاعة `طبّق` (`spec-en/04:220`). العنصر الناقص أو المختلف غلط **عند البديل**: «`مضيف_اكتب` في `نظام.لينكس` نوعها مختلف عن السطح `نظام.مضيف`: بترجّع `مقاس والا ط٣٢`، والسطح بيقول `فاضي والا ط٣٢`». والعناصر العامة الزيادة في البديل مسموحة (`مقبض_غلط` بتاعة ويندوز اللي `منصة.عين:225` بتستعملها).» The equality routine is new code (`افحص_شكل_التوقيع`, `مدقق.عين:2955-2975`, compares only receiver and counts — J §2); it resolves both declarations' types through the type table, including `والا` results, slices, optionals and generic parameters, and reports through `غلط_توقيع_مختلف`'s shape (`:1437`). This replaces `test_the_overlay_linux_modules_match_the_library` (`bootstrap/tests/test_linux_selfhost.py:93-98`) as the *library's* guarantee and the three «بنفس التواقيع بالحرف» comments (`ويندوز.عين:322-331`, `لينكس.عين:267-271`, `لينكس_arm64.عين:1-4`).

**M-5 — الربط والحل.** «بعد لمّ كل الوحدات (`لمّ` `مدقق.عين:2161-2200`، مكان `اربط_المضيف` عند `:2195`، بعد `لمّ_تصريحات` وقبل `ابن_الكون`) الرابط بيقيّم كل سطر `@على` على الوصف. `هات نظام.مضيف` بتربط وحدة السطح؛ واستعمال العميل `مضيف.مضيف_افتح` بيتفحص على تصريح السطح، فتنويع العميل عمره ما بيعتمد على الهدف. لما المدقق يخصّص عنصر سطح (`خصّص_دالة_عنصر` `:5487`، `ثابت_عنصر` `:5119`، وأخد العنوان) بيحوّله لعنصر البديل المختار اللي بنفس الاسم. والعناصر الزيادة في البديل مش مرئية من خلال السطح؛ اللي عايزها بيستورد البديل مباشرة، زي `منصة.عين:13` و`اختبارات/بدون_نظام/22_لينكس_تحية.عين:17` — واستيراد بديل **مش مختار** مباشرة مسموح، وأجسامه لما تتوصل من البداية كود مختار عادي.»

**M-6 — مفيش بديل.** «عنصر سطح مالوش مورّد على الوصف الحالي — مفيش سطر مطابق، أو البديل المختار ناقصه — **متصرّح ومش متاح هنا**. التصريح تمام؛ الاستعمال الموصول غلط عند الاستعمال (R-1): «`مضيف_افتح` مش متاحة على الهدف ده (`من_غير_نظام-arm64`): `نظام.مضيف` مالوش بديل عليه»، وملحوظة: «السطح متنفّذ على: ويندوز، لينكس». والنقص عن قصد مسموح (بديل على المعدن بيقدّم `مضيف_اكتب` وبس)؛ و`--كل_الأهداف` بتعرض كل الفجوات عشان «نسيت» و«قصدت» الاتنين يبانوا.» GNAT's `s-osinte__dummy.ads` (R6 §2.5) without a file; no placeholder body is ever *required* (minimal's argument), and `@مش_مدعوم` is there when the author wants a reason in the message.

**M-7 — البدايل المش مختارة بره الكون.** «عنصر عام في بديل مش مختار اسمه من أسامي المقدمة ما بيدخلش نطاق الكون (`٠٤ §18` «أول واحد بيكسب»، `ابن_الكون`).» This ends the reason for the `مضيف_` prefix (`ويندوز.عين:328-329`) and closes one direction of the module-shadowing class (`module-shadowing-bug.md`); the rename itself is a later mechanical sweep.

**M-8 — طريق الإقلاع.** «`bootstrap/تراكب_لينكس/مكتبة/نظام/` بيشيل نسخ **مطابقة بالبايت** من الخمس ملفات (`مضيف.عين`، `نواة_لينكس.عين`، `لينكس.عين`، `لينكس_arm64.عين`، `لينكس_x64.عين`)؛ المحمّل بيضيف ملفات التراكب اللي مالهاش نظير في `مكتبة٠` (`تحميل.عين:425-438`)، والمرحلة صفر عمرها ما بتقرا التراكب. فـ`اربط_المضيف` (`:2653-2684`) **بتتشال**، مفيش طريق ربط تاني.» (J §3.8's third option, preferred in §10.9.) Guard: a file the overlay *replaces* (`نظام.عين`, `ذاكرة.عين`, `نظام/ملفات.عين` — clients) must not be a surface or an alternative in `مكتبة/`; a surface or alternative may appear in the overlay only byte-identical (minimal's Odin #2707 assertion, restated for the added files). `مكتبة٠/نظام.عين:3`, `ذاكرة.عين:5`, `نظام/ملفات.عين:4` import `نظام.ويندوز` directly, so the Windows bootstrap path never binds `نظام.مضيف` and loses nothing.

### 2.5 Per-target bodies — الأجسام بالهدف (item granularity)

**B-1 — الشكل.** «تعريفات بنفس الاسم في نفس الوحدة، **كل واحد** عليه `@على(…)`، أجسام بالهدف لتعريف واحد. تعريف بنفس الاسم من غير `@على` جنبهم هو غلط «معرّف مرتين» (`:946`) زي النهارده. عضو واحد بس شرعي («بس هنا»)، و`@على(_)` بتطابق لما مفيش غيرها.» (repair 8: minimal G1 repaired.)

**B-2 — التوقيع واحد والتموضع حر.** «كل الأجسام بنفس التوقيع بالحرف (قاعدة M-4) وبنفس `@نداء` و`@مش_بترجع`؛ و`@قسم` و`@محاذاة` و`@تصدير @اسم` و`@بدون_مقدمة` ينفع تفرق — عشان جدول متجهات على `arm64` (`نواة/بداية.عين:486-488`) وجدول على كورتكس-M تموضعهم مختلف.» (repair 8: minimal G2 repaired.)

**B-3 — الاختيار والرفض.** M-3 and M-6 verbatim: at most one member matches; a reached call, method call or address-of when none matches is `not-on-target` at the use site («`اقرا_عداد_الدورات` مش متاحة على الهدف ده (`سي-لينكس-arm64`): مفيش جسم ليها على الهدف ده»), with embedded's two notes when they apply («جسم `أرم٦٤` فيه `@تجميع`، وخلفية سي ما بتجمّعش» / «جسم `_` بيقول: …»). A member whose body is exactly `@مش_مدعوم("…")` is the way to put a reason in the message.

**B-4 — المختار بس بيتطلّع.** «الجسم المختار هو اللي بيوصل لـ`البرنامج.الدوال` (`اطلّع_الدوال` `مولّد.عين:9471-9489` بترفض «دالة من غير جسم»؛ `سي.عين:3272`)؛ الباقي بيتفحص في شوط المرمي.» One implementation with M-5: `لمّ_تصريح` (`:2348`) groups instead of refusing, the selector parser and the equality routine are shared.

**B-5 — إمتى.** Bodies exist for what a target branch cannot express: placement that differs per target (B-2), an `@نداء(مقاطعة)` handler whose whole shape differs (`٠٤ §17`), and a declaration a *package* wants to override for a board. Everything else is a target branch inside one body; E-6 covers `_start` without bodies.

### 2.6 The selector — الاختيار

```ebnf
selector = sel_arg { "،" sel_arg } ;
sel_arg  = IDENT | STRING | "_" ;
```

«`IDENT` احتمال من `آلة` أو `نظام_تشغيل` أو `خلفية` أو `طرف`، أو اسم إمكانية `فيه_…` — من **مفردات المترجم** (وصف الهدف)، اللي `مكتبة/هدف.عين` لازم تطابقها (T-2)؛ و`STRING` اسم لوحة لازم يكون وصف معروف للترجمة دي (T-5)؛ و`_` «أي هدف تاني». الوسايط بتتجمع بـ«و» مش «أو»: `@على(لينكس، أرم٦٤)`. واتنين من نفس الاتحاد غلط: «`ويندوز` و`لينكس` من نفس النوع؛ `@على` بتجمع شروط مش بتخيّر». والاسم الغلط غلط: «`أرم٤٦` مش من أسامي الهدف؛ الأسامي: أرم٦٤ س٦٤ أرم٣٢ ريسك٣٢ واسم٣٢ ويندوز لينكس ماك من_غير_نظام أصلية سي صغير كبير فيه_نظام فيه_لوحة …».» No `مش`, no `أو` (D's lesson; conjunction plus `_` serves GNAT pairs, Hare tag sets and dune `select`); overlap is an error, never a specificity rule. Resolving against the compiler's table (departure 2) is what lets the overlay's surfaces bind with no `هدف.عين` loaded and gives the typo message its list without a library lookup.

### 2.7 Which alternatives are checked in which builds (minimal §2.9, normative table for §23)

| الكود | بناء لهدف واحد تحت وصف D | `--كل_الأهداف` |
|---|---|---|
| كود عادي | بيتفحص تحت D وبيتخفّض | بيتفحص تحت كل وصف |
| فرع متاخد / بديل مختار / جسم مختار | بيتفحص تحت D؛ نص `@تجميع` بيتجمّع بآلة D؛ الرفض شغّال لما يتوصل؛ بيتخفّض | نفسه تحت كل وصف بيختاره |
| فرع مش متاخد / بديل مش مختار / جسم مش مختار | بيتحلل ويتحل أسماؤه ويتفحص نوعه تحت D (بعروض D)؛ نص التجميع **ما بيتجمّعش**؛ الرفض متعلّق؛ النداءات ما بتوصّلش (E-3ب)؛ **ما بيتخفّضش** | بيبقى مختار تحت وصفه وبياخد الفحص الكامل هناك |
| عنصر `@مدمج` | التوقيع بيتفحص؛ الجسم من الخلفية | نفسه |
| عنصر سطح مالوش مورّد على D | التصريح تمام؛ الاستعمال الموصول `not-on-target` | في ملخّص التغطية |
| كود ميت (محدش وصله) | أغلاط الأنواع غلط؛ الرفض ملحوظة (R-1) | ملحوظة تحت كل وصف |

**الحدّ الصريح والتأجيل.** «تلات فحوص بس بتاعة الهدف بتتأجل في الكود المش مختار: تجميع نص `@تجميع`، ورفض `بره`، ورفض `اطبع`؛ وكل رفض تاني بيطلع بس لما كود مختار يوصل له (R-1). فحص جسم تحت وصف تاني بيمسك الأسامي والأنواع والعدد وحدود الصفات و`على مسؤوليتي`، ومش بيمسك قواعد العرض: قيمة حرفية بتلبس في `مقاس` على ٦٤ بت وما بتلبسش على ٣٢ غلط لما تتفحص تحت وصف ٣٢ بت في أي فرع. ده مقبول لأن `--كل_الأهداف` بتفحص كل جسم تحت وصفه، ومفيش وصف ٣٢ بت بيتبني النهارده. التأجيل الرابع (فيض القيم الحرفية في الكود المش مختار) هو شرط إعادة فتح القرار، مش جزء منه.»

### 2.8 Hygiene

**H-1 — قواعد واحدة.** The parser, `عين نسّق` and the checker see every alternative; there is no token-skipping construct.

**H-2 — الطبقات (scope cut).** The tidy-`pal` rule (R6 §4.4) is, in this milestone, a Python test: outside `مكتبة/نظام/`, `مترجم/منصة.عين`, the overlay and board packages, no library module imports a concrete OS module (`نظام.ويندوز`, `نظام.لينكس`, `نظام.لينكس_*`) or contains a `بره` block; `مكتبة/نص.عين:6` is its first and only hit and is fixed by W-10. Comparing `النظام`/`الآلة` in the library is *not* a leak (asm per machine is by machine; repair 6). A checker warning `layer-leak` is an O-item.

**H-3 — `@مدمج` زي ما هي.** Library-only, a closed list every backend writes itself (`مولّد.عين:128-142`, `:1141-1148`; `سي.عين:2891-2964`), now also on `ثابت`. A function is `@مدمج` or has a body, never both; `@مدمج` never appears in per-target bodies (no case needs it; `نداء_نظام` stays one plain `@مدمج`). Things *every backend must supply* stay `@مدمج` (Topic 3's `معدن.نام_لحد_مقاطعة` and friends follow this route, `S-targets.md` departure 2); things *source* supplies per target use `@على` or a target branch. R1 §7.2-F's «don't invent a third route» holds.

### 2.9 Syntax and names — final (U2 §4.2 form)

Grammar deltas (Part 3 §1), the whole of them:

```ebnf
file        = [ SEP ] { ( import | decl ) SEP } ;                   (* unchanged in shape: imports and declarations interleave, as حلل_الوحدة does *)
import      = { attr } "هات" path [ "باسم" IDENT ]                    (* attributes before هات: the checker accepts @على only *)
            | "هات" "من" path "{" IDENT { "،" IDENT } [ "،" ] "}" ;
attr_arg    = IDENT | literal | "_" ;                                 (* "_" is meaningful only to @على *)
const_decl  = "ثابت" IDENT [ ":" type ] [ "=" expr ] ;                (* "= expr" omitted only under @مدمج (library) or as a surface item; ":" type then mandatory *)
fn_decl     = … [ fn_body ] ;                                          (* already body-less for @مدمج and بره; now also as a surface item *)
```

The parser change is one: in `حلل_الوحدة` (`محلل_نحوي.عين:379-400`) an `@` at file level calls `حلل_صفات` (`:578`) and then dispatches on the next token — `هات` → `حلل_استيراد` (`:433`) with the attributes attached as `ع_استيراد.ق٣`; anything else → `حلل_تعريف` with the attributes already parsed. No module-header production, no ambiguity in an import-less file (repair 1). `_` lexes as `ر_شرطة` (`رموز.عين:93`), so `حلل_وسيط_صفة` (`:610-616`) accepts one more token kind.

| Name | Translit. | Spoken sentence / meaning | Rejected (category) |
|---|---|---|---|
| `@على(…)` — attribute; on a `هات` line in a surface (binding) or on a declaration (per-target body); args per §2.6 | *ʿala* — "on" | «الكود ده على أرم٦٤»، «على ويندوز هات نظام.ويندوز» — the everyday preposition for "on such-and-such platform". Parseable: `رموز.عين:47` says the lexer never emits `ر_عليه`; after `@` it is `ر_اسم` like any attribute name, looked up by folded key (`مدقق.عين:193-207`). Gender-neutral, so it sits on a `هات` line and on a `دالة` alike. The juxtaposition `@على(أرم٦٤)` above `على مسؤوليتي دالة …` reads «على أرم٦٤ — على مسؤوليتي»: legal, noted, accepted | `@هدف(…)` (embedded — reads «الجسم ده هدفه أرم٦٤», fine on a declaration, wrong on an import line «هدف أرم٦٤ هات …», and it is the module's name); `@لـ` (tatweel); `@لما` (temporal, reads as runtime); `@يطبّق`/`@بتطبّق` (verb forms of the keyword `طبّق`, imply trait semantics — R6 §4.4 warns against blurring); `@بس_على` (two words); `@تنفيذ`/`@سطح` on a module header (ergonomic — the grammar cannot place them, J §3.7) |
| `سطح` / `بديل` — vocabulary in prose, glossary and diagnostics («وحدة سطح»، «البديل على لينكس») | *saṭḥ* / *badīl* | «سطح المضيف» is the heading of both files (`ويندوز.عين:322`, `لينكس.عين:267`) and the checker's own phrase (`مدقق.عين:2661`); «البديل على لينكس» reads as speech | `عقد` (embedded — «عقد الإقلاع» `نواة/بداية.عين:3` is measured facts, another sense; «العقد الوحيد بين الوحدتين» `ويندوز.عين:326` names the *relationship*, which prose may keep); `واجهة` (UI to every Egyptian developer; «الواجهة الأمامية» is the front end here); `توقيع` (one item, not a module); `تنفيذ` (MSA noun) |
| `@مش_مدعوم("…")` — intrinsic, type `أبدا` | *mish madʿūm* | «الحتة دي مش مدعومة على الهدف ده» — said of the place/arm, hence masculine (compare `@مش_بترجع`, feminine because it describes a `دالة`). Negation by `مش` (`٠٢ §9.5`); STRING, never ISTRING; one construct serves both positions (a `_` arm and a per-target body) | `@مش_مدعومة` (embedded — right only as an attribute on a دالة; a second form for one job); `@خطأ_ترجمة` (R1 — names the effect and fires at analysis, the wrong time); `@غير_مدعوم` (MSA `غير`); `@مش_متاح` (temporal "not now"); `وقّف("…")` (runtime — the third outcome, `crash-is-a-third-outcome.md`); `@مستحيل` |
| `هدف` — library module `مكتبة/هدف.عين` | *hadaf* | the driver's own word (`--هدف`, `الهدف`, `هدف_سي`; U2 §4.1 recommends reuse) | `منصة` (the compiler's OS layer, `مترجم/منصة.عين`); `مضيف` (the OS surface); `بيئة` (`بيئة_التشغيل.عين`) |
| `آلة { يا أرم٦٤ يا س٦٤ يا أرم٣٢ يا ريسك٣٢ يا واسم٣٢ }` | *āla* | «الآلة اللي الكود بيتولّد ليها» — the driver's word (`تنفيذي.آلة_arm64`; «بالآلة مش بالنظام» `مدقق.عين:2676`); variants are the CLI's own Arabic aliases (`سواق.عين:389-394`); `ريسك٣٢` is how "RISC-V 32" is said; `واسم٣٢` is "wasm" said aloud; Thumb/M-profile is a CPU detail carried by `المعالج` | `معمارية` (prose word, four syllables); `معالج` (the core, one level down — reserved); `ريسك_في٣٢` (two words glued); `رف٣٢` (opaque); `ثمب` (rejected by Topic 3); Latin variant names (Latin belongs in strings, `٠١ §5.2`) |
| `نظام_تشغيل { يا ويندوز يا لينكس يا ماك يا من_غير_نظام }` | *niẓām tashghīl* | the glossary's term; `نظام` alone is the prelude module. `من_غير_نظام` is the flag's own word (`سواق.عين:523`; glossary «من غير نظام تحتك») and Topic 3 settled on it | `من_غير` (minimal — «النظام من غير» is not a sentence); `مفيش` (the null literal); `حر` ("free of charge"); `عاري` (naked functions); `معدن` (Topic 2/3's *module*: what stands in for the OS, not "no OS") |
| `خلفية { يا أصلية يا سي }` | *khalfiyya* | the glossary's word for backend; «الخلفية الأصلية» vs «خلفية سي» is how the roadmap already talks (D-16) | `مولّد` (the arm64 generator module); `طريق` (prose) |
| `طرف { يا صغير يا كبير }` | *ṭaraf* | «كبيرة الطرف» is the kernel's own word for big-endian (`نواة/بداية.عين:60-62`) | `ترتيب` (prelude enum, U2 §4.1 collision) |
| `الآلة النظام الخلفية الطرف اللوحة المعالج` — identity constants; `فيه_نظام فيه_لوحة فيه_ملفات فيه_مجرى_خطأ فيه_استيراد فيه_تجميع فيه_مقاطعات فيه_عشري فيه_عشري٦٤ فيه_قسمة فيه_مكتبة_نظام` — capabilities; `أكبر_ذرّية الأنوية` — numbers; `عرض_المؤشر` — derived | — | definite-article nouns for "the one we are building for"; `فيه_…` is «فيه FPU؟» as a Cairene asks it — the positive form D's lesson asks for; `عرض_المؤشر` in bytes like `@حجم`, derived as `@حجم(مقاس)` so no compiler-filled constant can disagree with the type table | `عنده_…` (R6 — personifies the machine); `بدون_نظام`/`مش_…` as constants (the `version(!Windows)` trap); `بتات_المؤشر` (minimal — a second unit for one fact); shorthand constants `ويندوز`/`أرم٦٤` as `عام ثابت` (ergonomic — one spelling with two resolutions, and a day-one collision with `هات نظام.ويندوز`; repair 3 — write `النظام == نظام_تشغيل.ويندوز`, the library's own form, `مكتبة/صفات.عين:86`) |
| `@مدمج` on a `ثابت` without initialiser | — | no new name; «مدمج جوه المترجم» applies to a value as to a body | a synthesised file-less module (nothing in source to read; the union types must live somewhere) |
| `وصف_الهدف` — compiler record, module `مترجم/وصف_الهدف.عين`, field `خيارات.الهدف` | *waṣf il-hadaf* | «وصف الهدف» — what the driver hands every stage; the compiler package must never contain a module named `هدف` (`module-shadowing-bug.md`, both directions) | `هدف` (embedded's `مترجم/هدف.عين` — the shadowing trap); `خيارات` (the driver's option struct) |
| `وحدة_التشغيل`, `استيرادات_التشغيل` — descriptor fields | — | «وحدة التشغيل» — the library module whose `بره` block the runtime stub imports from (`نظام.ويندوز`, later `نظام.ماك`, none on Linux/raw), and the names it needs; replaces `مسار_ويندوز()` (`مدقق.عين:6239-6241`) | a literal per OS in the checker (the thing macOS would have added a third of) |
| `*.هدف` in `مترجم/أهداف/`; `عين أهداف` (proposed verb) | — | the descriptor's own word; Topic 3 settled the file kind | `*.لوحة` (a board is one kind of target) |
| `أهداف = "…"` in `عين.حزمة` | — | «أهداف الحزمة» | a per-target dependency section (G-C5; not until packages exist, M10-ب) |
| `--كل_الأهداف` on `افحص` (and `ابني`) | *kull il-ahdāf* | «افحصه على كل الأهداف» | `--هدف الكل` (a target named "all" is a lie the table would carry); `--شامل` (exhaustive matching); `--كل_المنصات` (`منصة` is taken) |
| `not-on-target` — code; «`X` مش متاحة على الهدف ده (`الاسم`): السبب» — form | — | the family of `no-os`/`no-imports` (`مدقق.عين:1619-1637`); one form, the descriptor's name in parentheses | `unsupported-here` (says less) |
| `unsupported-unreached` — note code | — | the same refusal, found in the sweep | — |
| `ترميز` — `مكتبة/ترميز.عين` for the UTF-16 helpers now in `نظام.ويندوز` | *tarmīz* | «ترميز» is the glossary's word for encoding (`معجم-المصطلحات.md:108`) | `نص/يونيكود.عين` (a subdirectory for two functions); leaving them in `نص.عين` (they are encoding, not text) |
| `نواة/آلة.عين` — the kernel's per-architecture module (future) | — | avoids `نواة` (prelude root, `مكتبة/نواة.عين:1`); «آلة» is the driver's word | `نواة/معمارية.عين`; `نواة/نواة_arm64.عين` (Latin in a name) |
| glossary rows | — | *target → هدف*, *target descriptor → وصف الهدف*, *target branch → فرع هدف*, *surface → سطح*, *alternative → بديل*, *per-target bodies → أجسام بالهدف*, *board → لوحة*, *capability → إمكانية* (prose only), *native backend → خلفية أصلية*, *unsupported on this target → مش متاح على الهدف ده* | — |

Bidi: every argument of `@على` is an Arabic identifier or `_`; machine and board names appear in Latin only inside strings and on the command line, as today (`٠١ §5.2`).

---

## 3. Worked examples in عين

All RTL-safe; Latin only inside string literals; no arrow tokens; arms are `نمط يبقى تعبير`.

### 3.1 `مكتبة/هدف.عين` (complete)

```
//! هدف: اللي البرنامج بيتبني ليه — ثوابت وقت الترجمة.
//!
//! اللي عليه `@مدمج` المترجم بيملاه من وصف الهدف **بالاسم**: لو الاسم اللي
//! المترجم عارفه مش موجود هنا — أو العكس — البناء بيقع عند التصريح، فالمكتبة
//! والمترجم ما يقدروش يختلفوا في سكات (نفس حجة `@مدمج` على الدوال، ٠٦ §٢٫٩).
//! والإمكانيات كلها بالإيجاب: «فيه كذا؟» — الكود اللي بيسأل «فيه نظام؟» بيشتغل
//! على أي نظام جديد من غير ما يتلمس.

/// المعالج اللي الكود بيتولّد ليه. قايمة مقفولة: معالج جديد = احتمال هنا وصف
/// في المترجم مع بعض.
عام نوع آلة { يا أرم٦٤ يا س٦٤ يا أرم٣٢ يا ريسك٣٢ يا واسم٣٢ }

/// نظام التشغيل تحت البرنامج، أو «من غير نظام» لما مفيش (`--من_غير_نظام`).
عام نوع نظام_تشغيل { يا ويندوز يا لينكس يا ماك يا من_غير_نظام }

/// مين اللي بيطلّع الكود: مولّد عين نفسه، ولا نص `C` لمترجم تاني.
عام نوع خلفية { يا أصلية يا سي }

/// ترتيب البايتات. صغير على كل هدف في السنة الأولى.
عام نوع طرف { يا صغير يا كبير }

// ─── الهوية — عشان «شوف» تبقى شاملة ───
@مدمج عام ثابت الآلة: آلة
@مدمج عام ثابت النظام: نظام_تشغيل
@مدمج عام ثابت الخلفية: خلفية
@مدمج عام ثابت الطرف: طرف
/// اسم اللوحة والمعالج زي ما الوصف بيكتبهم (`"pico2"`، `"cortex-m33"`)، وفاضيين لو مفيش.
@مدمج عام ثابت اللوحة: نص
@مدمج عام ثابت المعالج: نص

// ─── الإمكانيات — كلها بالإيجاب ───
/// فيه نظام تحتنا: مقابض وملفات ومخصص عمومي.
@مدمج عام ثابت فيه_نظام: منطقي
/// فيه وصف لوحة (`--لوحة`): مناطق ذاكرة وجهاز خرج.
@مدمج عام ثابت فيه_لوحة: منطقي
@مدمج عام ثابت فيه_ملفات: منطقي
/// فيه مجرى خطأ: `اطبع` و`اطبع_خطأ` وسطر الفخ ليهم مكان يروحوا له.
@مدمج عام ثابت فيه_مجرى_خطأ: منطقي
/// الصورة بتستورد رموز: `بره "…"` ليها معنى (ويندوز وماك؛ لينكس الثابت والخام لأ).
@مدمج عام ثابت فيه_استيراد: منطقي
/// `@تجميع` بيتجمّع هنا: خلفية أصلية وليها مجمّع نصي (أرم٦٤ بس النهارده).
@مدمج عام ثابت فيه_تجميع: منطقي
/// فيه مقاطعات: `@نداء(مقاطعة)` ليها معنى (واسم٣٢ لأ).
@مدمج عام ثابت فيه_مقاطعات: منطقي
@مدمج عام ثابت فيه_عشري: منطقي
@مدمج عام ثابت فيه_عشري٦٤: منطقي
@مدمج عام ثابت فيه_قسمة: منطقي
/// مكتبة النظام إجباري (ماك: `libSystem`).
@مدمج عام ثابت فيه_مكتبة_نظام: منطقي
/// أكبر عرض ذرّي بالبايتات، وصفر يعني مفيش.
@مدمج عام ثابت أكبر_ذرّية: مقاس
/// عدد الأنوية، وصفر يعني النظام هو اللي بيقرر.
@مدمج عام ثابت الأنوية: مقاس

/// عرض المؤشر بالبايتات — من جدول الأنواع نفسه، مش قيمة تانية ممكن تختلف عنه.
عام ثابت عرض_المؤشر: مقاس = @حجم(مقاس)
```

### 3.2 The hobbyist's first target branch

```
هات من هدف { النظام، نظام_تشغيل، عرض_المؤشر }

/// اللي بيتحط بين مجلد واسم. الفرعين بيتفحصوا على كل مضيف؛ المختار بس بيتطوى.
ثابت فاصل_المسار: نص = لو النظام == نظام_تشغيل.ويندوز { "\\" } والا { "/" }

/// مخزن يشيل عنوانين مهما كان عرض المؤشر — ثابت هدف في نوع مصفوفة.
حط عنوانين: [عرض_المؤشر * ٢]بايت = [٠؛ عرض_المؤشر * ٢]

دالة ابدأ() {
    اطبع("الفاصل: {فاصل_المسار}، والمؤشر {عرض_المؤشر} بايت")
}
```

`اطبع` is fine here because `فيه_مجرى_خطأ` holds on every hosted row; under `--من_غير_نظام` it is `not-on-target` at this line, naming the capability.

### 3.3 One function, per-architecture assembler, honest about the C route

```
هات من هدف { الآلة، فيه_تجميع }

/// عداد الدورات بتاع المعالج. على الخلفيات اللي ما بتجمّعش (سي، واسم) مفيش.
عام دالة اقرا_عداد_الدورات(): ط٦٤ {
    لو مش فيه_تجميع {
        @مش_مدعوم("عداد الدورات محتاج تجميع، والخلفية دي ما بتجمّعش")
    }
    حط ق: ط٦٤ = ٠
    شوف الآلة {
        أرم٦٤ يبقى على مسؤوليتي {
            @تجميع("mrs {٠}, cntvct_el0"، مخرجات: [ق])
        }
        س٦٤ يبقى على مسؤوليتي {
            @تجميع("rdtsc ; shl rdx, 32 ; or rax, rdx"، مخرجات: [ق]، يبوظ: ["rdx"])
        }
        _ يبقى @مش_مدعوم("عداد الدورات مش متاح على الآلة دي")
    }
    رجّع ق
}
```

On `arm64` the first arm is assembled and lowered; the `س٦٤` arm is checked as عين (operands, locals, `على مسؤوليتي`) and its text carried. On `سي-لينكس-arm64` the function is refused *at its reached uses only*; a program that never calls it builds, and `افحص` shows the note. On `x64` today `فيه_تجميع` is `غلط`, so the first `لو` selects the refusal; the day `خلفية/مجمّع_س٦٤.عين` lands the row flips and this source starts working unedited.

### 3.4 The host surface — `مكتبة/نظام/مضيف.عين` (new; signatures are `ويندوز.عين:342-572`'s, verbatim — repair 2)

```
//! نظام.مضيف: سطح المضيف — اللي المكتبة محتاجاه من نظام التشغيل، من غير أجسام.
//!
//! الوحدة دي **سطح**: كل تصريح من غير جسم هنا بيجيب جسمه من البديل اللي سطر
//! `@على` بتاعه مطابق للهدف. والمدقق بيتأكد في **كل** بناء، على أي مضيف، إن كل
//! بديل فيه كل اسم من دول بنفس النوع بالحرف — فالجملة «نفس التواقيع بالحرف» اللي
//! كانت تعليق في `ويندوز.عين` و`لينكس.عين` بقت قاعدة.
//!
//! على هدف مالوش بديل (من غير نظام ومن غير لوحة) الأسامي دي موجودة ومش متاحة:
//! اللي يناديها بياخد «مش متاحة على الهدف ده» بالاسم، وقت الترجمة.

@على(ويندوز)   هات نظام.ويندوز
@على(لينكس)    هات نظام.لينكس
@على(ماك)      هات نظام.ماك        // M10: بديل ماك فوق `libSystem` (D-8)
@على(فيه_لوحة) هات نظام.معدن       // الموضوع ٣: اللوحة — خطّاف كتابة وكومة من الوصف

/// الوسيطات كلها بايتات UTF-8 مفصولة بصفر، وعددها. (مشتركة: كانت متعرّفة مرتين،
/// `ويندوز.عين:473` و`لينكس.عين:412`؛ البدايل بتستوردها من هنا.)
عام نوع وسيطات_مضيف {
    عام بايتات: []بايت
    عام عدد: مقاس
}

عام ثابت مضيف_خطأ_الذاكرة: ط٣٢
عام ثابت مضيف_خطأ_النهاية: ط٣٢
عام ثابت مضيف_خطأ_المقبض: ط٣٢

/// معنى كود الغلط: ١ مش موجود، ٢ ممنوع، ٣ مسار بايظ، ٠ غير كده.
عام دالة مضيف_صنف_الخطأ(كود: ط٣٢): ص٣٢
/// `ن` بايت قراية وكتابة، أو «مفيش».
عام دالة مضيف_احجز(ن: مقاس): *بايت؟
عام دالة مضيف_سيب(م: *بايت، ن: مقاس)
@مش_بترجع
عام دالة مضيف_اطلع(كود: ص٣٢)
عام دالة مضيف_مقبض_قياسي(صنف: ط٣٢): مقاس؟
عام دالة مضيف_افتح(مسار: نص، للكتابة: منطقي): مقاس والا ط٣٢
عام دالة مضيف_موجود(مسار: نص): منطقي
عام دالة مضيف_امسح(مسار: نص): فاضي والا ط٣٢
عام دالة مضيف_اقرا(مقبض: مقاس، مخزن: []بايت): مقاس والا ط٣٢
عام دالة مضيف_اكتب(مقبض: مقاس، بيانات: []ثابت بايت): فاضي والا ط٣٢
عام دالة مضيف_حجم(مقبض: مقاس): ط٦٤ والا ط٣٢
عام دالة مضيف_اقفل(مقبض: مقاس)
عام دالة مضيف_وسيطات(): وسيطات_مضيف والا مشكلة_ذاكرة
```

`نظام.عين:3`, `ذاكرة.عين:9`, `نظام/ملفات.عين:8` keep `هات نظام.مضيف` unchanged. `ويندوز.عين` and `لينكس.عين` lose their copies of `وسيطات_مضيف` and the «by convention» comments, gain `هات من نظام.مضيف { وسيطات_مضيف }`, and nothing else. The `ماك` and `فيه_لوحة` lines land with their alternatives (M10; Topic 3's M11) — a line whose module does not exist yet is «مفيش وحدة» as today, so they are *not* written before their files.

### 3.5 The per-machine surface with shared bodies — `مكتبة/نظام/نواة_لينكس.عين`

```
//! نظام.نواة_لينكس: اللي بيفرق بين معالج ومعالج على لينكس — أرقام النداءات
//! وتخطيط `stat` — والباقي مشترك وعايش هنا مرة واحدة. الربط **بالآلة** مش
//! بالنظام، عشان البناء من غير نظام على `arm64` (`٢٢_لينكس_تحية`) يلاقيه كمان.

@على(أرم٦٤) هات نظام.لينكس_arm64
@على(س٦٤)   هات نظام.لينكس_x64

// ─── السطح: البديل بتاع كل آلة بيجيب القيم دي ───
عام ثابت ن_read: ص٦٤
عام ثابت ن_write: ص٦٤
عام ثابت ن_exit_group: ص٦٤
عام ثابت ن_mmap: ص٦٤
// … باقي الأرقام زي `لينكس_arm64.عين:40-59`
عام ثابت افتح_مجلد: ص٦٤
عام ثابت حجم_حالة: مقاس
عام ثابت إزاحة_النوع: مقاس
عام ثابت إزاحة_الحجم: مقاس
عام ثابت إزاحة_الكتل: مقاس

// ─── مشترك: جسم واحد هنا بدل نسختين «بنفس الأسامي بالحرف» ───

/// نداء نواة لينكس برقمه وست وسايط. الجسم بيطلّعه المولّد لكل خلفية.
@مدمج
عام دالة نداء_نظام(رقم: ص٦٤، أ: ص٦٤، ب: ص٦٤، ج: ص٦٤، د: ص٦٤، هـ: ص٦٤، ز: ص٦٤): ص٦٤

عام دالة نداء٣(رقم: ص٦٤، أ: ص٦٤، ب: ص٦٤، ج: ص٦٤): ص٦٤ {
    على مسؤوليتي { رجّع نداء_نظام(رقم، أ، ب، ج، ٠، ٠، ٠) }
}
// … نداء٠ لـ نداء٦ زي `لينكس_arm64.عين:76-101`
```

`لينكس.عين:23-28` keeps its `هات من نظام.نواة_لينكس { … }` unchanged; `لينكس_arm64.عين` and `لينكس_x64.عين` shrink to their constant tables (`:40-59`, `:106-109`). The `@مدمج` dispatch is by name (`مولّد.عين:1141-1148`), so moving `نداء_نظام`'s declaration changes nothing in three backends.

### 3.6 The kernel's per-architecture module — `نواة/آلة.عين` (the shape for the day a second machine exists)

```
//! آلة: اللي بيفرق بالمعمارية في النواة. توقيع واحد، وجسم لكل آلة.
هات هدف

/// عدّاد الدورات من الجهاز.
@على(أرم٦٤)
عام دالة اقرا_عداد_الدورات(): ط٦٤ {
    حط ق: ط٦٤ = ٠
    على مسؤوليتي { @تجميع("mrs {٠}, cntvct_el0"، مخرجات: [ق]) }
    رجّع ق
}

@على(ريسك٣٢)
عام دالة اقرا_عداد_الدورات(): ط٦٤ {
    حط فوق: ط٣٢ = ٠
    حط تحت: ط٣٢ = ٠
    على مسؤوليتي {
        @تجميع("csrr {٠}, mcycleh ; csrr {١}, mcycle"، مخرجات: [فوق، تحت])
    }
    رجّع (فوق زي ط٦٤) << ٣٢ | (تحت زي ط٦٤)
}

@على(_)
عام دالة اقرا_عداد_الدورات(): ط٦٤ {
    @مش_مدعوم("عدّاد الدورات مش متاح على الهدف ده")
}

/// جدول المتجهات: نفس التوقيع، والتموضع بيفرق (B-2).
@على(أرم٦٤) @قسم(".vect") @محاذاة(٢٠٤٨) @بدون_مقدمة
على مسؤوليتي دالة جدول_المتجهات() { @تجميع("""  b معالج_الاستثناء
    .محاذاة 128
    …""") }

@على(أرم٣٢) @قسم(".vectors") @محاذاة(١٢٨) @بدون_مقدمة
على مسؤوليتي دالة جدول_المتجهات() { @تجميع(""" .word __ain_stack_top
    .word __ain_reset
    …""") }
```

On `سي-لينكس-arm64` a reached call says:

```
نواة/بداية.عين:226:16: خطأ: «اقرا_عداد_الدورات» مش متاحة على الهدف ده (سي-لينكس-arm64): مفيش جسم ليها على الهدف ده
  ملحوظة: جسم «أرم٦٤» فيه `@تجميع`، وخلفية سي ما بتجمّعش
  ملحوظة: جسم «_» بيقول: عدّاد الدورات مش متاح على الهدف ده
```

`نواة/بداية.عين` itself (23 `@تجميع`, `@نداء(مقاطعة)` at `:446`, `.vect` at `:486`) needs no change to keep building for arm64: no selector ⇒ selected code ⇒ assembled by the descriptor's machine, which is today's behaviour.

### 3.7 A naked entry that is one file on two machines (E-6)

```
@تصدير @اسم("_start")
@بدون_مقدمة
على مسؤوليتي دالة ابدأ_النواة() {
    شوف الآلة {
        أرم٦٤ يبقى @تجميع("""
            adrp x0, مكدس_النواة
            add x0, x0, #:lo12:مكدس_النواة
            add x0, x0, #16, lsl #12
            mov sp, x0
            b الرئيسية
        """)
        _ يبقى @مش_مدعوم("النواة دي لسه arm64 بس")
    }
}
```

Building for arm64 is byte-identical to today's `نواة/بداية.عين:34-54` shape; building for x64 and reaching `_start` refuses with the message.

### 3.8 A board package with its own surface (Topic 3's board is `نظام.معدن`; the package's *own* layer uses the same form)

```
//! لوحات/pico2/عتاد.عين — سطح العتاد بتاع الحزمة: دبابيس ويوارت، جسم لكل لوحة.
@على("pico2")        هات عتاد_rp2350
@على("nucleo-f401")  هات عتاد_stm32f4

عام دالة علّي_دبوس(رقم: ط٨)
عام دالة وطّي_دبوس(رقم: ط٨)
عام دالة ابعت_بايت(ب: بايت)
```

with `لوحات/pico2/عين.حزمة` carrying `اسم = "pico2"` and `أهداف = "pico2 nucleo-f401"`. A program built with `--لوحة nucleo-f401` binds `عتاد_stm32f4`; with `--لوحة pico2`, `عتاد_rp2350`; with `--هدف لينكس-arm64` every `عتاد.*` use is `not-on-target` naming the surface and listing the two boards. A board string that names no known descriptor («`"pico3"` مش وصف معروف؛ المعروف: … pico2 nucleo-f401») is an error at the line (T-5).

### 3.9 A descriptor file and the package's target list

```
# مترجم/أهداف/ماك-arm64.هدف — صف للفحص بس لحد ما الماك يوصل (D-18)
اسم = "ماك-arm64"
الآلة = أرم٦٤
النظام = ماك
الخلفية = أصلية
الصيغة = ماخ
عرض_المؤشر = 8
الطرف = صغير
فيه_ملفات = صح
فيه_مجرى_خطأ = صح
فيه_استيراد = صح
فيه_مكتبة_نظام = صح
فيه_تجميع = صح
فيه_مقاطعات = صح
فيه_عشري = صح
فيه_عشري٦٤ = صح
فيه_قسمة = صح
أكبر_ذرّية = 8
الأنوية = 0
وحدة_التشغيل = "نظام.ماك"
استيرادات_التشغيل = "write exit"
الاصطلاح = آبل
```

```
# عين.حزمة
اسم = "مترجم"
نسخة = "0.1.0"
أهداف = "arm64 x64 لينكس-arm64 لينكس-x64 سي-لينكس-arm64 ماك-arm64"
```

Shipped rows: `arm64` (Windows), `x64` (Windows), `لينكس-arm64`, `لينكس-x64`, `سي` (Windows flavour), `سي-لينكس-arm64`, `سي-لينكس-x64` — the seven spellings of `سواق.عين:388-417` — plus `من_غير_نظام-arm64` (what `--من_غير_نظام` selects with `--هدف arm64`) and the check-only rows `ماك-arm64`, `أرم٣٢-فحص`, `ريسك٣٢-فحص`, `واسم٣٢-فحص` (embedded §9.3: they let `--كل_الأهداف` judge the library's width hygiene before any 32-bit encoder exists). `--من_غير_نظام` and `--خام` stay modifiers on a row; `--لوحة X` loads `X.هدف` (Topic 3 T-3).

### 3.10 What the checker says (final forms)

| Situation | Message |
|---|---|
| `@تجميع` reached on `سي-لينكس-arm64` | «`@تجميع` مش متاحة على الهدف ده (`سي-لينكس-arm64`): مفيش مجمّع نصي للخلفية دي (`فيه_تجميع` = غلط)» + note «حط لها فرع `لو فيه_تجميع`، أو جسم عين عادي في `والا`» |
| `بره` reached on `لينكس-x64` | «`WriteFile` مش متاحة على الهدف ده (`لينكس-x64`): مفيش استيراد في صورة ثابتة (`فيه_استيراد` = غلط)» |
| `اطبع` reached on `من_غير_نظام-arm64` | «`اطبع` مش متاحة على الهدف ده (`من_غير_نظام-arm64`): مفيش جهاز خرج (`فيه_مجرى_خطأ` = غلط)» + note «اكتب على الجهاز بـ`@اكتب_متقلب`، أو ابني بـ`--لوحة` عشان `نظام.معدن` تركّب خطّاف» |
| surface item missing | «`نظام.لينكس` بديل لـ`نظام.مضيف` بس ناقصها `مضيف_حجم`» (at `لينكس.عين:1`, every build, every host) |
| surface type mismatch | «`مضيف_اقرا` في `نظام.ماك` نوعها مختلف عن السطح `نظام.مضيف`: المعامل التاني `[]ط٨` والسطح بيقول `[]بايت`» |
| two matches | «`نظام.مضيف` ليها بديلين على `لينكس-arm64`: `نظام.لينكس` و`لوحات.وهمي` — الاختيارين بيتقاطعوا» |
| no provider, reached | «`مضيف_افتح` مش متاحة على الهدف ده (`من_غير_نظام-arm64`): `نظام.مضيف` مالوش بديل عليه» + note «السطح متنفّذ على: ويندوز، لينكس» |
| unreached refusal in `افحص` | ملحوظة: «`اقرا_عداد_الدورات` مش متاحة على `واسم٣٢`، بس محدش بيناديها» (`unsupported-unreached`) |
| selector typo | «`أرم٤٦` مش من أسامي الهدف؛ الأسامي: أرم٦٤ س٦٤ أرم٣٢ ريسك٣٢ واسم٣٢ ويندوز لينكس ماك من_غير_نظام أصلية سي صغير كبير فيه_نظام فيه_لوحة فيه_ملفات …» |
| two args of one union | «`ويندوز` و`لينكس` من نفس النوع؛ `@على` بتجمع شروط مش بتخيّر» |
| `@مدمج ثابت` outside the library | «`@مدمج` مسموح بس في مكتبة عين-٠ نفسها» (`:1208-1211`, unchanged) |
| `@مدمج ثابت` whose variant the compiler does not know | «`آلة` مفيهاش احتمال «أرم٦٤»» / «`@مدمج ثابت` مش معروفة للمترجم: `فيه_ليزر`» (at the declaration) |
| attribute other than `@على` before `هات` | «السمة `@تصدير` ما بتتحطش على `هات`» |
| non-`@على` same-named declaration beside per-target bodies | «الاسم `ف` معرّف مرتين» (`:946`, unchanged) |

### 3.11 macOS, the day the Mac arrives

`مكتبة/نظام/مضيف.عين` gains the `@على(ماك) هات نظام.ماك` line; `مكتبة/نظام/ماك.عين` is an ordinary alternative over `بره "libSystem" { @اسم("write") دالة اكتب_س(…): فرق … }` with the fourteen `مضيف_*` items; `مترجم/أهداف/ماك-arm64.هدف` is §3.9; `bootstrap/تراكب_ماك/حزمة/منصة.عين` is the compiler's own OS layer for the bootstrap path (D-15). `--كل_الأهداف` checks `نظام.ماك` against the surface on this laptop from 2026-09-14; the Mac then judges the Mach-O writer, `codesign`, the runtime and execution (D-18 — the checker judged shape, the oracle judges behaviour).

---

## 4. Lowering per backend

**Shared (checker → IR).** The checker records, per `لو`/`شوف` node, the selected arm (or "not a target branch"); `بناء_تمثيل` builds only that arm (`ابن_لو` `:2346`, `ابن_شوف` `:366`), so the IR that reaches `خفض_التحكّم` and both selectors is exactly what a program with the other arms deleted would produce. Surface items were redirected to the selected alternative's functions by the checker; unselected per-target bodies never entered `البرنامج.الدوال`; `هدف.*` constants are folded values by then. No backend knows any of this happened — that is the test: `--اطبع_التمثيل` of a target branch shows one arm and no compare.

**arm64 (native, `مولّد.عين`).** `فيه_تجميع = صح`. Selected `@تجميع` text is assembled in the checker as today (`تج.جمّع`, `:10562`) and its words stored in the resolution steps; `@نداء(مقاطعة)`, `@قسم`, `@محاذاة`, `@بدون_مقدمة` unchanged. `رفض_arm64` (`:1770-1794`) stays as an invariant for compiler-internal helpers.

**x64 (native, `خلفية/*.عين`).** `فيه_تجميع = غلط` until `خلفية/مجمّع_س٦٤.عين` exists — an honest fact in the row, not a limitation hidden in a late message (`لينكس_arm64.عين:24-30` records there is none). `@مدمج نداء_نظام`, `@حاجز`, everything else as today. When the assembler lands, the row flips one boolean and every `شوف الآلة { س٦٤ يبقى @تجميع(…) }` in the wild starts building. `@نداء(مقاطعة)` on x64 stays specified-only (`٠٤ §17`) and is refused by name at check time when the descriptor is `س٦٤` instead of failing through `رفض_arm64` with the misleading message U1 §2.4 records.

**C (`خلفية/سي.عين`).** `الخلفية == سي` ⇒ `فيه_تجميع = غلط`, so library assembler sits in unselected arms and a kernel's `@على(أرم٦٤)` bodies are unselected — the fourth architecture, expressed as two descriptor facts. Three changes: (1) the header stubs (`سي.عين:803-817`, `:1812-1828`) are emitted for the descriptor's machine only — the third-arch `#else` that silently takes x86-64 syscall numbers disappears (embedded §5; the `#if defined(__aarch64__)` around `ain_sys` is the one place a textual conditional is correct, because the C file is compiled elsewhere — but it now has two honest arms and an `#error`); (2) the three silent drops (`@نداء(مقاطعة)`, `@قسم`, `@تصدير` — never consulted, U1 §2.6) become `مش_مدعوم` refusals by name beside `@بدون_مقدمة`'s (`:3275-3277`) until each has an emission; (3) `@مدمج` bodies unchanged (`:2891-2964`). `فيه_استيراد` follows the flavour (Windows imports `kernel32`; Linux static does not; macOS links `libSystem`). D-16's «C مالوش معنى لنواة على المعدن» stands for the project's OS; a bare-metal C flavour for boards is Topic 3's M11 (`S-targets.md`), which reads the same descriptor.

**Coming 32-bit and wasm32 rows.** The descriptor sets `عرض_المؤشر = ٤`, `محاذاة_ط٦٤ = ٨` (AAPCS32/ilp32/wasm32), `فيه_تجميع` per backend (Thumb/RV32 text assemblers are M14 work; wasm32 never), `فيه_مقاطعات = غلط` on wasm, `فيه_قسمة`/`فيه_عشري` per `المعالج`. `جدول_أنواع` registers `مقاس`/`فرق` at 32 bits (`أنواع.عين:486-487`), the six IR literals read the field, `نوع_معامل_تجميع` (`مدقق.عين:10761-10766`) becomes "word-sized" (Topic 3 C-4). `--كل_الأهداف` with the check-only rows catches, today, every `ثابت` that fits 64 but not 32 bits, every `[@حجم(نص)]`-style literal and every `@حجم`-sized array in the library — before a single instruction of those backends exists. That is E-8's concrete payoff for U3 §5 and R5 W-1's own oracle.

**Runtime imports.** `استيرادات_وقت_التشغيل` (`مدقق.عين:6228-6241`) reads `وصف_الهدف.وحدة_التشغيل` and `استيرادات_التشغيل` instead of the literal `"نظام.ويندوز"` and the three hard-coded names — none on Linux/raw, `نظام.ماك` with `write`/`exit` on macOS.

---

## 5. Migration

| What | Change | Why it is small / the guard |
|---|---|---|
| `مترجم/مدقق.عين:2653-2684` `اربط_المضيف` | deleted; the generic binder runs at `:2195` | the two tables become two library files; M-8 makes the fallback unnecessary |
| `مكتبة/هدف.عين` | new (§3.1) | 60 lines |
| `مكتبة/نظام/مضيف.عين` | new (§3.4): 16 items copied from `ويندوز.عين:342-572` with bodies removed; `وسيطات_مضيف` moved here | pure signature text |
| `مكتبة/نظام/ويندوز.عين`, `لينكس.عين` | drop the duplicate `وسيطات_مضيف` (`:473`, `:412`) and the «by convention» comments (`:322-331`, `:267-271`); add `هات من نظام.مضيف { وسيطات_مضيف }`; nothing else | the checker now enforces what the comments promised |
| `مكتبة/نظام/نواة_لينكس.عين` | new (§3.5); `@مدمج نداء_نظام` and `نداء٠..٦` move here from `لينكس_arm64.عين:73-101`/`لينكس_x64.عين` | removes one duplicated layer |
| `مكتبة/نص.عين:6` `هات نظام.ويندوز` | `عدد_وحدات_يونيكود١٦`/`اكتب_يونيكود١٦` (pure code, `ويندوز.عين:180-240`) move to `مكتبة/ترميز.عين`; `نص.عين` and `ويندوز.عين` import it | the only OS-named import outside `نظام/` goes; the H-2 test then holds by grep |
| `مترجم/اختبارات/تجميع/` (41 files), the 15 `@تجميع` files in `بدون_نظام/`, `33_كلمات_النظام.عين` | **no source change.** A64 witnesses, arm64-only. On x64 and C they refuse at check time with `not-on-target` instead of at codegen; the harness matchers change form (`test_x64_corpus.py:151-158` looks for `"x64:"`, `test_linux_corpus.py:24` for «لينكس: …», `test_c_corpus.py:361-419` for «سي:») | floors `AGREED_AT_LEAST = 62`, `SUITES_AGREED_AT_LEAST = 76` unchanged; a refusal not in the form is a crash (third outcome) |
| three twins (ergonomic §6) | `26_قفل_دوّار`, `34_تفرّع_لدالة`, `بدون_نظام/16_بداية_بتنده_عين` get `شوف الآلة` twins in the new suite with `س٦٤ يبقى @مش_مدعوم(…)`; the originals stay as the "no selector" witnesses | the suite holds E-4/E-5/E-6 with real programs; the x64 outcome for the twins is «مرفوض بعلامة» |
| `نواة/بداية.عين` (23 `@تجميع`, `@نداء(مقاطعة)` `:446`, `.vect` `:486`) | **unchanged** — the kernel is arm64 and `--خام` is arm64 (`سواق.عين:987`). §3.6/§3.7 is what it looks like when a second machine comes; `نواة/آلة.عين` is created then | `test_kernel_qemu.py` and `qemu-boot-contract.md` unchanged; `--كل_الأهداف` over `نواة/` with the check-only rows reports the known refusal set, not a failure |
| `مترجم/منصة.عين` + `bootstrap/تراكب_لينكس/حزمة/منصة.عين` | **unchanged, deliberately** (D-15: the compiler is عين-٠; stage 0 must parse it; `@على … هات` is new grammar). The day D-15 reopens, `منصة.عين` becomes a surface with `منصة/ويندوز.عين`, `منصة/لينكس.عين`, `منصة/ماك.عين` and the overlay's `حزمة/` half is deleted (O-item) | the overlay's `حزمة/` half is the compiler's own mechanism on the bootstrap path only |
| `bootstrap/تراكب_لينكس/مكتبة/نظام/` | gains byte-identical copies of `مضيف.عين` and `نواة_لينكس.عين`; its `لينكس.عين`, `لينكس_arm64.عين`, `لينكس_x64.عين` are refreshed to the new (shrunk) versions | the loader adds overlay-only files (`تحميل.عين:425-438`); `filecmp` grows to five files; the replaced-vs-added guard (M-8) |
| `bootstrap/مكتبة٠/` | untouched (D-13); it has no `هدف.عين`, so `هات هدف` is «مفيش وحدة» there by construction; its `نظام.عين:3`, `ذاكرة.عين:5`, `نظام/ملفات.عين:4` import `نظام.ويندوز` directly, so nothing binds | — |
| driver | `شغّل`/`اختبر` forward the descriptor (today they drop `--هدف`, `سواق.عين:1827-1837`, `:2006-2015` — a real defect) and refuse a descriptor the host cannot run: «`لينكس-x64` ما بيتشغّلش هنا؛ ابنيه وشغّله على `ainbox`» | |
| Roadmap M9 «من غير ترجمة شرطية» (`خريطة-الطريق.md:568-571`; `roadmap-en.md:525-528`); `خطة-لينكس.md:26-27` | refined, not reversed: still no `@لو_هدف`, still no text skipping, still binding by module — now declared in the library and checked (D-20) | |
| behaviour change to record | a *dead* user function calling `بره`/`اطبع` in a freestanding build was an error and becomes a note (R-1) | `02_اطبع_ممنوعة`/`19_بره_من_غير_نظام` call from `_start` and keep failing; golden `06` asserts the note |

---

## 6. Work items

Estimates: **measured** = this project's cadence (U3 App. B: x64 4,450 lines to corpus parity in 13 h and full parity in ~46 h; C backend 6,261 lines to a fixpoint in ~26 h; A64 assembler to first boot ~8 h) with checker work priced at 300–600 lines per measured day, below the backend rate because module resolution and the folder are denser than an encoder (J §6); **conventional** = a single developer at 3–5×. Lines are عين unless marked. Every item names the oracle that judges it (D-18) and, where the judge or the memory notes require it, the "verify the oracle first" step.

| # | Item | Anchors | Lines | Measured | Conventional | Depends | Oracle |
|---|---|---|---|---|---|---|---|
| W-1 | **`وصف_الهدف`** — new `مترجم/وصف_الهدف.عين` (عين-٠): the record, the built-in table for the seven spellings + `من_غير_نظام`/`خام` modifiers + check-only rows, `فيه_*` derivations, `وحدة_التشغيل`/`استيرادات_التشغيل`; thread it: driver knobs and fan-out, checker flags (every `ده.بدون_نظام`/`هدف_لينكس`/`هدف_x64` read), `برنامج.من_غير_نظام`, type table (`جدول_جديد(وصف)`; `حجم_المؤشر`/`محاذاة_المؤشر` and `مقاس`/`فرق` become fields), the **six** IR literals, both generators, C emitter, runtimes, writers, DWARF; lift the Linux+raw refusal into a descriptor validity rule; delete the four booleans | `سواق.عين:89-103, 388-417, 810-813, 847-853, 980-1009, 1038, 1088-1089`; `مدقق.عين:609-620, 2665-2681, 5436, 6099, 6230-6241, 12718`; `أنواع.عين:133-134, 403, 484-487`; `برنامج.عين:714`; `بناء_تمثيل.عين:788, 2234, 2243, 3127, 3189, 3447`; `مولّد.عين:481-495, 1719`; `خلفية/تشغيل_س٦٤.عين:397, 599`; `سي.عين:95`; `بيئة_التشغيل.عين:365-367`; `دوارف.عين:324` | 300–400 | 6–8 h | 2–3 d | — | the compiler's own bytes: arm64 fixpoint `عين٢ == عين٣`, x64 reproduction byte-for-byte (`ain-x64-backend.md`), `test_matches_stage0`; all corpora unchanged. Lands first as its own commit (shared with Topic 3's W-1) |
| W-2 | **Driver** — `.هدف` reader (`مفتاح = قيمة`; values per T-5; unknown key error; `اسم`/`معالج`/module paths quoted, the rest bare); `مترجم/أهداف/*.هدف` for the shipped rows; `أهداف =` in `عين.حزمة`; `--هدف <اسم|مسار>`; `عين أهداف`; help text; forward `--هدف` in `شغّل`/`اختبر` with the «ما بيتشغّلش هنا» refusal | `تحميل.عين:130-136` (locates only); `سواق.عين:199, 229-231, 322-334, 1827-1837, 2006-2015` | 250–300 | 4–5 h | 2 d | W-1 | `عين أهداف` golden; `شغّل --هدف لينكس-x64` refuses with the message; a `.هدف` with a misspelt key refused; a `.هدف` row that reproduces a built-in row builds byte-identical images |
| W-3 | **`مكتبة/هدف.عين` + `@مدمج` on `ثابت`** — parser: `=` optional under `@مدمج` (`حلل_ثابت`); checker: `افحص_الصفات` accepts `@مدمج` on `ع_ثابت` (library gate unchanged); fill by variant name at `ثابت_عنصر` through `اطوِ_احتمال`/`ث_اتحاد`; the declaration-site error for a name the two disagree on; the target flag on folded values (`اطوِ_اسم`); `==`/`≠` on `ث_اتحاد` in `اطوِ_ثنائي` | `محلل_نحوي.عين:1253-1275`; `مدقق.عين:2367, 2452-2456, 1208-1211, 4427, 4544, 4770, 4835, 5119`; `برنامج.عين:55, 67, 73` | 150–200 + 60 library | 3–4 h | 1–2 d | W-1 | `هدف/01_ثوابت_الهدف` — one golden per target, built for `arm64`, `لينكس-arm64`, `لينكس-x64`, `سي-لينكس-arm64` and **executed** on Windows, WSL and `ainbox` (no pty, `linux-x64-test-box.md`); `13_مدمج_ثابت_بره_المكتبة`; a scratch `هدف.عين` missing `أرم٦٤` fails at the declaration |
| W-4 | **Target branches** — fold the condition/scrutinee in `لو_`/`شوف_`; record the selected arm (`عيّن_حل`); `عمق_غير_مختار` counter; suppress `تحذير_ذراع_ميتة` for target constants; `اطوِ` learns `لو`/`شوف` expressions (E-7); **E-3ب**: `خصّص_دالة_عنصر` under depth queues callees (incl. generic instances) as unselected into the sweep's discard region, `دالة_برة_عنصر` records nothing; `ابن_لو`/`ابن_شوف` build one arm | `مدقق.عين:9300, 9612, 1783, 1126-1128, 4427-4600, 5434-5442, 5487, 6003-6037, 6091-6122, 6364-6367`; `بناء_تمثيل.عين:366, 2346` | 350–450 | 7–9 h | 3–4 d | W-3 | `--اطبع_التمثيل` golden: one arm, no compare (E-3); `03_الفرع_التاني_بيتفحص` (a type error in the unselected arm is an error — passes trivially today; guards a future "lazy" regression); `05_بره_في_فرع_مش_متاخد` under `--من_غير_نظام` (must **fail** today at `:5439`); `16_نداء_من_فرع_مش_متاخد` (Windows arm calls `ون.اكتب_ملف`; `لينكس-arm64` ELF has no import — must fail today at `مولّد.عين:5973`); `11_ثابت_بشوف` (E-7) |
| W-5 | **Refusals by capability, reachability, `@مش_مدعوم`, `فيه_تجميع`** — `تجميع_مضمّن` assembles only when selected and `فيه_تجميع`, else `مجمّع = غلط` on `ح_تجميع`; check-time refusal replacing the two backend messages (kept as nets); `بره` on `فيه_استيراد`, `اطبع` on `فيه_مجرى_خطأ`, `@نداء(مقاطعة)` on `فيه_مقاطعات`; `@مش_مدعوم` intrinsic (registry, new resolution kind `ح_مش_مدعوم` beside `ح_حاجز`, type `ت_أبدا`); the sweep flag turning the closed list into `unsupported-unreached` notes, replacing the `بدون_نظام و مكتبة` exemption; E-6 naked shape; `not-on-target` form and the «(الاسم)» suffix on `no-os`/`no-imports` | `مدقق.عين:193-207, 1619-1637, 1620, 5436-5442, 7050-7058, 10456-10566, 10562, 10639, 12716-12723, 6091-6122, 6099-6102`; `تعليقات.عين:106-109`; `أنواع.عين:57, 106`; `مولّد.عين:1770-1794`; `سي.عين:5165` | 300–400 | 6–8 h | 3 d | W-4 | **verify the oracle first**: `04_تجميع_في_فرع_مش_متاخد` (x64 text under `شوف الآلة` on an arm64 build) must **fail** on today's compiler — the checker assembles every `@تجميع` as A64 (`:10562`) — which proves the test sees the feature; `05_مش_مدعوم_موصولة` (error at use), `06_مش_مدعوم_مكنوسة` (note only); `02_اطبع_ممنوعة`/`19_بره_من_غير_نظام` keep failing; the 58 asm files refuse on x64/C in the new form; matchers updated at `test_x64_corpus.py:151-158`, `test_linux_corpus.py:24`, `test_c_corpus.py:361-419`; floors unchanged; `10_عارية_بفرع` |
| W-6 | **C backend** — header stubs for the descriptor's machine only; loud refusals for `@نداء(مقاطعة)`, `@قسم`, `@تصدير` | `سي.عين:803-817, 1812-1828, 3275-3277` | 60–100 | 1–2 h | 0.5–1 d | W-1 | C corpus 62/62 unchanged; a golden with `@قسم` on `سي-لينكس-arm64` refuses by name (silently dropped today — verify first); the emitted C for `سي-لينكس-x64` contains no `__aarch64__` syscall numbers |
| W-7 | **Surfaces** — parser: `@` at file level → `حلل_صفات` then `هات`/declaration dispatch, attributes on `ع_استيراد.ق٣`, `_` in `حلل_وسيط_صفة`, `=` optional for a surface `ثابت`, body-less `دالة` as a surface item (the `:5786` rule keyed on surface membership); `نسّق` prints `@على` before `هات`; checker: the binder replacing `اربط_المضيف` at `:2195` (collect surfaces, resolve selectors against the compiler's vocabulary, overlap/`_`, bind `بالمسار`), the **new** full-nominal-equality routine reporting through `غلط_توقيع_مختلف`, redirect at `خصّص_دالة_عنصر`/`ثابت_عنصر`/address-of, surface-only visibility in `حل_الاستيرادات`, M-7 in `ابن_الكون`, surface items kept out of `الدوال`, `not-on-target` at use with the «متنفّذ على:» note | `محلل_نحوي.عين:379-400, 433, 578-616, 1264`; `أدوات/نسّق.عين`; `مدقق.عين:2161-2200, 2195, 2328-2372, 2653-2684, 2686-2740, 2955-2975, 1437, 5119, 5487, 5786`; `مولّد.عين:9479-9483`; `سي.عين:3272` | 650–850 | 12–16 h | 5–7 d | W-3, W-5 | `07_سطح_ناقص`; `08_سطح_نوع_مختلف` — the **mutation test**: change one signature in a scratch copy of `نظام/لينكس.عين`, assert the error on a *Windows* build (the guarantee `filecmp` gave by bytes, now by types on the other OS); `09_بديلين_متطابقين`; `10_من_غير_بديل` (exact `not-on-target` message); `12_اسم_هدف_غلط`; `17_سمة_غلط_قبل_هات`; `22_لينكس_تحية` unchanged (direct import of an unselected alternative); `20_المكتبة_شغّالة` unchanged; `نسّق` round-trip |
| W-8 | **Per-target bodies** — `لمّ_تصريح` groups same-named `@على` declarations instead of `غلط_معرّف_مرتين`; selection and equality from W-7; `@نداء`/`@مش_بترجع` must agree, placement may differ; selected member reaches `الدوال`, others to the sweep; `@على(_)`; the two-note diagnostic | `مدقق.عين:946, 2348, 6091-6122`; `مولّد.عين:9473` | 180–250 | 4–5 h | 2 d | W-7 | `18_أجسام_بالهدف` (the three twins of §5), `19_جسم_توقيع_مختلف`, `20_مفيش_جسم_على_الهدف`, `21_جدول_متجهات_بتموضعين`; `--اطبع_التمثيل` shows one body; `Stage0StillRefuses` sees `@على` on a declaration |
| W-9 | **`--كل_الأهداف`** — first, the immutability proof (check one tree under two descriptors in sequence and compare diagnostics against fresh parses — the thing no proposal verified); then the loop in `نفّذ_افحص`: `جدول_جديد(وصف)` + `برنامج` + `مدقق` per row, `[الاسم]` prefix, coverage summary, exit status, memory reset between passes | `سواق.عين:322-334, 838-860, 974`; `سواق.عين:848` (`جدول_تعليقات` side table) | 150–250 | 3–5 h | 1–2 d | W-2, W-7 | `test_check_all_targets.py`: zero errors over `مكتبة/`, the golden corpus, the suites and `مترجم/عين.عين` on the shipped rows; the coverage summary asserted as an **exact set** («على `من_غير_نظام-arm64` كل عناصر `نظام.مضيف` الـ16 مش متاحة ومفيش غيرها»); `--كل_الأهداف` over `نواة/` with the check-only rows yields the known refusal set; `15_كل_الأهداف_عرض` — a `ثابت` literal that fits 64 and not 32 bits passes on `arm64` and fails under `ريسك٣٢-فحص` (departure 1: not a `ط٦٤ → مقاس` conversion, which is already refused everywhere) |
| W-10 | **Library migration** — §3.4, §3.5, the dedupe, the comments, `ترميز.عين`, the H-2 grep test | `مكتبة/نظام/ويندوز.عين:180-240, 322-331, 473`; `لينكس.عين:23-28, 267-271, 412`; `لينكس_arm64.عين:40-59, 73-109`; `لينكس_x64.عين`; `نص.عين:6` | ~350 moved/new | 3–4 h | 1–2 d | W-7 | Linux corpus 55/1/0 on WSL and `ainbox`; x64 and C floors; `--اطبع_المجمع` of the library's emitted code unchanged where the source did not change; the compiler's own bytes unchanged (it uses `مكتبة٠`) |
| W-11 | **Bootstrap overlay** — the five byte-identical copies; delete `اربط_المضيف`; `filecmp` grows to five; the replaced-vs-added guard | `bootstrap/تراكب_لينكس/مكتبة/نظام/`; `test_linux_selfhost.py:93-98, 115, 135`; `تحميل.عين:425-438` | ~20 + 30 py | 1 h | 0.5 d | W-10 | `test_linux_selfhost.py` (`عين٢ == عين٣ == عين٤`, ~11 s), `test_x64_selfhost.py`, the C route through `سي-لينكس-arm64` (2 s) |
| W-12 | **Tests** — new suite `مترجم/اختبارات/هدف/` (≈ 21 goldens named above, with the `// يطلع (٣٢ بت): …` tag from Topic 3 where `@حجم` is printed); `test_target_branch.py` (the executed pair test); `test_check_all_targets.py`; matcher changes; `Stage0StillRefuses` gains `@على … هات`, `@على` on a declaration, `@مدمج ثابت`, `@مش_مدعوم`; the fourth corpus column «مرفوض بعلامة» per descriptor | `test_stage1_asm.py:377-389`; `test_programs.py:72-73` | ≈ 600 py | 5–7 h | 2–3 d | throughout | the suite itself; every golden that must "fail today" is run against `e2ad8a8` once and the result recorded in the test's docstring |
| W-13 | **Spec, roadmap, glossary** (§7) | — | prose | 3–4 h | 1–2 d | all | `docs/spec-en/` mirror; `test_spec_examples`-style check that §23's samples parse |

**Totals.** ≈ 2,400–3,000 lines of عين + ≈ 600 of Python; ≈ 60–75 h measured (**6–8 days** at this project's cadence; the judge's 5–7 plus E-3ب and the equality routine priced as new code, repair 14); ≈ **22–32 conventional days**.

**Order.** W-1 → W-2 → W-3 → W-4 → W-5 → W-6 (the hobbyist half: a program can read `هدف`, branch, and be refused by name; the compiler's byte-identity is the guard, since it uses none of the new syntax) → W-7 → W-10 → W-11 (the surface half: the library runs on the new binding; the self-host fixpoint is the guard) → W-8 → W-9 → W-12 throughout → W-13. W-1 unblocks Topic 3's M11 and U3's D-b; W-7/W-10 unblock Topic 2's `معدن` and Topic 3's `نظام.معدن`; nothing here waits on a new backend.

---

## 7. Spec amendments and the roadmap decision

### 7.1 Part 2 — `٠٢-البنية-اللفظية.md` §9.5 (`:287-311`)

Attribute table, one new row:

> | `@على(هدف…)` | على سطر `هات` في وحدة سطح: «على الهدف ده الأجسام من الوحدة دي»؛ وعلى تعريف: جسم بالهدف لتعريف بنفس الاسم، واحد بس بيتاختار. الوسايط أسامي احتمالات `هدف.آلة`/`نظام_تشغيل`/`خلفية`/`طرف` أو إمكانية `فيه_…` أو اسم لوحة في نص أو `_`، وبتتجمع بـ«و» مش «أو» (الجزء ٤ §٢٣) |

Intrinsics table, one new row:

> | `@مش_مدعوم("…")` | «الحتة دي مش مدعومة على الهدف ده»: نوعها المتشعّب؛ ساكتة في فرع مش مختار، ورفض بالاسم عند كل استعمال موصول (الجزء ٤ §٢٣). النص `STRING` مش `ISTRING` |

The `@مدمج` sentence gains: «و`@مدمج` على `ثابت` من غير قيمة: المترجم بيملاها بالاسم (وحدة `هدف` بس، الجزء ٦ §٢٫٩)». Keyword count untouched (`:61-71`).

### 7.2 Part 3 — `٠٣-القواعد.md` §1 (`:5-17`) and §8 (`:254-277`)

The four productions of §2.9 replace `file`, `import`, `attr_arg`, `const_decl`; `fn_decl` gets the note «ومن غير جسم كعنصر سطح». One row in the designed-out-ambiguities table:

> | `@` في أول الملف — سمة على `هات` ولا على تعريف | الصفات بتتجمع الأول، واللي بعدها هو اللي بيقرر: `هات` ⇒ على الاستيراد (و`@على` بس مسموحة هناك)، وغير كده تعريف عادي؛ مفيش سمة على الوحدة نفسها |

### 7.3 Part 4 — `٠٤-الدلالة.md`

**New §23 «الهدف»** after §22 (`:468`; §22 stays the gender policy so its cross-references hold). Contents, in the spec's voice, Arabic first: (١) الهدف قيمة واحدة ووصفه (T-1, T-5); (٢) وحدة `هدف` والثوابت المدمجة والإمكانيات بالإيجاب (T-2..T-4), with the sentence «اسأل عن الإمكانية (`فيه_نظام`) مش عن الاسم (`النظام == …`) إلا لما الاسم هو المقصود فعلاً»; (٣) فروع الهدف (E-1..E-7) incl. E-3ب; (٤) الرفض بالاسم وقاعدة الوصول (R-1, R-2) with the boundary sentence; (٥) السطح والبدايل (M-1..M-8); (٦) الأجسام بالهدف (B-1..B-5); (٧) الاختيار (§2.6); (٨) جدول «إيه اللي بيتفحص فين» (§2.7) verbatim; (٩) الحدّ الصريح والتأجيل الثلاثي؛ (١٠) `--كل_الأهداف` (E-8); (١١) «خلفية سي هدف رابع ما بيجمّعش»: `فيه_تجميع = غلط`، والسمات التلاتة بتترفض بالاسم لحد ما يبقى ليها إخراج؛ (١٢) the headline sentence that survives from today: «مفيش ترجمة شرطية بتخطّي نص: كل بديل بيتفحص في كل بناء».

One-line pointers: **§14** (`:344`): «و`ثابت` ممكن يكون جسمه من المترجم (`@مدمج`، وحدة `هدف`) أو من بديل بالهدف (عنصر سطح، §٢٣)». **§15** (the `@تجميع` paragraph): «نص `@تجميع` بيتجمّع بمجمّع الآلة المستهدفة **لما الكود يكون مختاراً** — مش جوه فرع هدف مش متاخد ولا جوه بديل أو جسم مش مختار — والمعاملات والمخرجات و`يبوظ` بتتفحص في كل الأحوال؛ وعلى هدف مالوش مجمّع نصي `@تجميع` المختارة غلط بالاسم (`not-on-target`، §٢٣)». **§17** (`:414-418`): the `@نداء(مقاطعة)` paragraph becomes a per-target table with the rule «لما `فيه_مقاطعات` غلط بتترفض بالاسم»; the `بره` sentence: «و`بره` بتترفض بالاسم لما `فيه_استيراد` غلط (§٢٣)». **§18** (`:419-435`): «`هات` لسطح بيتحل من خلال عناصر السطح للبديل المختار (§٢٣)، والبديل المش مختار عناصره العامة ما بتدخلش نطاق الكون». **§19** (`:446`): «و`اطبع` غلط ترجمة» → «و`اطبع` غلط ترجمة لما `فيه_مجرى_خطأ` تكون غلط وكود مختار يوصل لها، وملحوظة غير كده (§٢٣)»; «`--بدون_نظام`» becomes «وصف هدف `النظام` فيه `من_غير_نظام`».

### 7.4 Part 6 — `٠٦-مجموعة-البناء-المبدئي.md` §2.9 (`:55-68`) and §3 (`:85-92`)

§2.9: «`@مدمج` ليها استعمال تاني واحد: `ثابت` من غير قيمة في `مكتبة/هدف.عين`، والمترجم بيملاها بالاسم — ولو الاسم مش موجود في النوع، أو المكتبة صرّحت اسم المترجم ما يعرفوش، البناء بيقع عند التصريح، لنفس السبب: المكتبة والمترجم ما يقدروش يختلفوا في سكات». §3 (not in عين-٠): add «و`@على`، ووحدات السطح والأجسام بالهدف، و`هات هدف`، و`@مش_مدعوم`، و`--كل_الأهداف`»; and the D-15 sentence: «والمترجم نفسه ما بيستعملش منهم حاجة: `منصة.عين` والتراكب هما طريقه لحد ما تظهر بذرة تانية».

### 7.5 Part 7 — `٠٧-المكتبة-الأساسية.md`

New **§11 «الهدف: `هدف`»** with the table of §3.1 and a "reads as" column; **§7/§8** (`:180-226`): «`نظام` و`ذاكرة` و`نظام.ملفات` بيكلّموا السطح `نظام.مضيف`، وبدايله `نظام.ويندوز` و`نظام.لينكس` (و`نظام.ماك` في M10، و`نظام.معدن` للوحات)؛ و`نظام.نواة_لينكس` سطح بالآلة»; **§8** a line for `نظام.عند_الطباعة(ف)` beside `عند_الوقف` as the way to install an output channel where `فيه_مجرى_خطأ` is false (Topic 3 owns its body).

### 7.6 Glossary — `docs/معجم-المصطلحات.md`

The rows of §2.9's last line, under «المترجم وأجزاؤه» (*target descriptor*, *native backend*) and a new heading «الهدف والبدايل» (the rest).

### 7.7 Roadmap — `docs/خريطة-الطريق.md`

M9's bullet «من غير ترجمة شرطية» (`:568-571`) becomes «ترجمة شرطية من غير تخطّي» with a pointer to D-20; `مترجم/خطة-لينكس.md:26-27` gets a dated note that the position was refined, not reversed. The decision, in the log's own form (§5 «سجل القرارات»):

> ### D-20 — الترجمة الشرطية من غير تخطّي: كل بديل بيتفحص في كل بناء، والمختار بس بيتخفّض
>
> **اتقرر (٢٠٢٦-٠٩-١٣).** السؤال كان: إزاي نفس المصدر يشتغل على ويندوز ولينكس وماك ومن غير نظام وعلى اللوحات وعلى خلفية سي، من غير `#ifdef` ولا `@لو_هدف`. والإجابة إن المترجم عنده الجواب من زمان بس مش مكتوب كقاعدة: المكتبة كلها بتتحمّل وتتفحص في كل بناء، و`نظام.مضيف` اسم بيتربط بالهدف، و`@مدمج` تصريح واحد وجسم لكل خلفية. القرار بيحوّل التلاتة لقواعد ويزوّد أقل حاجة ممكنة: (١) وصف هدف واحد (`وصف_الهدف`) بدل أربع علامات ورقم آلة `PE`، بيتقرا في كل مرحلة، وبيتبني من صف مدمج أو ملف `.هدف`؛ (٢) وحدة `هدف` ثوابتها بيملاها المترجم بنفس عقد `@مدمج`، وأسامي الإمكانيات إيجابية (`فيه_…`) عشان الهدف الجاي ما يكسرش الكود القديم (درس D)؛ (٣) سمة واحدة `@على(…)` — على سطر `هات` في وحدة سطح، وعلى تعريف كجسم بالهدف — والمدقق بيقارن كل بديل بالسطح **بالنوع بالحرف** في كل بناء؛ (٤) `لو`/`شوف` على ثابت من `هدف` بيتفحص فرعيه وبيتخفّض المختار؛ (٥) `@مش_مدعوم("…")` للرفض بالاسم عند الاستعمال؛ (٦) `--كل_الأهداف` بتعيد الفحص تحت كل وصف عشان قواعد العرض ونص التجميع. ومفيش كلمة محجوزة جديدة.
>
> **القاعدة:** كل بديل — فرع `لو` ثابت مش متاخد، أو بديل سطح مش مختار، أو جسم بالهدف مش مختار — بيتحلل ويتفحص أسماءً وأنواعاً في كل بناء تحت وصف الهدف الحالي، والمختار بس هو اللي بيتجمّع ويتخفّض، والرفض بالاسم (`بره`، `اطبع`، `@تجميع`، `@نداء(مقاطعة)`، `@مش_مدعوم`، عنصر من غير بديل) بيبقى غلط لما كود مختار **يوصل** له وملحوظة غير كده. تلات فحوص بس بتتأجل في الكود المش مختار لأنها بتاعة الهدف: تجميع نص `@تجميع`، ورفض `بره`، ورفض `اطبع`؛ و`--كل_الأهداف` بتشغّلهم تحت كل وصف.
>
> **خلفية سي هدف رابع ما بيجمّعش:** `فيه_تجميع` غلط عليها (وعلى `x64` لحد ما يبقى ليه مجمّع نصي)، والرفض بالاسم بمكانه وتصليحه؛ والتلات سمات اللي كانت بتتاكل في سكات (`@نداء(مقاطعة)`، `@قسم`، `@تصدير`) بقت رفض.
>
> **البدايل اللي اتشافت واترفضت:** تخطّي النص (`#if`، `when` بتاعة Nim، `cfg` بتاعة Rust، `#if` بتاعة Swift) — الفرع التاني ما بيتفحصش، والغلط الإملائي في الشرط بيخفي كود في سكات (Rust احتاج `--check-cfg` سنة ٢٠٢٤)، والكود اللي محدش بيبنيه بيبوظ في سكات (Zig #2529). وسمات على أسامي الملفات (`+linux`، Go وHare) — بتلزق لاتيني بعربي، والملف المستبعد مش مرئي للمدقق ولا للمحرر، والغلط في الوسم بيسقّط الملف في سكات. وجدول ربط في `عين.حزمة` بس — الجدول مكانه جنب التصريحات اللي بيحكمها، والمكتبة مالهاش `عين.حزمة` أصلاً. وسمة على رأس الملف (`@سطح`/`@تنفيذ`/`@عقد`/`@بتطبّق`) — القواعد مفيهاش سمة على وحدة، وفي ملف من غير `هات` مش هتتفرق عن سمة تعريف؛ و`@يطبّق(سطح، حقل: قيمة)` — مفيش وسيط `اسم: قيمة`. و`@خطأ_ترجمة` — بيسمّي الأثر وبيطلع في وقت غلط؛ «مش مدعوم هنا» معناها مفيش جسم، والرفض بيطلع بالاسم عند الاستعمال. وجبر الاختيار (`مش`/`أو`) — بيرجّع متاهة `#ifdef`؛ الشرط المركّب بيتكتب كجسمين. و`لو` على مستوى الملف — التصريحات اللي بتفرق بالهدف مكانها سطح أو أجسام بالهدف. وإجبار التجميع في أجسام منفصلة بدل فروع (R6 §4.3) — شكل تاني يتعلّم من غير مكسب، طالما الفرع غير المختار ما بيوصلش لأي خلفية والنص بيتفحص تحت وصفه بـ`--كل_الأهداف`. والفحص الكسول — «غلطة في مسار نادر قعدت أسابيع».
>
> **الحدّ الصريح:** فحص جسم تحت وصف هدف تاني بيمسك الأسامي والأنواع والعدد وحدود الصفات، ومش بيمسك قواعد العرض (٣٢ مقابل ٦٤). ده مقبول لأن `--كل_الأهداف` بتفحص كل جسم تحت وصفه هو، ومفيش وصف ٣٢ بت بيتبني النهارده.
>
> **`--تراكب` بيفضل** على طريق الإقلاع بس (D-15)، والتراكب بيشيل نسخ مطابقة بالبايت من السطح وبدايله؛ و`مكتبة٠` ما تتلمسش (D-13).
>
> **الحَكَم:** `مترجم/اختبارات/هدف/` (المدقق)، وبرنامج واحد بيطبع `هدف.النظام` بيتبني لويندوز ولينكس وسي ويتشغّل على التلاتة (ويندوز، WSL، `ainbox`)، وتغيير توقيع في نسخة من `نظام/لينكس.عين` بيقع على بناء **ويندوز**، والمدوّنتين بنفس أرقامهم (٥٥/١/٠ على لينكس، وأرضية x64 وسي زي ما هي) ورفضهم بالشكل الجديد، ونقطة ثبات المترجم زي ما هي على ويندوز ولينكس ومن سي.
>
> **اللي بيغيّر القرار ده:** لو `--كل_الأهداف` مع أول وصف ٣٢ بت طلّع إن الفحص تحت العرض الغلط بيطلّع أغلاط كدّابة كتير — ساعتها يتضاف تأجيل رابع (فيض القيم الحرفية في `مقاس`/`فرق` في الكود المش مختار) بدليل مقاس، مش قبل كده. ولو طلع إن الفحص تحت وصف واحد بيفوّت صنف أغلاط غير قواعد العرض ونص التجميع (يعني `--كل_الأهداف` مش كفاية) — ساعتها الفحص لكل بديل تحت وصفه يدخل البناء العادي (R6 §4.2 خيار ب). ولو لقينا حالة محتاجة اختيار بـ`أو`، تتكتب كجسمين مش كشرط مركّب. ولو بذرة تانية ظهرت وD-15 اتفكّت، `منصة.عين` تتحوّل لسطح والتراكب يتشال.

Open items (numbers assigned at merge with Topic 3's O-list):

> **O-أ — `منصة.عين` والتراكب.** المترجم نفسه بيفضل على `--تراكب` لحد ما D-15 تتفتح؛ ساعتها `منصة.عين` تبقى سطح بـ`منصة/ويندوز.عين` و`منصة/لينكس.عين` و`منصة/ماك.عين`، و`تراكب_*/حزمة/` يتشال. يتقرر مع البذرة التانية.
>
> **O-ب — جدول المتجهات على كورتكس-M/RV32:** جسم `@على(أرم٣٢)` صريح في حزمة اللوحة (زي جدول `.vect` النهارده) ولا جدول متولّد من `متجهات` في الوصف ومعالجات بتتربط بالاسم (`@متجه("…")`، الموضوع ٣). الرأي: الجسم الصريح الأول لأنه ما بيحتاجش أي تركيب جديد؛ يتقرر عند أول إقلاع على `lm3s6965evb`.
>
> **O-ج — تحذير `layer-leak` في المدقق:** النهارده اختبار بايثون بيمنع استيراد وحدة نظام بعينها أو كتلة `بره` بره `نظام/` و`منصة/` وحزم اللوحات؛ يتحوّل لقاعدة في المدقق لما يبقى فيه حزم خارجية (M10-ب).

---

## 8. Milestone proposal

**Name.** «الهدف قيمة واحدة» — proposed number **M10-ج** (Topic 3 already names `M10-أ` the selector split and `M10-ب` passes/build system/package manager; this milestone is independent of both and must precede M11 «٣٢ بت عن طريق سي», which consumes W-1, W-2 and W-9; the owner may renumber — Q4).

**Scope.** W-1..W-13 above: the descriptor, `هدف`, target branches, refusals by capability with reachability, `@مش_مدعوم`, surfaces and per-target bodies, `--كل_الأهداف`, the library migration, the overlay, the tests, the spec and D-20. Excluded on purpose: 32-bit backends and writers (M11–M14), `نظام.معدن` and the hook module (Topic 3, M11), `معدن`'s primitives (Topic 2), `منصة.عين` as a surface (O-أ), the `layer-leak` checker rule (O-ج), per-target dependency sections in `عين.حزمة` (M10-ب), `@متاح` (reserved), opaque surface types and `حط` surface items (year two).

**Two landings inside one milestone.** (1) *Hobbyist half* — W-1..W-6: after it a program reads `هدف`, branches on it, is refused by name with a location, and the compiler's own bytes are unchanged. (2) *Surface half* — W-7..W-11: after it `نظام.مضيف` is a checked surface, `اربط_المضيف` is gone, the overlay carries the surfaces, and every self-host fixpoint holds. W-12 runs throughout; W-13 closes.

**Dependencies.** None on new backends or hardware. Downstream: Topic 3's M11 (descriptor, `.هدف`, `--كل_الأهداف`, `فيه_*` gates), Topic 2's `معدن` (surface binding, `أكبر_ذرّية`/`الأنوية`), macOS M10 (the row, `وحدة_التشغيل`, `@على(ماك)`).

**Effort.** ≈ 60–75 h measured (6–8 days at this project's cadence); ≈ 22–32 conventional days.

**Acceptance (all judged by things that already exist or are listed in W-12).** (1) arm64 fixpoint and x64 byte-for-byte reproduction unchanged after W-1 and after W-10; (2) `01_ثوابت_الهدف` prints its own target on Windows, WSL and `ainbox`; (3) `04_تجميع_في_فرع_مش_متاخد` fails at `e2ad8a8` and passes after W-5; (4) the surface mutation test fails a Windows build; (5) Linux corpus 55/1/0 on both kernels, x64/C floors unchanged, refusals matched by form; (6) `test_linux_selfhost.py` through the overlay and the C route; (7) `--كل_الأهداف` over `مكتبة/`, the corpus, the suites, `مترجم/عين.عين` and `نواة/` with the coverage summary equal to the expected set; (8) the `ماك-arm64` check-only row type-checks a first `نظام/ماك.عين` here before 2026-09-22; (9) `Stage0StillRefuses` refuses every new form.

---

## 9. Questions for the owner

1. **The selector's spelling: `@على(…)`.** Recommendation: adopt (J §7; parseable per `رموز.عين:47`; gender-neutral; the everyday preposition). The one ear-test to run aloud is `@على(أرم٦٤)` directly above `على مسؤوليتي دالة …`. If it grates, the fallback is `@هدف(…)` on declarations *and* imports with the import reading («هدف: أرم٦٤ — هات …») accepted as a label rather than a sentence — a worse trade, in this document's view.

2. **Dead code and refusals (R-1).** A dead user function calling `اطبع` in a freestanding build was an error and becomes a note. Recommendation: adopt R-1 with the boundary written in §23 and the golden `06`; it is the only rule under which a library can ship a `@مش_مدعوم` arm without breaking every program that never calls it, and reached code keeps failing exactly as today. The alternative (eager in the root package, lazy in the library) makes a board package behave differently from the library it imitates.

3. **Bootstrap: delete `اربط_المضيف` (overlay carries the surfaces) vs keep it as a tested fallback.** Recommendation: delete (M-8). The loader already adds overlay-only files (`تحميل.عين:425-438`), stage 0 never reads the overlay, `مكتبة٠` never binds `نظام.مضيف`, and one binding path is the whole point. The judge preferred this too (§10.9); the cost is `filecmp` on five files instead of three.

4. **Milestone number and the two landings.** Recommendation: one milestone «الهدف قيمة واحدة» numbered `M10-ج` before M11, landed in two commits series with their own guards (§8). If the owner prefers a smaller first step, W-1..W-6 alone is a complete, useful milestone (a program reads `هدف` and is refused by name) and W-7..W-11 can follow after macOS.

5. **Scope cut: `layer-leak` as a Python test now, checker rule later (O-ج).** Recommendation: the test. There is one hit today (`نص.عين:6`), a checker warning has no user until external packages exist, and the judge asked for the rule to be narrowed anyway (repair 6).

6. **`فيه_نظام` compiler-filled rather than derived, and `فيه_لوحة`/`فيه_مقاطعات` added** (departure 2). Recommendation: adopt — the selector vocabulary must be the compiler's so the overlay binds without `هدف.عين`, and `@على(فيه_لوحة) هات نظام.معدن` is the line Topic 3's board binding needs. If the owner wants the smallest constant set, `فيه_مقاطعات` can wait for wasm32 (M12) with no change to any user.

---

## 10. Risks

- **Assembler text in unselected arms is unchecked in a single-target build** (E-4). Accepted: it would be unchecked in a separate body too; `--كل_الأهداف` in the suite is the mitigation; an x64 arm stays unchecked everywhere until an x64 text assembler exists — said in the docs, not discovered.
- **Checking under the wrong width.** Stated in §2.7 and D-20; no 32-bit descriptor builds today, so the first data point arrives with Topic 3's M11 and the fourth deferral is decided then, on evidence.
- **E-3ب is new plumbing in the specialisation queue.** The dedupe key in `خصّص` gains a flag; a function first queued as unselected and later reached must be re-queued as reached, or a real callee goes missing from `الدوال` (the failure mode `ain-kernel-blockers.md` records is silent absence). Guarded by `16_نداء_من_فرع_مش_متاخد` and by a golden whose function is called from both an unselected and a selected arm.
- **The equality routine is new code, not a reuse** (repair 14). Nominal equality means a surface cannot use `أي` or generics loosely — that is the intent (R6 §5), but it must be documented so a library author does not fight it.
- **Tree immutability under `--كل_الأهداف`.** If checking mutates the tree (beyond the side table), the N-pass design needs a re-parse per pass — cheap (the parser is fast), but the work item's first step exists to find out before the loop is written.
- **Reachability-scoped refusals** change one behaviour for dead user code (§5); the note is visible in `افحص`; the golden holds it.
- **Two mechanisms for one job during the bootstrap era** (`--تراكب` for the compiler, surfaces for the library). Bounded by the replaced-vs-added guard and by O-أ; the day D-15 reopens, one goes.
- **Exhaustive `شوف` over `آلة` in user code breaks on a new machine.** Intended (D's lesson); the library is told to branch on capabilities so it does not.
- **Name collisions.** `هات من هدف { … }` next to `هات نظام.ويندوز` collides only if the shorthand constants existed — they do not (repair 3); `النظام`/`الآلة` with the article are unusual identifiers and chosen for that reason.
- **Harness matchers.** Every refusal now has one form; a matcher that keeps looking for `"x64:"` scores a refusal as a crash. W-12 changes all three matchers in the same commit as W-5.
- **Cross-topic drift.** Topic 3's synthesis calls the internal record `هدف` in prose; the module is `وصف_الهدف` and the field `خيارات.الهدف` — the merge must use one spelling in code (`وصف_الهدف`) and may keep «الهدف» in prose.
