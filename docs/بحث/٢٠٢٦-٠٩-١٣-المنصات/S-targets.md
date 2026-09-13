# S — Target breadth: boards, microcontrollers, wasm32, and the neighbours (final design)

*Synthesis for Topic 3, 2026-09-13. Spine: `D-targets-embedded.md` (the judge's winner, `J-targets-1.md`). Grafted: the ergonomic proposal's `خفض_العرض`, the early LMA≠VMA witness, `احرق` and its transcript, the Arabic trait names, the `.imgdef` observation, the three-layer descriptor chain; the minimal proposal's `نظام.معدن`, the channel-carrying hook, the endianness rule, D-24 as a policy, the `M10-أ`/`M10-ب` split, the `مفيش` heap default, the cost-table form. Every must-fix in J §9 is repaired below and marked «repair n». Tree read today at `93b8b3b` (three site-only commits after `e2ad8a8`; every `file:line` below was re-opened at HEAD). Nothing in the repository was modified. Names follow U2 §4.2; Arabic normative text is given for every spec clause (D-10).*

*Where this document departs from the judge it says so under the heading «Departure from J».*

---

## 1. Decision summary (one page)

**What a target is.** One record, `هدف` (Topic 1's descriptor), replaces the PE machine id plus three booleans (`سواق.عين:89-103`, `مدقق.عين:609-620`). It carries the machine, OS kind, backend kind, format, pointer width, `ط٦٤` alignment, endianness, capabilities (`فيه_قسمة`, `فيه_عشري`, `فيه_عشري٦٤`, `أكبر_ذرّية`, `الأنوية`), the atomics *strategy* `ذرّيات` (Topic 2), a board name and processor name, and — for boards — memory regions, stack, heap, vector list, image prefix, output formats, output device, emulator, flasher, trap policy. `مقاس`/`فرق` (`أنواع.عين:484-487`), `حجم_المؤشر`/`محاذاة_المؤشر` (`:133-134`), the **six** IR word literals (`بناء_تمثيل.عين:788, 2234, 2243, 3127, 3189, 3447` — repair 7), DWARF (`دوارف.عين:115, 284, 294, 324`), the C backend's 26 word-size sites and the writers read it. Cross-compilation is the only mode.

**Three tiers, one rule.** `مدعوم` (supported) = عين's own backend **and** an independent oracle in CI **and** `عين ابني` produces the image with no C compiler installed (O-1). `بيوصل من سي` (reachable through C) = `--بالسي` emits `X.c` (+ `X.ld` on a board) and stops; the user's GCC/clang finishes; this tier is the ramp and the third witness and never makes a target supported. `بره النطاق` (out of scope) = refused with the reason in the diagnostic. D-16's «مفيش معنى لتوليد C لنواة على المعدن» (`خريطة-الطريق.md:780-781`) was said of the project's own OS and does not bind hobbyist boards; D-16's own sentence that cross-compilation «بتحتاج خلفية أصلية للهدف خلاص» (`:766-768`) is why the C route may *precede* a native backend.

| Candidate | Tier | Route | First oracle (verified on this laptop, U3 App. A) | Milestone |
|---|---|---|---|---|
| Windows/Linux arm64, x64 | مدعوم (today) | native | corpora, `ainbox`, WSL | — |
| Linux arm64/x64 **with `.so`** (ROS 2, Pi 5 GPIO, CUDA/rknn C APIs) | مدعوم | dynamic ELF exec / `.so` / `.o` / header emitter+importer | ld.so under WSL + `ainbox`; clang SysV harness; `readelf -d` | M13 |
| wasm32 (WASI p1; browser/Extism via `--من_غير_نظام`) | مدعوم | C route in M11 (first 32-bit oracle), native from `ت_عالي` in M12 | node 24, `WebAssembly.validate`, `llvm-objdump`, wasm2c+clang; wasmtime (winget) | M11 → M12 |
| Cortex-M3/M4(F)/M7/M33 (STM32, nRF52/53/54, SAMD51, RA4M1, i.MX RT, RP2350-Arm) | مدعوم | C route in M11, native Thumb-2 in `M14-ب` | QEMU `lm3s6965evb`/`mps2-an385/386/505`/`netduinoplus2` + semihosting exit; capstone MCLASS, `llvm-objdump`, WSL `objdump`; clang `thumbv7m` ABI harness; Pico 2, Nucleo-F401RE | M11 → M14-ب |
| Cortex-M0/M0+ (RP2040, SAMD21, STM32G0/C0/L0, MSPM0, CC2340) | مدعوم | v6-M increment | QEMU `mps2-an385 -cpu cortex-m0` (`SYS_EXIT`, U3 A.5), `microbit`; Pico | M14-ج |
| RV32IMC/IMAC/IMAFC/EC (RP2350-Hazard3, radio-less ESP32-C/H/P, CH32V, GD32VF, FE310) | مدعوم | C route (gcc) in M11, native in `M14-أ` | QEMU `virt`/`sifive_e`; capstone RV32C, `riscv32-esp-elf-objdump`; gcc ilp32 harness; Pico 2 Hazard3 | M11 → M14-أ |
| Any radio-bearing ESP32; Xtensa ESP32/S2/S3/8266 | بيوصل من سي | C route as an ESP-IDF component; later `.o` into ESP-IDF's link (RV32 only) | Espressif QEMU fork; esptool 5.3.0 (present); a DevKitM | M11 (C), M14-أ (`.o`) |
| Zephyr / nRF Connect / pico-sdk / micro-ROS static libs | بيوصل من سي | `.o` or C component | the vendor build + board | M13 (`.o` arm64/x64), M14 (Thumb/RV32 `.o`) |
| armv7 Linux, RV64 Linux | بيوصل من سي | C route on request | needs a 32-bit Linux guest (U3 §2.6) | on request |
| AVR, MSP430, PIC 8/16-bit, dsPIC | بره النطاق | — | — | D-21 |
| JVM, .NET | never targets; consumers | `.so`/`.dll` + emitted header → `jextract`, `ClangSharp`, `ctypes`, `koffi` | — | D-23 |

**Order of work, each step judged on this laptop before the next starts.** M11 «٣٢ بت عن طريق سي» (descriptor + 32-bit model + C-route flavours + hook + board descriptor v0 + harnesses; UF2/HEX tail) → M12 «واسم٣٢» (native wasm32 from `ت_عالي`, self-compile fixpoint) → M13 «الجيران» (dynamic ELF, `.so`, `.o`, SysV, `عين صدّر`, `عين اربط`, `عتاد.لينكس`, RT thread extension) → `M10-أ` (selector split D-a, SSA, linear scan, with three written constraints) → M14 «على اللوحة» in three judged steps: `14-أ` RV32 native + Pico 2 Hazard3, `14-ب` Thumb-2 v7-M/v8-M + Pico 2 Arm + Nucleo, `14-ج` v6-M + Pico. `M10-ب` (passes, build system, package manager) may interleave anywhere after M12.

**Where M10 lands.** Before any native register-machine 32-bit backend and after everything else here. On today's "one 64-bit scalar per register" model the pair tax is 2,000–2,800 lines per selector (U3 §2.1–2.2); after `M10-أ` it is one legalisation pass (`خفض_العرض`, ergonomic's W-K) plus allocator constraints, written once and shared by Thumb-2 and RV32. Boards do not wait on M10: M11 runs the corpus on QEMU and a blinky on a Pico 2 through the C route.

**The four rules that keep the tiers honest.** R-T1 no C compiler on tier 1, ever (O-1). R-T2 no target without a witness on the desk before its first line (D-18 restated as D-27). R-T3 the compiler is the linker on tier 1; a foreign linker enters only through `.o`. R-T4 `مقاس ≥ ٣٢` is permanent (`٠٤-الدلالة.md:93`) and `الطرف` is `صغير` — AVR/MSP430/PIC and big-endian are refused by descriptor load.

**Departure from J (summary; details at the point).** (1) The reopening clause of D-26 in the winner («لوحة في الإيد قبل ما 13-أ تبدأ — ساعتها Thumb-2 الأول») would fire on day one, because the Pico 2 is bought in M11 and serves both ISAs; the clause is replaced (§7.2 D-26). (2) `معدن`'s bare-metal primitives (`نام_لحد_مقاطعة`, `امنع_المقاطعات`, `استرجع_المقاطعات`) are `@مدمج`, not per-arch `@تجميع` bodies — the `نداء_نظام` precedent (`مكتبة/نظام/لينكس_arm64.عين:24-30`) — so the M11 acceptance program passes on the C route without asm pass-through (this is a requirement on Topic 2, stated in §2.5). (3) M11 carries a one-day UF2/HEX tail so the first عين program reaches a Pico 2 in M11 (through lld's ELF32), and the writers are judged by `picotool` two milestones before the native ELF32 writer exists. (4) M14 is split into three judged steps with their own acceptance so "each step judged before the next" holds inside the largest milestone. (5) The micro-ROS-on-Pico-2 acceptance moves from M13 to `14-ب` (it needs Thumb `.o` relocations). Everything else in J §6, §8, §9, §10 is adopted as written.

---

## 2. The design (final)

### 2.1 The target record and what reads it

Topic 1 owns `مكتبة/هدف.عين` and the `.هدف` file format (`مفتاح = قيمة` like `مترجم/عين.حزمة`; shipped rows in `مترجم/أهداف/`; `عين أهداف` lists them). This topic requires the following on the internal record `خيارات.الهدف` and, where marked ⟶, in the source-visible `هدف` module. Vocabulary is Topic 1's (J §4, repair 4): `آلة { أرم٦٤ س٦٤ أرم٣٢ ريسك٣٢ واسم٣٢ }`, `نظام_تشغيل { ويندوز لينكس ماك من_غير_نظام }`, `خلفية { أصلية سي }`, `طرف { صغير كبير }`, capabilities spelled `فيه_…`.

| Field | Values (this topic's additions in bold) | Read by |
|---|---|---|
| `الآلة` ⟶ | `أرم٦٤ س٦٤ **أرم٣٢ ريسك٣٢ واسم٣٢**` (Thumb/M-profile is a CPU detail in `المعالج`) | writers' machine id, selector choice, `@تجميع` assembler choice, `نداء_نظام` body |
| `المعالج` ⟶ (`نص`) | `"cortex-m0plus" "cortex-m3" "cortex-m4" "cortex-m4f" "cortex-m7" "cortex-m33" "rv32imc" "rv32imac" "rv32imafc" "rv32ec" "wasm32"` — Latin inside the string, as architecture names are (`معجم-المصطلحات.md:7`) | capabilities are derived from it by the descriptor loader |
| `النظام` ⟶ | `ويندوز لينكس ماك من_غير_نظام` (a board implies `من_غير_نظام`) | `اربط_المضيف`, entry stub, runtime flavour |
| `الخلفية` ⟶ | `أصلية سي` (`--بالسي` sets `سي`) | driver fork after the checker (`سواق.عين:888-911`) |
| `الصيغة` (not source-visible) | `بي_إي إلف **إلف٣٢ خام هيكس يوإف٢ مشترك كائن واسم** سي` — compiler-internal names; the CLI spells the Latin format names (`--صيغة uf2`) as it spells `--هدف x64` | writer choice (`سواق.عين:980-1009`) |
| `عرض_المؤشر` ⟶ / `محاذاة_المؤشر` | 8/8; **4/4** on `أرم٣٢ ريسك٣٢ واسم٣٢` | `أنواع.عين:133-134` become fields; `صحيح_جاهز("مقاس"، عرض)` at `:486-487` |
| `محاذاة_ط٦٤` | 8 everywhere in year one (AAPCS32, ilp32 and wasm32 all keep 8) | `احسب_الترتيب` |
| `الطرف` ⟶ | must be `صغير`; a descriptor saying `كبير` is refused at load (R-B4) | nothing else, by construction |
| `فيه_قسمة` ⟶ | `غلط` on `cortex-m0plus`, `rv32ec`; else `صح` | selector: `sdiv/udiv` vs helper call |
| `فيه_عشري` / `فيه_عشري٦٤` ⟶ | per `المعالج`: `m4f`/`m33`: 32 only; `m7`: both possible; `rv32imafc`: 32; `m0plus`/`m3`/`imc`/`imac`/`ec`: none; wasm32: both | selector: instruction vs `عشري_برمجي` call; lint `عشري-٦٤-برمجي` |
| `أكبر_ذرّية` ⟶, `الأنوية` ⟶ | bytes (`٠` = none), core count | the default of `ذرّيات`; Topic 2's lowering |
| `ذرّيات` (Topic 2) | `عتاد مقاطعات قفل_عتاد` — default `عتاد` when `أكبر_ذرّية ≥ ٤`; `مقاطعات` when `أكبر_ذرّية == ٠` and `الأنوية == ١`; `قفل_عتاد` when `أكبر_ذرّية == ٠` and `الأنوية > ١` **and** the descriptor names the lock (`قفل_عتاد = "sio 0"`), else refused at load | Topic 2's intrinsic lowering; **global to the binary** |
| `أصغر_تعليمة` | 4 arm64, 1 x64, **2 Thumb, 4 RV32 (2 once C-extension emission exists)** | `دوارف.عين:115` |
| `اللوحة` ⟶ (`نص`) | `""` or the descriptor's `اسم` (`"pico2"`) | `هدف.اللوحة`; `احرق`/`شغّل` loader choice; the `لوحة` module binding |
| board-only keys | `أصل فلاش رام إزاحة_الفلاش مكدس كومة متجهات مقدمة_الصورة صيغة جهاز_الخرج محاكي حارق عند_الفخ ليد وحدة` (§2.3) | driver, placement engine, startup generator, writers, `احرق` |

Rule **T-1**: the record is computed once per compilation from `--هدف`/`--لوحة` (+ `--بالسي`, `--صيغة`) and never mutated. Rule **T-2**: the host's `مقاس` never leaks into the target's tables. Rule **T-3**: `--لوحة X` *selects* `X.هدف` (shipped or a path) and forbids a second `--هدف`; `--بالسي` composes with either (repair 15).

### 2.2 The 32-bit machine model — checker rules

- **C-1** `مقاس`/`فرق` are registered at `عرض_المؤشر × ٨` bits; `نص` and slices are `٢ × عرض_المؤشر` bytes (`أنواع.عين:1064-1068` unchanged in form), so `@حجم(نص)` is 8 on 32-bit targets, which `٠٤-الدلالة.md:93` already permits.
- **C-2** Widening stops at 32 bits into `مقاس`/`فرق` on every target (already the rule at `:93`); code that compiles on arm64 compiles on a Cortex-M with no new diagnostic class.
- **C-3** Constant folding of `مقاس` arithmetic folds at the target width; a `ثابت` that fits 64 but not 32 bits is «الثابت أكبر من `مقاس` على `cortex-m3`», reported under `--كل_الأهداف` (Topic 1) from any host.
- **C-4** `@تجميع` operands must be **word-sized** or pointers: `نوع_معامل_تجميع` (`مدقق.عين:10761-10766`) reads the descriptor; on `أرم٣٢`/`ريسك٣٢` that is `ص٣٢/ط٣٢/مقاس/فرق/*ت`, and `ص٦٤`/`ط٦٤` are refused there (pair semantics are undefined). The message at `:10746` changes from «غير الأنواع اللي ٦٤ بت» to «غير أنواع الكلمة».
- **C-5** Integer literals default to `ص٦٤`, float literals to `ع٦٤` (`٠٢`), unchanged. On a target without `فيه_عشري٦٤`, an untyped float literal that lands in `ع٦٤` gets lint `عشري-٦٤-برمجي`: «`١٫٥` بتبقى `ع٦٤` بالبرمجة على `cortex-m4f` — اكتب `١٫٥ع٣٢`». The language rule is global; the lint is per target (R5 §14 Q3, option "lint"; O-8 keeps the descriptor-driven default open).
- **C-6** Freestanding gates read capabilities, not the flag (Topic 1's T-3): `بره` is refused when the image has no import mechanism (`مدقق.عين:5436-5442`; dynamic ELF and wasm32 *have* one); `اطبع` is refused when the target has **no output device** — a descriptor naming `جهاز_الخرج`, or a program that installs `نظام.عند_الطباعة`, *has* one (`مدقق.عين:12716-12723`; `٠٤ §19` keeps its sentence, the descriptor is how the device is named).
- **C-7** `@نداء(مقاطعة)` keeps "no parameters, no return" (`مدقق.عين:7050-7058`) on every target; what the backend emits is per target (§2.4). On `واسم٣٢` it is refused by name: «واسم٣٢: مفيش مقاطعات».
- **C-8** A call that resolves to a helper the target cannot supply is refused **at the call site, by name** (R6 §4.3 rule 3), e.g. `@ذرّي_بدّل_لو` on a 64-bit value under `ذرّيات = عتاد` on any 32-bit target: «ذرّيات ٦٤ بت مش موجودة على `cortex-m33` — الاستراتيجية `مقاطعات` بتعملها». Silent no-ops are the project's recorded failure mode (`ain-kernel-blockers.md`).
- **C-9** A descriptor with `عرض_المؤشر < ٤` or `الطرف == كبير` is refused when loaded, citing `٠٤ §1.1` and D-21.

### 2.3 Boards: descriptor chain, placement, startup, output, heap

A **board** is a `.هدف` descriptor with memory regions (J §6: one file kind, one loader, one listing verb). Descriptors chain by `أصل`: board → chip → core (TinyGo's `inherits`, R3 §4.6; ergonomic's three layers). Shipped chain files live in `مترجم/أهداف/` beside `لينكس-x64.هدف`; a package may add its own. `عين.حزمة` may name a default: `لوحة = "pico2"` (the descriptor itself stays shared data, never copied into the package). Canonical board/chip/core names are the vendor's Latin spellings inside strings (`اسم = "pico2"`, `معالج = "cortex-m33"`) so that QEMU, `picotool`, `probe-rs` and the diagnostics agree on one spelling; Arabic aliases are accepted on the CLI the way `أرم٦٤` is today (`سواق.عين:388-417`).

- **B-1 Regions.** `فلاش = "0x10000000 4M"` and `رام = "0x20000000 520K"`; more regions by name (`رام_سريعة` for TCM/CCM); `إزاحة_الفلاش` for bootloader-reserved space (SAMD21 `0x2000`, nRF52840+S140 `0x27000`, R5 §2); overflow is a compile error naming the region and the excess: «`رام` مش كفاية بـ١٬٢٤٨ بايت: `.data` ٦ك + `.bss` ٢ك + مكدس ٨ك > ١٦ك».
- **B-2 Placement (the compiler owns it; new `تخطيط_لوحة.عين`, outside the PE `اربط` whose 64 KiB base rule refuses flash at 0, `ملف_تنفيذي.عين:1011`).** `[مقدمة_الصورة] → .vectors → .text → .rodata → .data (LMA in flash after .rodata; VMA in RAM) → .bss (NOBITS) → كومة → مكدس`. Alignment 4 for data, 8 for the stack, table alignment `max(128, next pow2 ≥ 4×(16+IRQs))`. `@قسم("…")` on user items still places them; reserved board names respect the 8-byte rule (`٠٤-الدلالة.md:414`): `.vectors .boot2 .imgdef .ramfunc .noinit` (`.image_def` would not fit — ergonomic's observation). Compiler-defined symbols: `__ain_data_load __ain_data_start __ain_data_end __ain_bss_start __ain_bss_end __ain_stack_top __ain_heap_start __ain_heap_end`. `p_paddr` carries the LMA (`ملف_إلف.عين:939-940` writes it equal to `p_vaddr` today). The same engine emits `X.ld` (`MEMORY` + the same order and symbols) on the C route in M11 and feeds the native ELF32/`.bin`/HEX/UF2 writers in M14; its first native witness is the arm64 `virt` kernel with `.data` placed VMA≠LMA and copied in A64 — before any Thumb instruction exists (J §8 item 2).
- **B-3 Stack policy.** Default **bottom of RAM** (TinyGo/flip-link: overflow faults instead of eating `.bss`); `مكدس = "8K آخر"` moves it to the top for boards whose SoftDevice expects that (O-9). Default size 8 KiB on Cortex-M/RV32I, 2 KiB on `rv32ec`. MSP only in year one.
- **B-4 Heap (repair 9).** `كومة = "64K"` reserves a static arena in `.bss` between `__ain_heap_start/end`, from which `نظام.معدن.مضيف_احجز` serves pages; the default is **0**, and `مضيف_احجز` then returns `مفيش` — «كل مخصص لازم يبقى ساحة فوق منطقة من الواصف». No hidden allocation: the number is in the descriptor and in the `احرق` image line.
- **B-5 Startup (compiler-generated, never user-written).** Cortex-M: word 0 = `__ain_stack_top`, word 1 = `__ain_reset|1`, then exceptions and IRQs; `__ain_reset` copies `.data`, zeroes `.bss`, writes `VTOR` when the table is not at 0, sets `CPACR` when `فيه_عشري`, calls `ابدأ`, and on return calls `__ain_exit` (semihosting `SYS_EXIT_EXTENDED(كود)` if a debugger is attached, else `wfi` loop). RV32: `_start` sets `sp`/`gp`, copies/zeroes, writes `mtvec` (vectored when the profile says so, else a direct-mode dispatcher on `mcause`), calls `ابدأ`. `نواة/`'s hand-written `_start` (`نواة/بداية.عين:27-54`) stays legal: an exported `@تصدير @اسم("_start") @بدون_مقدمة` overrides the generated reset.
- **B-6 Vector binding.** `@متجه("اسم")` on a function that also carries `@نداء(مقاطعة)` binds it to the named slot of the descriptor's vector list (`متجهات = "RP2350.svd"` or a count). It does **not** imply `@نداء(مقاطعة)`: the precedent (`@بدون_مقدمة` *requires* `@تجميع`, `٠٤-الدلالة.md:415`) is a constraint with a message — «`@متجه` عايزة `@نداء(مقاطعة)` على نفس الدالة» (J §6). Unknown name → error listing the known names; duplicate → error; `@متجه` on a target with no vector list → «مفيش جدول متجهات على ويندوز»; unbound slots → `__ain_default_handler` (prints the vector number through the output hook, then traps). `Reset` is never bindable; `HardFault`/`NMI` are.
- **B-7 Image prefix.** `مقدمة_الصورة = "boot2 w25q080"` embeds the pico-sdk BSD-3 blob and computes CRC32 (poly `0x04C11DB7`, init `0xFFFFFFFF`, no XOR, no reflect) over bytes 0–251 into 252–255; `"image_def arm-s"` / `"image_def riscv"` emits the 20-byte block (`0xffffded3`, `IMAGE_TYPE`, `LAST`, link 0, `0xab123579`), for RISC-V with the `ENTRY_POINT` item (O-6: confirm required-vs-default in RP2350 datasheet §5.9.5 with `picotool` before hard-coding).
- **B-8 Output and traps.** One hook, `__ain_write_hook(صنف، مؤشر، طول)`, is the freestanding `__ain_write` and **carries the channel** (`مولّد.عين:115-117`: `١` stdout, `٢` stderr) so the three-channel corpus comparison survives on QEMU semihosting (`:tt` handles 4 and 8) — repair 10. The descriptor's `جهاز_الخرج` installs a shipped driver statically (`pl011`, `cmsdk`, `stm32_usart`, `sifive_uart`, `ns16550`, `rtt`, `semihosting`); `نظام.عند_الطباعة(ف)` installs one at run time. `__ain_trap` prints `ملف:سطر:عمود: السبب` through the hook, then `bkpt`/`ebreak` **only if a debugger is attached** (`DHCSR.C_DEBUGEN` at `0xE000EDF0` bit 0 on M-profile; RV32 has no cheap test, so only when `جهاز_الخرج` is semihosting), then per `عند_الفخ`: `خروج` (semihosting `SYS_EXIT_EXTENDED(3)` — the same exit code as Windows/Linux, `٠٤-الدلالة.md:82`), `إعادة` (`AIRCR.SYSRESETREQ`), or `وقوف` (`wfi` loop, today's behaviour).
- **B-9 The C route on a board (`--لوحة X --بالسي`).** Emits `X.c` **and** `X.ld`; no `_start`, no `ain_sys`; `ain_host_write(fd, p, n)`/`ain_host_exit(code)` as weak hooks; `AIN_WORD = sizeof(uintptr_t)`; the vector table as a `const` array in `__attribute__((section(".vectors")))` and the reset routine in C, both generated from the descriptor; `__attribute__((interrupt("machine")))` on RV32 handlers; `__arm__`/`__riscv`/`__wasm32__` fence stubs beside the two existing ones (`سي.عين:1812-1830`); `memcpy`/`memset` stay self-defined (`:1042-1056`); `@تجميع` and `@بدون_مقدمة` keep refusing by name (`:3276`, `:5165`) until O-10 decides pass-through; compiler-rt/libgcc may supply `__aeabi_*`/soft-float on this route (nothing there is on the bootstrap path). GCC/clang only (`__builtin_*_overflow`, `roadmap-en.md:466-472`); the driver prints the recommended command line and stops unless `--مترجم_سي <أمر>` is given; `عين ابني` never invokes the C compiler (O-1).

### 2.4 `@نداء(مقاطعة)` per target (spec §17 clauses)

| Target | What the compiler emits | Table form |
|---|---|---|
| arm64 | today: save `x0–x30`, `ELR_EL1`, `SPSR_EL1`, `eret` (`مولّد.عين:3312-3362`) | 2 KiB-aligned code stubs (`نواة/بداية.عين:486-495`) |
| x64 | spec text (`iretq`, `إطار_مقاطعة`), unimplemented; Topic 1 refuses it by name when the descriptor is `س٦٤` (repair 16) | IDT (kernel) |
| Cortex-M | **nothing beyond an ordinary AAPCS32 function**: hardware stacks `r0–r3, r12, lr, pc, xPSR` (+ `s0–s15`, `FPSCR` lazily) and `EXC_RETURN` in `lr`; the normal epilogue returns from the exception | data words with the Thumb bit (`ت_مطلق٣٢_ثمب`), generated by B-5/B-6 |
| RV32 | save `ra, t0–t6, a0–a7` (+ `ft0–ft11, fa0–fa7` on F), call the body, restore, `mret`; ILP32E: `ra, t0–t2, a0–a5` | vectored: 4-byte-aligned `j` table; direct: dispatcher on `mcause` |
| wasm32 | refused by name (C-7) | — |
| C route | Cortex-M: plain function; RV32: `__attribute__((interrupt("machine")))`; the table as a `const` array in `.vectors` | — |

Nesting, `mepc`/`mstatus` saving, `BASEPRI`, stack switching stay in the kernel-ABI appendix, as §17 already says.

### 2.5 Atomics, fences, and what this topic requires of Topic 2

Lowering follows Topic 2's per-ISA table (`D-threads-ergonomic.md` §5.2). Rules this topic fixes:

- **A-1** The strategy `ذرّيات` is a property of the whole binary (Topic 2 §5.3), never of a call site; mixing strategies in one image is impossible by construction. Defaults: §2.1.
- **A-2 (repair 1)** No M-profile core has `ldrexd/strexd` (ARMv7-M/ARMv8-M Mainline have `LDREX/LDREXB/LDREXH` only; `LDREXD` is A/R-profile), and RV32 has no 64-bit AMOs. So on **every** 32-bit target, 64-bit atomics are served by `مقاطعات` (single core) or `قفل_عتاد` (RP2040 SIO + IRQ mask) and are **refused by name under `عتاد`** (C-8). A package that needs them on a single-core v7-M sets `ذرّيات = "مقاطعات"` in `عين.حزمة` (Topic 2 allows the override).
- **A-3** `متتابع` across cores is honoured wherever the strategy can honour it (RP2040 under `قفل_عتاد` serves every ordering through the spinlock plus `dmb`) — Topic 2's table, not ergonomic's R-9 (J §4 contradiction (i)).
- **A-4** `@حاجز(كامل|قراءة|كتابة)` → `dmb` (Thumb), `fence rw,rw / r,rw / rw,w` (RV32), nothing on wasm32 (single-threaded; documented).
- **A-5 Requirement on Topic 2 (departure 2).** `معدن.نام_لحد_مقاطعة()`, `معدن.امنع_المقاطعات()`, `معدن.استرجع_المقاطعات(ح)` are declared `@مدمج`, and each backend writes the body: A64 `wfi`/`msr daifset`; Thumb `wfi`/`mrs primask; cpsid i`/`msr primask`; RV32 `wfi`/`csrrci mstatus, 8`/`csrs`; the C backend `__asm__ volatile("wfi" ::: "memory")` under `__arm__`/`__riscv` (the exact precedent is `@مدمج نداء_نظام`, `مكتبة/نظام/لينكس_arm64.عين:24-30`: «خلفية سي مابتفهمش تجميع»). This is what makes the acceptance program (§3.1) pass on `lm3s6965evb` through `--بالسي` in M11 (repair 2), and it keeps user `@تجميع` on boards as M14 territory. `نام_لحد_مقاطعة` reads «نام لحد ما تيجي مقاطعة»; rejected `استنى_مقاطعة` (`استنى` is join/wait on a handle), `wfi` as a name (Latin).
- **A-6 Requirement on Topic 2 (repair 5).** `خيارات_خيط { اسم، حجم_المكدس، أولوية }` stays as Topic 2 wrote it. Affinity and memory pinning are Linux verbs, not spawn options: they live in a Linux-only extension `خيوط.لينكس` — `ثبّت_على_معالج(&خ، رقم: ص٣٢): فاضي والا مشكلة_خيط` (`sched_setaffinity`) and `ثبّت_الذاكرة(): فاضي والا مشكلة_خيط` (`mlockall(MCL_CURRENT|MCL_FUTURE)`), refused by name elsewhere. `SCHED_FIFO` comes from `أولوية > ٠` on Linux (`sched_setscheduler`). This topic also asks the library for `وقت.نام_لحد(لحظة: ط٦٤)` (absolute deadline; `clock_nanosleep(TIMER_ABSTIME)` on Linux, a waitable timer on Windows) — «نام لحد الساعة دي».

### 2.6 Interop rules (Linux SBCs; JVM/.NET/Python/Node as consumers)

- **I-1 Dynamic executables.** Dynamic is implied when the program contains a `بره "…"` block **and** the format is ELF **and** `النظام == لينكس` (repair 14; under `من_غير_نظام` C-6 keeps refusing `بره`). The writer adds `PT_INTERP` (`/lib/ld-linux-aarch64.so.1`, `/lib64/ld-linux-x86-64.so.2`), `PT_DYNAMIC` (`DT_NEEDED` per library, `DT_STRTAB/SYMTAB/HASH/RELA`), `.dynsym/.dynstr/.hash`, and a GOT slot per imported function with `R_AARCH64_GLOB_DAT`/`R_X86_64_GLOB_DAT` — the Linux twin of the PE import directory, the same call shape through a slot (`٠٤ §17`). No PLT, no lazy binding; the image stays `ET_EXEC` at a fixed base, so no self-relocation exists (the objection at `ملف_إلف.عين:8-17` is to PIE executables). `"rcl"` → `librcl.so` as `٠٤-الدلالة.md:413` promises. The "no libc" property becomes *per program*: a static program stays libc-free (a test asserts a `بره`-free program has no `PT_INTERP`); one that names `librcl` accepts what it drags in.
- **I-2 Shared-library output (`--صيغة مشترك`).** `ET_DYN`, base 0, `.dynsym` exports every `@تصدير` (name from `@اسم` or the FNV hash), `R_*_RELATIVE` for every `ت_مطلق٦٤` fixup (the list that already feeds PE `.reloc`, D-1), `DT_SONAME`, no entry point, `__ain_init` exported as `DT_INIT`. `__ain_trap` keeps exit 3 unless the host installs `نظام.عند_الوقف` — which is therefore implemented in **M11** with `عند_الطباعة` (the same hook module) and exercised by the `.so` tests in M13 (repair 13). Windows: `.dll` is the PE export table plus the same init — one flag away.
- **I-3 Calling convention at the boundary.** Linux arm64 = AAPCS64 (existing sequence; `x18` unreserved is a no-op for us). Linux x64 = SysV: `rdi rsi rdx rcx r8 r9`, `xmm0–7`, INTEGER/SSE classification ≤ 16 bytes, MEMORY class via hidden `rdi`, no shadow space, `al` = vector-register count for varargs — a new `خلفية/اصطلاح_سيسف.عين` beside `اصطلاح_س٦٤.عين` (156 lines), selected by `النظام`. `@نداء(عين) == @نداء(سي)` per target holds; the §17 table gains the SysV rows for `نص`/slices (two INTEGER eightbytes), `ت؟`, `نتيجة`.
- **I-4 Object output (`--صيغة كائن`).** `ET_REL` with `.text/.rodata/.data/.bss`, `.symtab` (defined + `UND`, Thumb bit on function symbols), `.rela.*` from fixup kinds (`ت_صفحة٢١` → `R_AARCH64_ADR_PREL_PG_HI21`, `ت_باقي١٢` → `ADD/LDST*_ABS_LO12_NC`, `ت_تفرع٢٦` → `CALL26`, `ت_مطلق٦٤` → `ABS64`; x64 `PC32`/`PLT32`/`64`; Thumb `THM_CALL`/`THM_MOVW_ABS_NC`/`THM_MOVT_ABS`/`ABS32`; RV32 `PCREL_HI20`/`PCREL_LO12_I`/`CALL`/`32`; `مجمّع.عين:77-109`). Rule: an object contains **no runtime** — `__ain_write/trap/alloc_pages` are `UND` and the vendor build supplies them (a 40-line C shim shipped in `مترجم/أهداف/جسور/`), so the image stays the vendor's. arm64/x64 relocations in M13; Thumb/RV32 in `14-ب`/`14-أ`.
- **I-5 Header emitter `عين صدّر`.** For every `@تصدير` function, a C prototype under the §17 mapping; `@تخطيط(سي)` structs as `struct`; `@تمثيل(ط٣٢)` unions as `enum`; `ت؟` with a tag and `نتيجة` as `struct { uint8_t tag; T value; }`; `*ت؟` as nullable pointer; `منطقي` as `uint8_t`; `نص`/slices refused with a note to split. `#include <stdint.h>` only; declaration order, so the header is diffable.
- **I-6 Header importer `عين اربط` (M10's verb, pulled into M13).** A small C declaration parser (functions, structs, enums, typedefs, fixed-width and `size_t`/`ssize_t`/pointer types, `const`) emitting `بره "…" { … }` with `@اسم`; macros by whitelist and *reported*; anything else refused by name with the line. M13 scope: `rcl/rcl.h` + generated `rosidl` headers, `linux/gpio.h`, `linux/i2c-dev.h`, `linux/spidev.h`, `pico/stdlib.h`, `esp_system.h`. By extension, `عين اربط ملف.svd` runs the SVD generator (J §6: `اربط` already means "turn a foreign description into عين declarations").
- **I-7 Hardware traits (`عتاد`, Part 7 new §11).** `دبوس_خرج { علّي() وطّي() اقلب() }`, `دبوس_دخل { عالي(): منطقي }`, `آي٢سي { اكتب اقرا اكتب_واقرا }`, `إس_بي_آي { بدّل }`, `يوارت { اكتب اقرا }`, `كان_باص { ابعت استلم }`, `مؤخّر { استنى_ميلي استنى_مايكرو }`; error type `مشكلة_عتاد`. Linux bodies (`عتاد.لينكس`) over raw syscalls only: `/dev/gpiochipN` `GPIO_V2_GET_LINE_IOCTL`/`GPIO_V2_LINE_SET_VALUES_IOCTL`, `/dev/i2c-N` `I2C_RDWR`, `/dev/spidevB.C` `SPI_IOC_MESSAGE(n)`, termios ioctls, `AF_CAN` raw sockets — no libgpiod, so a Pi 5 program is still libc-free (R3 §5.2). Board bodies (`عتاد.rp2350`, …) over the SVD-generated registers.
- **I-8 The `لوحة` bound module.** `هات لوحة` resolves, through Topic 1's module binding, to the module the descriptor names (`وحدة = "لوحات.pico2"`), which implements a small fixed surface: `الاسم: نص`, `الليد: دبوس_خرج`, `يوارت٠: يوارت`, `دبوس(رقم): دبوس`, `شغّل_السيس_تيك(هرتز)`. Everything else (I²C, SPI, timers) is imported from the chip module (`هات شرائح.rp2350`) generated by `عين اربط RP2350.svd`.

### 2.7 wasm32 rules

- **W-a** `عرض_المؤشر = ٤`; wasm64 is a later flag on the same backend (address type on every load/store/`memory.grow`), never a second backend (R4 §2.3).
- **W-b** `@تجميع`, `@اقرا_متقلب` on absolute addresses, `@نداء(مقاطعة)`, `@قسم`, `@محلي_للخيط` are refused by name; `@حاجز` is a no-op (documented).
- **W-c** `بره "wasi_snapshot_preview1" { … }` declares imports (library name = import module; `@اسم` = import name); `@تصدير` = export entry; `--هدف wasm32 --من_غير_نظام` emits no WASI imports and no `_start`, only the program's own imports (`"env"`) and exports — the Extism/browser shape. The **first** oracle shape is the `env`-import one verified today on node (U3 A.6; minimal's 18-line shim); WASI names are added once `wasmtime` is installed (J (c)).
- **W-d** Control flow is emitted from `ت_عالي` (`ع_لو`→`if`, `ع_طول_ما`→`block/loop/br_if` with the step `ج` before `br`, `ع_اخرج`/`ع_كمّل`→`br` depth, `ع_كتلة_بقيمة`→typed `block`; `تمثيل.عين:102-111`). **Requirement on M10:** keep this level (or loop-nest metadata) or ship the Ramsey relooper (800–1,500 lines) inside M10 (R4 §2.11-1).
- **W-e** Runtime: `__ain_alloc_pages` = `memory.grow` (64 KiB pages; `ذاكرة.صفحات` rounds), `__ain_free_pages` no-op, `memcpy/memset` = `memory.copy/fill`, `__ain_write/read/exit` = `fd_write/fd_read/proc_exit`, traps = `call $__ain_trap` then `proc_exit(3)`; indirect calls through one `funcref` table; trait vtables are tables of indices; shadow stack at `global $__stack_pointer`; scalar `ع_رجيستر` as locals.
- **W-f** Threads: none until a spawn primitive is standard; the memory is emitted non-`shared`.
- **W-g** The wasm self-compile fixpoint (`عين.wasm` compiling `مترجم/` under wasmtime/node to the bytes the native compiler produces) is the acceptance test — and the place the compiler's own `ط٦٤`-as-`مقاس` assumptions (`٠٤-الدلالة.md:76`'s recorded incident) are found on the laptop.

### 2.8 JVM and .NET

**Never targets** (D-23). JVM bytecode has no addresses (every route is an emulated linear memory or an interpreter, R4 §3.1); CIL can express the model but runs inside a GC'd, JIT'd VM, and Microsoft removed `/clr:pure` (R4 §3.2). Both consume `.so`/`.dll` + the emitted header through FFM/`jextract` (JDK 22+), P/Invoke/`ClangSharp`, `ctypes`/`cffi`, `koffi`/`node:ffi`. Running عين *inside* a JVM/CLR sandbox without native code is the wasm32 module under Chicory/Extism — served by M12.

### 2.9 Names (the spec's form, U2 §4.2)

Attribute arguments stay `ident | STRING`; Latin lives in strings; negation by `مش`/`بدون`. Rule for identifiers (repair 3): user-facing library names transliterate bus and format names (`يوارت` is the kernel's precedent, `نواة/بداية.عين:14`); compiler-internal identifiers may carry Latin architecture/format names as `آلة_x64`, `لينكس_arm64.عين` already do.

| Name | Translit. | Where | Meaning | Spoken sentence | Rejected |
|---|---|---|---|---|---|
| `مدعوم` / `بيوصل من سي` / `بره النطاق` | — | roadmap and diagnostics (prose, not syntax) | the three tiers | «الهدف ده مدعوم؛ وده بيوصل من سي؛ وده بره النطاق» | `متاح عبر سي` / `خارج النطاق` (MSA `عبر`/`خارج`) |
| `--لوحة <اسم\|مسار.هدف>` | *lōḥa* | CLI | select a board descriptor; implies `من_غير_نظام` and the profile; forbids a second `--هدف` | «شغّله على **لوحة** البيكو» | `--بورد` (loanword); `--منصة` (the compiler's own OS module `منصة.عين`); `--شريحة` (a board is more than its chip) |
| `أصل = "rp2350"` | *aṣl* | descriptor key | the descriptor this one derives from | «بيكو ٢ **أصلها** rp2350» — «أصله من طنطا» is how origin is said | `يرث` (MSA present), `ورث` (reads as past), `وارثة` (gender-bound adjective in a key), `أساس` (collides with `أساس_الصورة`), `من` (a preposition in a key position) |
| `معالج فلاش رام إزاحة_الفلاش مكدس كومة متجهات مقدمة_الصورة صيغة جهاز_الخرج محاكي حارق عند_الفخ ليد وحدة` | — | descriptor keys | processor, regions, bootloader offset, stack, heap, vector list, image prefix, output formats, output device, emulator, flasher, trap policy, LED pin, bound module | «**الفلاش** بيبدأ من `0x08000000`»؛ «**جهاز الخرج** يوارت صفر» (the spec's own phrase «مفيش جهاز خرج»، `٠٤ §19`)؛ «حجم **الكومة** ٦٤ كيلو» | `ذاكرة_فلاش` (two words); `الخرج` (shorter, but the spec already names the *device*); `منفذ_الطباعة` (`منفذ` = network port); `هيب` (loanword); `qemu` as a key (Latin key — `محاكي = "qemu:lm3s6965evb"` keeps Latin in the value) |
| `--بالسي` | *bel-sī* | CLI | build through the C route; composes with `--هدف`/`--لوحة`/`--من_غير_نظام`; today's `سي`, `سي-لينكس-x64` spellings stay as aliases | «ابنيه **بالسي**» | `--عبر_سي` (MSA `عبر`); `--عن_طريق_سي` (three words); `--هدف سي-حر` (a second axis where one exists; `حر` rejected by Topic 1) |
| `--صيغة <elf\|bin\|hex\|uf2\|so\|o\|wasm>`; values `مشترك`/`كائن` accepted as Arabic aliases | *ṣīgha* | CLI | output file format | «طلّعهالي **بصيغة** uf2» — `صيغة ملف` is the glossary's "file format" | `--شكل` (vaguer); `--ناتج` (already the output *path*, `خيارات.الناتج`); `--كائني` (a boolean where a format axis is needed) |
| `مشترك` / `كائن` | *moshtarak* / *kāʾen* | format values | shared object / relocatable object | «ملف **مشترك** يربطوه من بايثون»؛ «ملف **كائن** أربطه مع بتاعهم» — `نوع_مشترك` is the ELF writer's `ET_DYN` constant (`ملف_إلف.عين:93`); «الملفات الكائنية» is §17's phrase (`٠٤-الدلالة.md:414`) | `ديناميكي` (how it loads, not what it is); `مكتبة` (collides with the library directory) |
| `--هدف wasm32` / `cortex-m3` / `rv32imac` … | — | CLI | profile names, Latin and untranslated like `arm64`/`x64` (`معجم-المصطلحات.md:7`); `ثمب٧م`/`ريسك٣٢`/`واسم٣٢` accepted as aliases | — | Arabic-only *canonical* spellings (a transliteration in every foreign tool's output) |
| `@متجه("SysTick")` | *mottageh* | attribute, on a function that also has `@نداء(مقاطعة)` | bind the handler to a named vector slot | «الدالة دي **متجهها** الـSysTick» — `جدول_المتجهات` is the kernel's own word (`نواة/بداية.عين:489`) | `@مقاطعة("…")` (one word in two attributes: `@نداء(مقاطعة)` already names the convention); `@معالج` (any handler); `@اسم` reuse (makes a link name mean a slot) |
| `نظام.عند_الطباعة(ف: دالة(ط٣٢، []ثابت بايت))` | *ʿand el-ṭibāʿa* | library | install the freestanding output hook; channel first, mirroring `__ain_write(صنف، مؤشر، طول)` | «**عند الطباعة** ابعتها على اليوارت» — mirrors `عند_الوقف` | `دالة([]ثابت بايت)` (loses stdout/stderr); `نظام.مخرج` (noun where hooks say `عند_…`); `اطبع_على` (reads as a print call) |
| `نظام.معدن` | *maʿdan* | library module bound as `نظام.مضيف` when `النظام == من_غير_نظام` and a descriptor is present | the bare-metal host: `مضيف_اكتب` through `__ain_write_hook`, `مضيف_احجز` from `كومة` or `مفيش` | «نواة على **المعدن**» is D-16's phrase; Topic 2's module is `معدن` | `نظام.حر` (Topic 1 rejected `حر`); `نظام.عاري` (naked functions); `نظام.خام` (the raw image flag) |
| `عتاد` | *ʿetād* | library module (Part 7 §11) | hardware-abstraction traits | «الدرايفر ده شغّال على أي **عتاد**» | `هاردوير` (loanword); `أجهزة` (the kernel's MMIO devices); `محيطيات` (MSA) |
| `دبوس_خرج` / `دبوس_دخل` with `علّي() وطّي() اقلب()` / `عالي()` | *dabbūs* | `عتاد` traits | GPIO pin | «**علّي** الدبوس، **وطّيه**» — what a Cairene says for set high/low | `منفذ` (port); `رجل` (leg); `ارفع/انزل` (upload/download connotations); `شغّل/اطفي` (LED semantics, not pin level) |
| `آي٢سي` `إس_بي_آي` `يوارت` `كان_باص` `مؤخّر` | — | `عتاد` traits | I²C, SPI, UART, CAN bus, delay | «الحساس على **الآي٢سي**»؛ «**الكان باص** بتاع العربية» — hobbyists say the compound, which keeps `كان` from reading as "was" | `ناقل_i2c`/`ناقل_spi`/`ناقل_can` (Latin in identifiers); `كان` alone (reads as "was"); `شبكة_تحكم` (nobody says it); `تأخير` (a noun where the trait's verbs are `استنى_…`) |
| `عين احرق --لوحة X ملف.عين` | *iḥraʾ* | CLI verb | build → image → flash → stream the log; exit code = the board's (3 on a trap) | «**احرق** البرنامج على البيكو وشوف بيقول إيه» — the verb Arab electronics forums use | `اشحن` (charge/ship); `حمّل` (means *download*); `ارفع`; `فلاش` (loanword); reusing `شغّل` (ambiguous when a descriptor names both `محاكي` and `حارق`) |
| `عين شغّل --لوحة X` | — | CLI | run under the descriptor's `محاكي` (QEMU), never hardware | «شغّله على المحاكي» | a separate `حاكي` verb |
| `عين أهداف` | — | CLI verb (Topic 1's) | list shipped descriptors, boards included | «**الأهداف** إيه اللي عندك؟» | `عين لوحات` (a second listing verb for one file kind) |
| `عين اربط ملف.svd` | — | CLI (M10's verb, by extension) | generate register modules from CMSIS-SVD | «**اربط** الشريحة من ملف الـSVD» | `عين ولّد` (collides in sense with `مولّد`); `عين سجلات` (collides with `سجّل`); `من_svd` (Latin in a verb) |
| `عين صدّر ملف.عين` | *ṣaddar* | CLI verb | emit a C header for `@تصدير` items | «**صدّر** الترويسة عشان بايثون تناديها» — every CLI verb is an imperative | `عين ترويسة` (a noun); `عين رأس` (MSA; and `رأس.h` is `اربط`'s input placeholder); `هيدر` (loanword) |
| `عشري-٦٤-برمجي` | — | lint name | `ع٦٤` arithmetic lowered to helpers on a target without `فيه_عشري٦٤` | «العشري ٦٤ هنا **برمجي** مش عتاد» | `عوامة-من-غير-عتاد` (`عوامة` is not the spec's word; `عشري` is) |
| `عتاد` / `مقاطعات` / `قفل_عتاد` | — | values of `ذرّيات` (Topic 2's spellings) | native / IRQ-mask / hardware-spinlock atomics | «الذرّيات هنا **بالمقاطعات**» | `أصلية`/`بالمقاطعات`/`قفل_عتادي` (the winner's spellings; Topic 2 owns the field) |
| `خيوط.لينكس.ثبّت_على_معالج` / `ثبّت_الذاكرة` | *thabbet* | library (Linux-only) | affinity / `mlockall` | «**ثبّته** على المعالج تلاتة»؛ «ثبّت الذاكرة قبل اللفة» | fields on `خيارات_خيط` (Topic 2 excluded them); `الصق` (glue) |
| `خلفية/واسم.عين`, `خلفية/مشفر_ثمب.عين`, `خلفية/مشفر_ريسك.عين`, `خلفية/اصطلاح_سيسف.عين`, `خلفية/اصطلاح_ثمب.عين`, `خلفية/اصطلاح_ريسك.عين`, `خلفية/عشري_برمجي.عين`, `خلفية/مساعدات_٣٢.عين`, `خلفية/مختار_٣٢.عين`, `خفض.عين` (`خفض_العرض`), `تخطيط_لوحة.عين`, `ملف_uf2.عين`, `ملف_هيكس.عين`, `ملف_كائن.عين`, `أدوات/صدّر.عين`, `أدوات/اربط_svd.عين` | — | file names (not user-facing) | wasm backend, encoders, ABI rules, soft-float, 32-bit helpers, the one width-parametric selector, the legalisation pass, placement engine, writers, tools | `عشري_برمجي` = "software float" | — |

Not new, reused deliberately: `شغّل` (emulator run), `اربط` (import a foreign description), `استنى_ميلي` (in `مؤخّر`), `عند_الوقف` (implemented at last, `٠٧ §8:219`).

---

## 3. Worked examples in عين

### 3.1 The acceptance program: blinky + UART hello + trap, one source for every board

```
//! لوحات/أهلا.عين — نفس الملف على lm3s6965evb (QEMU) وعلى Pico 2 (M33 وHazard3) وعلى Nucleo-F401.
//! يطلع (جهاز الخرج): أهلا من عين على pico2 / دقّة 1 / دقّة 2 / دقّة 3 / أهلا.عين:٣٠:٥: خلصنا
//! كود الخروج تحت QEMU أو probe-rs: ٣
هات لوحة                              // الوحدة اللي الواصف بيربطها: الاسم، الليد، اليوارت، السيس تيك
هات معدن                              // الموضوع ٢: نام_لحد_مقاطعة — @مدمج، فبتعدّي من سي كمان

‏/// عدّاد الملي ثانية — بيتزوّد من المقاطعة وبيتقرا بالمتقلب عشان المترجم ما يرفعوش بره اللفة.
حط عدّاد_ميلي: ط٣٢ = ٠

‏/// على Cortex-M المترجم مابيطلّعش حاجة زيادة (العتاد بيحفظ r0–r3)،
/// وعلى RISC-V بيحفظ ra وt0–t6 وa0–a7 وبينهي بـmret — والمصدر واحد.
@متجه("SysTick")
@نداء(مقاطعة)
دالة كل_ميلي() {
    على مسؤوليتي {
        خلي م = &عدّاد_ميلي زي *ط٣٢
        @اكتب_متقلب(م، @اقرا_متقلب(م) +% ١)
    }
}

دالة استنى_ميلي(ن: ط٣٢) {
    على مسؤوليتي {
        خلي م = &عدّاد_ميلي زي *ط٣٢
        خلي بداية = @اقرا_متقلب(م)
        طول ما @اقرا_متقلب(م) -% بداية < ن { معدن.نام_لحد_مقاطعة() }
    }
}

دالة ابدأ() {
    لوحة.شغّل_السيس_تيك(١٠٠٠)                 // مقاطعة كل ملي ثانية
    اطبع("أهلا من عين على {لوحة.الاسم}")     // بيروح لجهاز_الخرج اللي في الواصف (C-6)
    لكل ي في ١..=٣ {
        لوحة.الليد.علّي() ؛ استنى_ميلي(٢٥٠)
        لوحة.الليد.وطّي() ؛ استنى_ميلي(٢٥٠)
        اطبع("دقّة {ي}")
    }
    وقّف("خلصنا")                             // → __ain_trap → الخطّاف → عند_الفخ = خروج → كود ٣
}
```

What the user did **not** write: a linker script, a vector table, a reset handler, `.data` copy, `.bss` zeroing, a UART driver, a semihosting shim, a `_start`, or any `@تجميع`. `test_board_qemu.py` (modelled on `test_kernel_qemu.py`) asserts the five lines and exit code 3; a hang is a timeout, scored as a crash. The same file passes on the C route in M11 (`معدن.نام_لحد_مقاطعة` is `@مدمج`, A-5) and natively in M14.

### 3.2 The descriptor chain (three `.هدف` files in `مترجم/أهداف/`)

```
# cortex-m33.هدف — النواة (core)
اسم = "cortex-m33"
آلة = "أرم٣٢"
معالج = "cortex-m33"
عرض_المؤشر = "4"
فيه_قسمة = "صح"
فيه_عشري = "صح"
فيه_عشري٦٤ = "غلط"
أكبر_ذرّية = "4"
أصغر_تعليمة = "2"
مقاطعات_النواة = "Reset NMI HardFault MemManage BusFault UsageFault SecureFault SVCall DebugMon PendSV SysTick"

# rp2350.هدف — الشريحة (chip)
اسم = "rp2350"
أصل = "cortex-m33"
الأنوية = "2"
فلاش = "0x10000000 4M"
رام = "0x20000000 520K"
متجهات = "RP2350.svd"
مقدمة_الصورة = "image_def arm-s"
صيغة = "uf2 0xe48bff59 + elf"
حارق = "uf2 RP2350"

# pico2.هدف — اللوحة (board)
اسم = "pico2"
أسامي = "بيكو٢"
أصل = "rp2350"
وحدة = "لوحات.pico2"
ليد = "GP25"
جهاز_الخرج = "pl011 0x40070000 115200"
عند_الفخ = "خروج"
مكدس = "8K"
كومة = "0"
```

`pico2-riscv.هدف` differs in `أصل = "rp2350-riscv"` (`معالج = "rv32imac"`, `مقدمة_الصورة = "image_def riscv"`, family `0xe48bff5a`). `lm3s6965evb.هدف` is the QEMU twin: `أصل = "cortex-m3"`, `فلاش = "0x00000000 256K"`, `رام = "0x20000000 64K"`, `متجهات = "64"`, `جهاز_الخرج = "pl011 0x4000C000"`, `محاكي = "qemu-system-arm -M lm3s6965evb -cpu cortex-m3 -semihosting-config enable=on,target=native"`, `عند_الفخ = "خروج"`. `netduinoplus2.هدف`: `فلاش = "0x08000000 1M"`, `جهاز_الخرج = "stm32_usart 0x40011000"` — proves a descriptor swap is enough (R5 §13).

### 3.3 What they type and what they see (ergonomic's transcript, the human-visible acceptance of the first board)

```
$ عين احرق --لوحة pico2 أهلا.عين
بنبني «أهلا.عين» للوحة «pico2» (rp2350 · cortex-m33 · أرم٣٢)
الصورة: أهلا.uf2 — الفلاش ١٢٫٣ ك من ٤ م، الرام ١٫١ ك من ٥٢٠ ك، المكدس ٨ ك في أول الرام، الكومة ٠
مستني قرص «RP2350» (دوس BOOTSEL وأنت بتوصّل)… اتلقى على E:\ — بنحرق… خلص.
بنسمع على COM7 (115200) — Ctrl+C يقفل:
أهلا من عين على pico2
دقّة 1
دقّة 2
دقّة 3
أهلا.عين:٣٠:٥: خلصنا
[البرنامج وقف بفخ — كود ٣]
$ echo $?
3

$ عين شغّل --لوحة lm3s6965evb أهلا.عين
qemu-system-arm -M lm3s6965evb -cpu cortex-m3 -nographic -semihosting-config enable=on,target=native -kernel أهلا.elf
أهلا من عين على lm3s6965evb
…
أهلا.عين:٣٠:٥: خلصنا

$ عين ابني --لوحة lm3s6965evb --بالسي أهلا.عين          # M11: the C route
اتكتب: أهلا.c وأهلا.ld
كمّل بـ: clang --target=thumbv7m-none-eabi -mcpu=cortex-m3 -O1 -ffreestanding -nostdlib -fuse-ld=lld -Wl,-T,أهلا.ld أهلا.c -o أهلا.elf
```

### 3.4 One driver, a Pi and a Pico

```
//! حساس_حرارة.عين — بيتكتب مرة واحدة ضد صفة `آي٢سي`
هات من عتاد { آي٢سي، مشكلة_عتاد }

عام نوع حساس_حرارة[ن: آي٢سي] { الناقل: &ن، العنوان: ط٨ }

طبّق[ن: آي٢سي] على حساس_حرارة[ن] {
    /// الحرارة بالدرجة مضروبة في ١٠٠ — عشان مفيش عشري على كل لوحة (C-5).
    عام دالة اقرا_الحرارة(&ده): ص٣٢ والا مشكلة_عتاد {
        خلي أمر: [١]ط٨ = [٠]
        حط مخزن: [٢]ط٨ = [٠؛ ٢]
        ده.الناقل.اكتب_واقرا(ده.العنوان، أمر[٠..١]، مخزن[٠..٢])؟
        خلي خام = ((مخزن[٠] زي ص٣٢) << ٨) | (مخزن[١] زي ص٣٢)
        رجّع تمام((خام >> ٧) * ٥٠)
    }
}
// على Pico 2:      هات شرائح.rp2350 ؛ حط ناقل = شرائح.rp2350.آي٢سي٠.افتح(٤٠٠_٠٠٠)   ← سجلات من `عين اربط RP2350.svd`
// على راسبري باي ٥: هات عتاد.لينكس ؛ حط ناقل = عتاد.لينكس.آي٢سي.افتح("/dev/i2c-1")؟  ← ioctl I2C_RDWR، من غير libgpiod ولا libc
```

### 3.5 A ROS 2 node calling `librcl`, and being called from Python (M13)

```
//! عقدة.عين — لينكس arm64؛ فيه `بره` فالصورة ديناميكية (I-1)
بره "rcl" {
    @اسم("rcl_get_zero_initialized_context") دالة سياق_صفري(): سياق_rcl
    @اسم("rcl_init") دالة ابدأ_rcl(عدد: ص٣٢، وسايط: **ثابت بايت، خيارات: *خيارات_rcl، سياق: *سياق_rcl): ص٣٢
    @اسم("rcl_shutdown") دالة اقفل_rcl(سياق: *سياق_rcl): ص٣٢
}
// الهياكل جاية من `عين اربط rcl/rcl.h` (I-6) — @تخطيط(سي) بالحرف من الترويسة

‏/// بتتنادى من بايثون: ctypes بيقرا الترويسة اللي `عين صدّر` طلّعتها (I-5).
@تصدير @اسم("ain_control_step")
دالة خطوة_تحكّم(هدف: ع٦٤، قياس: ع٦٤): ع٦٤ { رجّع (هدف - قياس) * ٠٫٨ }
```

`عين ابني عقدة.عين --هدف لينكس-arm64 --صيغة so` → `libعقدة.so`; `عين صدّر عقدة.عين` → `عقدة.h` with `double ain_control_step(double, double);`; Python: `ctypes.CDLL("./libعقدة.so").ain_control_step`. A real-time loop uses Topic 2's `خيوط.شغّل(مخ، خيارات_خيط { أولوية: ٨٠، … }، ياخد() { … وقت.نام_لحد(موعد) … })` and, on Linux only, `خيوط.لينكس.ثبّت_على_معالج(&خ، ٣)` and `خيوط.لينكس.ثبّت_الذاكرة()` (A-6).

### 3.6 A wasm plugin (M12; `--هدف wasm32 --من_غير_نظام`)

```
بره "env" {
    @اسم("host_log") دالة سجّل_عند_المضيف(مؤشر: *ثابت بايت، طول: مقاس)
}
@تصدير @اسم("plugin_add")
دالة اجمع(أ: ص٣٢، ب: ص٣٢): ص٣٢ {
    خلي ر = "adding"
    على مسؤوليتي { سجّل_عند_المضيف(ر.مؤشر()، ر.طول) }
    رجّع أ + ب
}
```

`node`: `WebAssembly.instantiate(bytes, { env: { host_log } })` then `instance.exports.plugin_add(2, 3)`. With `--هدف wasm32` (hosted) the runtime imports `wasi_snapshot_preview1.fd_write/proc_exit` and `ابدأ()` is `_start`.

### 3.7 `مكتبة/نظام/معدن.عين` (sketch; signatures are `ويندوز.عين:347-572`'s, repair of minimal's sketch)

```
//! نظام.معدن: مفيش نظام تحتنا — خطّاف كتابة، وخطّاف وقف، وكومة من الواصف أو مفيش.
@تصدير @اسم("__ain_write_hook")
حط خطاف_الكتابة: مقاس = ٠
@تصدير @اسم("__ain_panic_hook")
حط خطاف_الوقف: مقاس = ٠

‏/// «عند الطباعة اعمل كده»: الصنف الأول (١ خرج، ٢ خطأ) — نفس عقد `__ain_write`.
عام دالة عند_الطباعة(ف: دالة(ط٣٢، []ثابت بايت)) { على مسؤوليتي { خطاف_الكتابة = ف زي مقاس } }
‏/// اللي المواصفة وعدت بيه في ٠٧ §٨ وما اتكتبش لحد النهارده.
عام دالة عند_الوقف(ف: دالة(نص)) { على مسؤوليتي { خطاف_الوقف = ف زي مقاس } }

‏/// سطح المضيف — نفس التواقيع اللي في `نظام.ويندوز` و`نظام.لينكس` بالحرف.
عام دالة مضيف_اكتب(مقبض: مقاس، بيانات: []ثابت بايت): فاضي والا ط٣٢ {
    لو خطاف_الكتابة == ٠ { رجّع تمام(()) }          // قبل ما يتركّب: البايتات بتتهمل (٠٤ §١٩)
    على مسؤوليتي { (خطاف_الكتابة زي دالة(ط٣٢، []ثابت بايت))(مقبض زي ط٣٢، بيانات) }
    رجّع تمام(())
}
‏/// مفيش صفحات على المعدن إلا لو الواصف قال `كومة = "…"`: ساحة ثابتة في `.bss` بين
/// `__ain_heap_start` و`__ain_heap_end`؛ وغير كده `مفيش` — «كل مخصص لازم يبقى ساحة فوق منطقة من الواصف».
عام دالة مضيف_احجز(ن: مقاس): *بايت؟ { … }
عام دالة مضيف_سيب(م: *بايت، ن: مقاس) { }
عام دالة مضيف_اطلع(كود: ص٣٢) { … }                // __ain_exit: عند_الفخ
// مضيف_افتح / مضيف_اقرا / مضيف_موجود / … بيرجّعوا خطأ «مفيش ملفات» بنفس التواقيع
```

### 3.8 The same interrupt on RV32, and what the C route sees

On `pico2-riscv.هدف` the `@متجه("SysTick")` function of §3.1 binds to Hazard3's machine-timer slot; the backend wraps the body in the RV32 frame of §2.4 and ends with `mret`. Through `--بالسي` the emitted C is `__attribute__((interrupt("machine"))) void ain_kol_milli(void) { … }` and the table is `const uintptr_t __ain_vectors[] __attribute__((section(".vectors"))) = { … }` placed by the generated `pico2-riscv.ld`; `معدن.نام_لحد_مقاطعة()` becomes `__asm__ volatile("wfi" ::: "memory")`.

---

## 4. Lowering per backend

| Concern | arm64 (today) | x64 (today) | C route (`--بالسي`, any descriptor) | wasm32 native (M12) | Thumb-2 native (14-ب/ج) | RV32 native (14-أ) |
|---|---|---|---|---|---|---|
| Consumes | `ت_متوسط` (`مولّد.عين:2474`) | same | `ت_متوسط` (`سي.عين:11-15`) | **`ت_عالي`** (W-d); Ramsey relooper as the documented fallback | `ت_واطي` after `M10-أ`, through the one width-parametric selector | same |
| `مقاس` | 64 | 64 | `uintptr_t`; `AIN_WORD`; `نوع_سي` maps by width | `i32` | 32 | 32 |
| 64-bit integer ops | native | native | `int64_t` | native `i64`, no pair tax | **`خفض_العرض`** (ergonomic's W-K, in `خفض.عين`) splits add/sub/cmp/shift/mul/cvt into pair ops (`adds/adcs`, `umull`+2×`mla`) or helper calls **before** selection — the pair tax paid once (D-19) | same pass: `add/sltu` carries, `mul/mulhu`; no flags |
| Value model | one scalar in `x0`, slots on `sp` | `rax` | C locals | operand stack + shadow stack at `global $__stack_pointer`; scalar locals → wasm locals | post-`M10-أ` virtual registers with a **pair class** (even/odd, AAPCS32) | pair class (aligned even/odd, ilp32); 16-register file on `rv32ec` |
| ABI | AAPCS64 (MS) | Win64 / **SysV** (`اصطلاح_سيسف.عين`, I-3) | the C compiler's | wasm C ABI: scalars as params, aggregates by pointer, sret first | AAPCS32 soft/hard-float per `المعالج`; `e_flags` records it | ilp32 / ilp32f / ilp32e |
| Division | explicit checks then `sdiv` (`مولّد.عين:7381-7410`) | `cqo/idiv` | `__builtin_*_overflow` | explicit checks; `i32.div_s` never unchecked | explicit checks; `udiv` on v7-M+, `__ain_udiv32` on v6-M | explicit checks carry over (`div` never traps) |
| Floats | `fadd` on `d0` | SSE2 | C (compiler-rt on boards) | `f32/f64` native | VFP for `ع٣٢` on M4F/M7/M33F; `ع٦٤` and FPU-less cores → `عشري_برمجي` (`__aeabi_*` names kept so a C-built object can share them) | F on `rv32imafc`, else `عشري_برمجي` (`__addsf3`… names) |
| Atomics / fences | `ldaxr/stlxr`, `dmb` | `lock`, `mfence` | `<stdatomic.h>`/asm stubs (+`__arm__`, `__riscv`, `__wasm32__`) | none (single thread) | `ldrex/strex`, `dmb`; v6-M IRQ mask; RP2040 SIO (A-1..A-3) | `lr/sc`/`amo*`, `fence`; IMC/EC IRQ mask |
| `@نداء(مقاطعة)` | 272-byte frame, `eret` | `iretq` (spec) | plain / `__attribute__((interrupt("machine")))` | refused | **plain function** | caller-saved frame + `mret` |
| Vector table | code stubs, `@قسم(".vect")` | IDT | `.vectors` array, generated | — | data words `| 1`, generated | `j` table or dispatcher, generated |
| `@تجميع` | A64 text (`تجميع.عين`) | refused | refused (O-10) | refused | Thumb text assembler (14-ب) | RV text assembler (14-أ) |
| `@مدمج معدن.*` | encoded | encoded | `__asm__ volatile` per arch | refused by name | encoded | encoded |
| `بره` | PE IAT | PE IAT | C decl | import section | refused (no loader) unless `--صيغة o` (`UND` symbol) | same |
| Print / trap | `WriteFile`/`svc`, `__ain_panic_hook` | same | `ain_host_write`/`ain_host_exit` weak hooks | `fd_write`/`proc_exit` or `env` imports | `__ain_write_hook` → descriptor driver; `bkpt` gated on `C_DEBUGEN`; `عند_الفخ` | same; semihosting = `slli zero,zero,0x1f; ebreak; srai zero,zero,7` |
| Entry | `__ain_start`/`_start` stub | same | none on a board; C `_start` on Linux | `_start` export (WASI) or none | generated reset (B-5) | generated `_start` (B-5) |
| Image | PE / raw / ELF64; **dynamic ELF, `.so`, `.o` (M13)** | same | `.c` + `.ld` | `.wasm` (LEB128, self-checking) | ELF32 `EM_ARM` + `e_flags` float ABI, Thumb symbol bit; `.bin`/HEX/UF2 (`boot2` CRC, `IMAGE_DEF`); `.o` | ELF32 `EM_RISCV` + `EF_RISCV_RVC`/float/`RVE`; `.bin`/HEX/UF2; `.o`; esptool image later |
| DWARF | ELF: `address_size 8`, `أصغر_تعليمة 4` (`دوارف.عين:115, 324`) | 1 | the C compiler's | `.debug_*` custom sections later | `address_size 4`, `أصغر_تعليمة 2`, even `low_pc` | `address_size 4`, `أصغر_تعليمة 4` |

Two decisions carry the table. **(1) Helpers are عين, emitted lazily** through `محتاج_روتين` (`مولّد.عين:947-953`) exactly as `__ain_trap` is: the Cortex-M33 blinky links `__ain_udivmod64` only if it divides a `ط٦٤`; no libgcc/compiler-rt on a tier-1 target; the C route may use compiler-rt. **(2) One width-parametric selector** (`خلفية/مختار_٣٢.عين`) for Thumb-2 and RV32 consuming `M10-أ`'s `ت_واطي` through a record of function pointers to the per-ISA encoder/ABI units (`دالة(…)` types are عين-٠, `06-bootstrap-subset.md:44`; `صفة` is not — D-15), with `خفض_العرض` upstream of it — so the "selector instance" lines of the winner's W-13 and W-14 collapse into one ≈2,000–2,800-line unit plus a 600–1,000-line pass (repair 8).

---

## 5. Migration of existing code and tests

- **Driver.** Every spelling at `سواق.عين:388-417` stays as an alias: `سي` ≡ `--بالسي`, `سي-لينكس-x64` ≡ `--هدف لينكس-x64 --بالسي`; `--من_غير_نظام`/`--خام`/`--أساس_الصورة` keep working. `خيارات` gains `الهدف: هدف`; the four booleans become derived reads for one release, then go. The usage text at `:229` grows the new values; `--لوحة`, `--بالسي`, `--صيغة`, `احرق`, `صدّر`, `أهداف` are "proposed verbs/flags" until the spec has them (U2 §4.1).
- **`نواة/`.** Unchanged: `--خام --أساس_الصورة 0x40080000` stays the kernel's contract (`qemu-boot-contract.md`); `@قسم(".vect")`, the hand-written `_start` (overrides the generated reset, B-5), `@نداء(مقاطعة)` with `eret`, the 23 A64 `@تجميع` blocks keep their meaning. Two optional clean-ups: `اكتب_بايت`'s `@تجميع("strb …")` (`نواة/بداية.عين:178-186`) → `@اكتب_متقلب` so the C route can witness the same source; the kernel's IRQ masking → `معدن.امنع_المقاطعات` once Topic 2 lands. A `virt-arm64.هدف` (regions `0x40080000`, `.data` VMA≠LMA) is the first witness of the native placement engine (B-2).
- **The 58 `@تجميع`/naked test files** (U1 §5) are A64 text and stay arm64-only; on x64/C/wasm32 they refuse by name as today (`test_x64_corpus.py:69`), and on Thumb/RV32 until each ISA's text assembler exists (14-أ/14-ب), with Topic 1's R8 giving the refusal a location and a fix. **A new target's ratchet starts at the existing floors** (`AGREED_AT_LEAST = 62`, `SUITES_AGREED_AT_LEAST = 76` of 92, `test_x64_corpus.py:64,72`; `test_c_corpus.py:150`): the harness for a new descriptor is a copy of the x64 pattern with three outcomes (agree / differ / refuses by name) **plus the fourth column, crash/timeout**, and — for descriptors with a `@مش_مدعومة`/`@مش_مدعوم` marker — R6 §4.5's "unsupported by marker".
- **Golden programs that print `@حجم`/`@محاذاة`** (`اختبارات/22_ترتيب_ذاكرة.عين` and kin) legitimately differ at 32 bits: each gets ergonomic's `// يطلع (٣٢ بت): …` width tag; the corpus harnesses take a `width` column.
- **`مكتبة/`.** W-audit for literal `١٦`/`٨` where `@حجم(نص)`/`حجم_المؤشر` is meant (U3 §5.6: none in `نظام/`; a ten-minute grep elsewhere); `نظام.مضيف` gets a third candidate `نظام.معدن` bound when `النظام == من_غير_نظام` **and** a descriptor is present (a bare `--من_غير_نظام` build with no descriptor — today's `نواة/` — keeps today's behaviour exactly; `test_stage1_freestanding.py:1-9`'s contract holds: no entry stub, no imports, only `__ain_trap`); `تنسيق_حشو.عين`/`تنسيق_عشري.عين` gain a 32-bit fast path so `اطبع("{ن}")` of a `ط٣٢` does not pull `udivmod64` (R5 §9).
- **Bootstrap overlay.** `--تراكب` stays on the bootstrap path only; board support lives in `مكتبة/` and `مترجم/أهداف/`, never in `مكتبة٠` (D-13); stage 0 compiles the stage-1 compiler against `مكتبة٠` only, so nothing here can break it. The compiler stays عين-٠ (D-15): no traits, no capturing closures, no `@تجميع` in the new compiler code — the selector interface is function-pointer records for exactly that reason.
- **C backend.** `اطلّع_الترويسة` (`سي.عين:791-848`) gains the `معدن` (board) and `wasi` flavours beside Windows/Linux; the 26 word-size sites become `AIN_WORD`; `اطلّع_كعوب_الحواجز` (`:1812-1830`) gains `__arm__`/`__riscv`/`__wasm32__`; `@قسم`/`@تصدير`/`@نداء(مقاطعة)` stop being silent drops (U1 Q4) — loud or honoured.
- **Spec promise closed.** `نظام.عند_الوقف(ف: دالة(نص))` (`٠٧-المكتبة-الأساسية.md:219`), promised and absent from `مكتبة/`, is implemented in M11 beside `عند_الطباعة`; `نواة/` may start using it.
- **Behaviour changes a golden covers.** (a) `اطبع` in a freestanding build with a descriptor that names `جهاز_الخرج` compiles (was `no-os`); (b) `بره` in a Linux build makes the image dynamic (was refused at `مولّد.عين:5973-5985`) — a program without `بره` is byte-identical to today's output; (c) `@تجميع` with a `ط٦٤` operand on a 32-bit descriptor is refused (was: no 32-bit descriptor).

---

## 6. Work items

### 6.1 Oracles per target (D-18 / D-27; every tool in the "present" column was run on this laptop 2026-09-13, U3 App. A)

| Target | Structural judge | ABI judge | Execution judge | Present / to add before the item starts |
|---|---|---|---|---|
| wasm32 (C route, then native) | `WebAssembly.validate` (node 24), `llvm-objdump -d` (clang 21.1.6), wasm2c+clang (triangle) | none needed — the C→wasm route is the second generator | node (the `env`-import shim); wasmtime (`winget install BytecodeAlliance.Wasmtime`); browser via `browser_wasi_shim` | present; add wasmtime |
| Cortex-M via C / native | own Python Thumb decoder (as `arm64_decoder.py`), capstone 5 MCLASS, `llvm-objdump`, WSL `objdump` (`elf32-littlearm`) — three foreign decoders with no shared ancestry | clang `--target=thumbv7m-none-eabi` (+ `-mfloat-abi=hard -mfpu=fpv4-sp-d16` for M4F) harness on the `test_abi.py` pattern (144 shapes, both directions) run in QEMU | QEMU 11.1 `lm3s6965evb`, `mps2-an385/386/500/505`, `netduinoplus2`, `microbit`/`mps2-an385 -cpu cortex-m0` (M0: `SYS_EXIT`), semihosting exit code; Pico 2 (UF2, Debug Probe UART), Nucleo-F401RE (`probe-rs run`/ST-LINK drive) | present; buy Pico 2 ×2 + Debug Probe (before M11's tail), Nucleo-F401RE (before 14-ب); install `probe-rs`, `picotool` |
| RV32 via C / native | own Python RV32 decoder, capstone RV32C, `riscv32-esp-elf-objdump` 14.2 | `riscv32-esp-elf-gcc -march=rv32imc -mabi=ilp32` harness in QEMU `virt` | QEMU `virt`/`sifive_e` (semihosting triple verified, exit 42); Pico 2 Hazard3 (`picotool reboot -c`); ESP32-C3 via esptool 5.3.0 (present) | present; add LLVM with RISC-V (`winget install LLVM.LLVM`) as a third disassembler; ESP32-C3 DevKitM and CH32V003+WCH-LinkE only when their tier-2/size item starts (D-27) |
| Layout / images | `readelf -h/-l/-S` under WSL (class, machine, `e_flags`, `p_paddr` in flash), `picotool info -a` (UF2 + `IMAGE_DEF`), Python re-computation of the `boot2` CRC, gdb `break ابدأ` over QEMU's stub for DWARF32 | — | QEMU `-kernel x.elf` loads by `p_paddr`; the arm64 `virt` kernel exercises LMA≠VMA first | present |
| Linux dynamic / `.so` / `.o` | `readelf -d/-r/-h`, `ldd`, `nm` (WSL) | clang-built C caller/callee under WSL (arm64) and `ainbox` (x64) — `test_abi.py` shape; never give `ainbox` a pty | ld.so under WSL and `ainbox`; `jextract`/`ctypes`/`koffi` calling the `.so` | present (a JDK 22+ on WSL is trivial) |
| Xtensa (tier 2) | — | — | Espressif QEMU fork; a DevKitC | ESP-IDF 6.0, only when a user asks |

House rules carried over: verify the oracle first (a test must fail on the broken state); crash is a third outcome (a QEMU hang is a timeout, never a refusal); make the machine different (`-m 256`-style) for peripheral base addresses so a hard-coded constant cannot pass; byte-for-byte stdout with no pty.

### 6.2 Numbered work items

Estimates: **measured** = calendar days at the M8/M9 cadence (U3 App. B: x64 ≈ 4,450 lines to corpus parity in ~13 h; C backend 6,261 lines to a fixpoint in ~26 h); **conventional** = focused single-developer days at 3–5× (the roadmap's M8 budget versus its measured ~3.5 days was nearer 10×, so plan with the conventional column). "Judge" names the oracle that accepts the item.

| # | Item | Anchors | Lines | Meas. | Conv. | Depends on | Judge | Milestone |
|---|---|---|---|---|---|---|---|---|
| W-1 | Target record + 32-bit types: `حجم_المؤشر`/`محاذاة_المؤشر` → fields; `صحيح_جاهز("مقاس"، عرض)`; **the six word literals**; `نوع_معامل_تجميع` word-sized + message; checker gates by capability; DWARF `address_size`/`أصغر_تعليمة` from the record; C-9 refusals | `أنواع.عين:133-134, 484-487, 1064-1068`; `بناء_تمثيل.عين:788, 2234, 2243, 3127, 3189, 3447`; `مدقق.عين:609-620, 2653-2684, 5436-5442, 10744-10768, 12716-12723`; `دوارف.عين:115, 284, 294, 324`; `سواق.عين:89-103, 388-417, 980-1009` | 200–300 | 1–2 | 4–8 | Topic 1's descriptor loader | arm64/x64 corpora and `test_matches_stage0` byte-identical before/after (this proves the six literals are all of them); `--كل_الأهداف` on a 32-bit row | M11 |
| W-2 | C backend word-size and flavours: `AIN_WORD` at the 26 sites; `معدن` (board) and `wasi` header flavours; `__arm__`/`__riscv`/`__wasm32__` fence stubs; RV32 `interrupt` attribute; loud `@قسم`/`@تصدير`/`@نداء(مقاطعة)`; `@مدمج معدن.*` C bodies | `سي.عين:443-508, 659, 791-848, 1042-1056, 1812-1830, 3276, 5165` | 300–500 | 1–2 | 3–6 | W-1 | wasm corpus under node; Cortex-M/RV32 corpora under QEMU | M11 |
| W-3 | Hook module: `نظام.معدن` (`مضيف_*` with the exact `ويندوز.عين:347-572` signatures), `عند_الطباعة` (channel first), `عند_الوقف` (spec promise), `__ain_write_hook` in all native runtimes, checker rule C-6, `اربط_المضيف` third row | `مكتبة/نظام/`; `مدقق.عين:2665-2683, 12716-12723`; `بيئة_التشغيل.عين:428-454`; `خلفية/تشغيل_س٦٤.عين` | 250–350 | 0.5–1 | 2–4 | W-1 | `test_stage1_freestanding.py` unchanged; a board program prints through semihosting on both channels | M11 |
| W-4 | Board descriptor v0: chain loader (`أصل`), `--لوحة`/`--بالسي`/`--صيغة`, board rows in `عين أهداف`, `لوحة` module binding, **placement engine** (regions, order, symbols, LMA≠VMA, stack, `كومة`, overflow errors) emitting `X.ld` + generated C reset/vector table for the C route | new `تخطيط_لوحة.عين`; `عين.حزمة` parser precedent (`تحميل.عين:130-136`); `سواق.عين` | 500–700 | 1–2 | 4–8 | W-1, Topic 1 | `readelf -l` on the lld-linked ELF shows `p_paddr` in flash for `.data`; the "RAM overflow by N bytes" golden | M11 |
| W-5 | Harnesses: `test_c_wasm_corpus.py` (node shim), `test_c_thumb_corpus.py` (clang thumbv7m + lld + QEMU), `test_c_rv32_corpus.py` (esp gcc + `virt`), `test_board_qemu.py` (§3.1 on every QEMU descriptor; timeout = crash; `-m`-style UART-base variation) | `test_c_corpus.py`, `test_kernel_qemu.py:1-60`, `test_x64_corpus.py:64-72` | 900–1,200 Py | 1.5–2.5 | 5–10 | W-2..W-4 | QEMU exit 42/3; node | M11 |
| W-6 | Library audit (`١٦`/`٨` literals), 32-bit integer formatting fast path, lint `عشري-٦٤-برمجي`, `// يطلع (٣٢ بت)` width tag in the corpus harnesses | `تنسيق_حشو.عين`, `تنسيق_عشري.عين`, `مكتبة/` grep; `22_ترتيب_ذاكرة.عين` | 200–400 | 0.5–1 | 3–5 | W-1 | flash-size ratchet seed (`test_size_budget.py`: hello on M3 < 12 KB via C) | M11 |
| W-7 | UF2 (family id, `boot2` CRC, `IMAGE_DEF`) and Intel HEX writers **from an ELF32** (lld's now, ours in M14) — the M11 tail | new `ملف_uf2.عين`, `ملف_هيكس.عين` | 250–350 | 1 | 3–5 | W-4 | `picotool info -a`; Python CRC re-computation; drag-and-drop of §3.1 onto a Pico 2 (Arm mode) | M11 (tail) |
| W-8 | Native wasm32: LEB128 writer with self-check, sections, `ت_عالي` emitter, shadow stack, `env` imports then WASI, freestanding mode; float formatting port; self-compile fixpoint; `WebAssembly.validate` golden | new `خلفية/واسم.عين`; `تمثيل.عين:98-122`; `خفض.عين` (not applied) | 4,500–6,500 + 700 Py/JS | 5–8 (+2–3, +1–2) | 25–45 | W-1, W-2 | node, wasmtime, wasm2c+clang, `عين٢ == عين٣` under wasmtime by `fc /b` | M12 |
| W-9 | Dynamic ELF executables (`PT_INTERP`, `PT_DYNAMIC`, GOT + `GLOB_DAT`, `.dynsym/.dynstr/.hash`); un-refuse `بره` on Linux (I-1) | `ملف_إلف.عين:1-40, 82-98, 935-945`; `مولّد.عين:5970-5985` | 500–800 | 2–3 | 8–12 | W-1 | `readelf -d`, `ldd`; a program calling `libc.so.6`'s `puts` under WSL and `ainbox`; the no-`PT_INTERP` test for `بره`-free programs | M13 |
| W-10 | SysV x64 rules + ABI harness | new `خلفية/اصطلاح_سيسف.عين` (twin of `اصطلاح_س٦٤.عين`, 156); `bootstrap/tests/test_abi.py` | 250–400 + 400 Py/C | 2–3 | 8–12 | W-9 | clang-built caller/callee on `ainbox`, 144 shapes | M13 |
| W-11 | `.so` output (`ET_DYN`, `RELATIVE` from the D-1 fixup list, `DT_SONAME`, `DT_INIT`) + `.dll` flag; `عند_الوقف` exercised from Python | `ملف_إلف.عين`; PE `.reloc` producer | 300–500 | 1–2 | 4–8 | W-9 | `jextract`/`ctypes` calling an export; `readelf -r`; a bounds trap in a `.so` reaches the host's `عند_الوقف` | M13 |
| W-12 | `.o` output (`ET_REL`, `.rela.*` from fixup kinds) for arm64/x64; the 40-line C shim in `أهداف/جسور/` | `مجمّع.عين:77-109`; new `ملف_كائن.عين` | 400–700 | 2–3 | 8–12 | W-9 | `ld.lld` and GNU `ld` link with a C `main` | M13 |
| W-13 | `عين صدّر` header emitter | new `أدوات/صدّر.عين`; `٠٤ §17` table | 300–500 | 1 | 3–5 | — | `clang -fsyntax-only`; `jextract`/`ClangSharp` accept it | M13 |
| W-14 | `عين اربط` importer (small C declaration parser; whitelisted macros, reported) | M10's item, pulled in | 1,500–2,500 | 3–5 | 12–25 | — | bindings for `rcl.h`, `gpio.h`, `i2c-dev.h`, `spidev.h`, `pico/stdlib.h` compile | M13 |
| W-15 | `عتاد` traits + `عتاد.لينكس` (gpio/i2c/spi/uart/can over raw ioctls) | `مكتبة/نظام/لينكس_arm64.عين` syscall table | 800–1,200 | 2–3 | 8–12 | — | a Pi (or `ainbox` with `gpio-mockup`/`i2c-stub`) reads a sensor with no libc | M13 |
| W-16 | `خيوط.لينكس` (affinity, `mlockall`), `SCHED_FIFO` from `أولوية`, `وقت.نام_لحد` | Topic 2's `خيوط` | 100–200 | 1 | 2–4 | Topic 2 | `chrt`-visible SCHED_FIFO; jitter histogram under PREEMPT_RT | M13 |
| M10-req | Selector split (D-a) inside `M10-أ`; reducible CFG with loop nesting kept (or the Ramsey relooper in scope); `ت_واطي` width-neutral; register classes with pairs and a 16-register file | `مولّد.عين:2354-2363` ("نقطة الافتراق"); M10 plan | (M10) | (M10) | (M10) | — | arm64/x64 byte-identity guard until regalloc lands, then corpora | M10-أ |
| W-17 | **`خفض_العرض`** width-legalisation pass (64-bit ops → pair ops / helper calls when word = 32) | new pass in `خفض.عين`; `تمثيل.عين:215-230` op families | 600–1,000 | 2–3 | 10–15 | M10-أ | IR golden dumps; the RV32 corpus | 14-أ |
| W-18 | The one width-parametric selector (`خلفية/مختار_٣٢.عين`) over function-pointer records: frame, params/args/result, checked ops, division, shifts, byte copy/zero, presence, scaled address, unary, traps, printing | the x64 `_٦٤` set as the template (`مولّد.عين:7007-8400`) | 2,000–2,800 | 5–8 | 20–30 | W-17 | corpus on QEMU `virt`, then `mps2-an385` | 14-أ (reused by 14-ب) |
| W-19 | RV32 encoder (32-bit encodings; C later) + fixups (`AUIPC/ADDI` hi20/lo12 carry, `JAL`, `Bcc` ±4 KB with early inversion) + ilp32/ilp32e/ilp32f rules | new `خلفية/مشفر_ريسك.عين`, `خلفية/ريسك.عين`, `خلفية/اصطلاح_ريسك.عين`; `مجمّع.عين:47-54` | 1,200–1,800 | 3–5 | 12–20 | — | own decoder + capstone RV32C + `riscv32-esp-elf-objdump` agreement (~10k cases); gcc ilp32 harness in QEMU | 14-أ |
| W-20 | 32-bit helpers in عين: `udivmod64/sdivmod64`, `lshl64/lshr64/ashr64`, checked `mul64`, `udiv32/sdiv32`; `عشري_برمجي` f32/f64 add/sub/mul/div/cmp/cvt/sqrt; emitted via `محتاج_روتين` | `مولّد.عين:947-953`; `بيئة_التشغيل.اطلّع_روتين_صافي` | 2,500–4,000 | 4–8 | 15–30 | W-18 | edge-case tables vs Python/C (`INT_MIN/-1`, NaN order, subnormals, RTZ); libgcc-built C twin under QEMU | 14-أ |
| W-21 | ELF32 writer (class parameter: 52/32/40/16 headers, `EM_ARM`/`EM_RISCV`, `e_flags`, LMA≠VMA, alignment 4, Thumb symbol bit) + native placement output + startup generator + `@متجه` (`صفة_معروفة` gains it) + default handler + `__ain_write_hook` drivers + trap policy; **first witness: `virt-arm64.هدف` for the kernel** | `ملف_إلف.عين:87, 158, 939-940`; `تخطيط_لوحة.عين`; `مدقق.عين:244-249`; `بيئة_التشغيل.عين:418-456` | 1,200–1,800 | 4–6 | 15–25 | W-4 | `readelf -h/-l/-S`; QEMU `-kernel out.elf`; gdb `break ابدأ` after `.data` is valid | 14-أ |
| W-22 | RV32 `@تجميع` text assembler (`csrr/csrw/csrs/csrc wfi mret fence lr/sc ebreak`, moves/branches/labels) | `تجميع.عين:1-30` (A64 shape) | 600–1,000 | 1.5–3 | 6–12 | W-19 | capstone/objdump agreement | 14-أ (tail) |
| W-23 | DWARF32 (`address_size 4`, even `low_pc`, `أصغر_تعليمة`); `.debug_frame` later | `دوارف.عين:115, 284, 294, 324` | 40–80 | 0.5 | 1–2 | W-21 | gdb over QEMU's stub: `bt` through an interrupt | 14-أ |
| W-24 | `عين اربط ملف.svd` SVD generator (register structs over `@اقرا_متقلب/@اكتب_متقلب`, masks, enums, interrupt list → `متجهات`) | `مدقق.عين:10403-10421` (volatile builtins) | 800–1,200 | 2–4 | 8–15 | — | address round-trip vs SVD for RP2350, STM32F405, nRF52840, ESP32-C3; GPIO toggle on QEMU | 14-أ |
| W-25 | `عين احرق` + `شغّل --لوحة`: descriptor `حارق`/`محاكي` back ends (UF2 copy, `picotool`, `probe-rs run`, `esptool`, `dfu-util`), serial log reader (Windows and Linux), QEMU launcher with exit propagation, the §3.3 transcript | `منصة.عين:18` (`شغّل` exists) | 500–800 | 1–2 | 5–10 | W-7 | Pico 2 on the desk; Nucleo via `probe-rs` | 14-أ |
| W-26 | RP2350 bring-up: `IMAGE_DEF` (incl. RISC-V `ENTRY_POINT`, O-6), both cores, family ids; RV32 `.o` relocations | W-7, W-12 | 300–500 | 2–4 | 8–15 | W-21 | `picotool info`; LED; UART line; exit code via Debug Probe; Hazard3 UF2 boots | 14-أ |
| W-27 | Thumb-2 encoder (v7-M/v8-M; modified immediates, `MOVW/MOVT`, `B.W`/`BL` bit scrambles, `IT` avoided, `LDREX/STREX`, VFP) + fixups (`ت_مطلق٣٢_ثمب`) + AAPCS32 soft/hard + encoder/ABI records plugged into W-18 | new `خلفية/مشفر_ثمب.عين`, `خلفية/ثمب.عين`, `خلفية/اصطلاح_ثمب.عين`; `مجمّع.عين:77-86` | 1,500–2,100 | 4–6 | 15–25 | W-18 | own decoder + capstone MCLASS + `llvm-objdump` + WSL `objdump`; clang `thumbv7m` harness; corpus on `mps2-an385`, `lm3s6965evb`, `netduinoplus2` | 14-ب |
| W-28 | Thumb `@تجميع` text assembler (`cps msr/mrs dsb/isb wfi svc bkpt ldrex/strex` + moves/branches/labels); Thumb `.o` relocations; micro-ROS on Pico 2 via `.o` | `تجميع.عين:1-30`; W-12 | 800–1,500 + 300–500 | 2–4 (+2–3) | 8–20 | W-27 | capstone/objdump agreement; `micro_ros_agent` sees the node | 14-ب |
| W-29 | ARMv6-M increment: Thumb-1 subset, literal pools, no `IT`/`CBZ`/`UDIV`, `udiv32` helper, `boot2` + CRC; QEMU `mps2-an385 -cpu cortex-m0` with `SYS_EXIT` | `مجمّع.عين:47-54` (long-branch inversion) | 800–1,200 | 2–4 | 10–20 | W-27 | §3.1 on a Pico (RP2040); `microbit` prints | 14-ج |
| W-30 | Tests for 14: `test_rv32_encoder.py`/`test_thumb_encoder.py`, `test_elf32_layout.py`, `test_uf2_image.py`, `test_helpers32.py`, `test_abi_rv32.py`/`test_abi_thumb.py` (in QEMU), `test_size_budget.py` ratchet (blinky < 4 KB flash, hello < 12 KB on M3), `test_pico2.py` (hardware-in-the-loop, skipped when absent) | `test_objdump_agreement.py`, `test_abi.py` | 3,000–4,000 Py | 4–6 | 12–20 | per item | as named | 14-أ/ب/ج |

Totals (rows summed): **M11 ≈ 6–9 measured** (W-1..W-6 ≈ 5–8; W-7 tail +1) / 20–35 conventional; **M12 ≈ 8–13** / 25–45; **M13 ≈ 15–22** / 50–100; **M14 ≈ 40–65** / 130–250 (`14-أ` ≈ 22–35, `14-ب` ≈ 12–20, `14-ج` ≈ 4–8, plus tests). Grand total ≈ 70–110 measured / 225–430 conventional, excluding `M10-أ` — the same band all three proposals computed; the roadmap's caveat that «سريعة كفاية» is a moving target applies to M10, not to these.

---

## 7. Spec amendments and roadmap decisions

### 7.1 Specification (`docs/مواصفة/` normative, Arabic; `docs/spec-en/` mirrored — repair 11: every clause given in Arabic)

- **٠٤ §1.1 (`٠٤-الدلالة.md:11`)** — the `مقاس`/`فرق` row: «بحجم المؤشر (٨ على كل الأهداف الأولانية)» → «بحجم المؤشر: ٨ على `arm64`/`x64`، و٤ على `أرم٣٢`/`ريسك٣٢`/`واسم٣٢`، وعمره ما يقل عن ٤ (D-21)». The `نص` row: «١٦» → «`٢ × @حجم(مقاس)` (١٦ على ٦٤ بت، ٨ على ٣٢ بت)».
- **٠٤ §3 (`:93`)** — text unchanged; append «(قرار D-21)» after the parenthesis.
- **٠٤ §15** — `@تجميع` operands: «٦٤ بت بالظبط» → «بعرض الكلمة على الهدف: `ص٦٤`/`ط٦٤` على ٦٤ بت، و`ص٣٢`/`ط٣٢` على ٣٢ بت، و`مقاس`/`فرق` والمؤشرات في كل مكان».
- **٠٤ §17 (`:395-418`)** — (a) the ABI table gains three columns: «`AAPCS32` (لينة / صلبة): `r0–r3` وبعدين المكدس، والقيم ٦٤ بت في زوج زوجي، والتجميعات لحد ٤ كلمات في الرجيسترات، وأكبر من كده بمؤشر مخفي في `r0`، و`sp` مضاعف ٨ عند الحدود العامة؛ `ilp32`/`ilp32e`/`ilp32f`: `a0–a7` (`a0–a5` على `E`)، والأزواج متحاذية، والتجميعات أكبر من `2×XLEN` بالمرجع، و`sp` مضاعف ١٦ (٤ على `E`)؛ `wasm32`: القيم المفردة معاملات، والتجميعات و`نص` بمؤشر في الذاكرة الخطية، ومؤشر رجوع مخفي في الأول». (b) the SysV x64 row filled per I-3: «`rdi rsi rdx rcx r8 r9`، و`xmm0–7`، وتصنيف `INTEGER`/`SSE` لحد ١٦ بايت، و`MEMORY` بمؤشر مخفي في `rdi`، ومفيش مساحة ظل، و`al` عدد رجيسترات المتجهات في الوسيطات المتغيرة». (c) new `@نداء(مقاطعة)` sentences after the x64 one: «وعلى `Cortex-M` المعالج دالة `AAPCS32` عادية: العتاد بيحفظ `r0–r3` و`r12` و`lr` و`pc` و`xPSR` وبيرجع بـ`EXC_RETURN`، والمترجم مابيطلّعش حاجة زيادة؛ وعلى `RISC-V` المترجم بيحفظ رجيسترات اللي بينادي (`ra` و`t0–t6` و`a0–a7`؛ وعلى `ilp32e`: `ra` و`t0–t2` و`a0–a5`) وبيرجّعهم وبينهي بـ`mret`؛ وعلى `واسم٣٢` الوسم غلط ترجمة». (d) `@متجه("…")`: «بتربط دالة `@نداء(مقاطعة)` بمدخل جدول المتجهات اللي واصف اللوحة بيسمّيه؛ والمترجم هو اللي بيكتب الجدول والمدخل صفر (المكدس) والمدخل واحد (`__ain_reset`)؛ والاسم اللي مش في القايمة غلط، والمدخل اللي ماحدش ربطه بيروح لمعالج افتراضي بيطبع رقمه ويقع في فخ؛ و`@متجه` من غير `@نداء(مقاطعة)` غلط، وعلى هدف من غير جدول متجهات غلط». (e) `بره` on Linux: «على لينكس اسم المكتبة بيبقى `lib…so` في `DT_NEEDED`، والصورة بتاخد `PT_INTERP` و`GOT`؛ وصورة من غير `بره` بتفضل ثابتة زي ما هي». (f) outputs: «`--صيغة so` بتطلّع مكتبة مشتركة فيها كل دوال `@تصدير`، و`--صيغة o` بتطلّع ملف كائني من غير بيئة تشغيل — الرابط الغريب هو اللي بيكمّل». (g) «`عين صدّر` بتطلّع الترويسة اللي الجدول ده بيوصفها».
- **٠٤ §19 (`:442`)** — «و`اطبع` غلط ترجمة (مفيش جهاز خرج)» → «و`اطبع` غلط ترجمة لحد ما يبقى فيه جهاز خرج: يا واصف اللوحة بيسمّيه (`جهاز_الخرج`)، يا البرنامج بيركّبه بـ`نظام.عند_الطباعة`؛ وقبل ما يتركّب البايتات بتتهمل والفخ بيلف زي ما هو، وعلى لوحة الفخ بيمشي على `عند_الفخ` بتاع الواصف: خروج بكود ٣ من semihosting، أو إعادة تشغيل، أو وقوف».
- **٠٤ §21 (`:466`)** — add: «واستراتيجية الذرّيات (`عتاد` / `مقاطعات` / `قفل_عتاد`) صفة للهدف كله مش لنداء واحد؛ والذرّيات ٦٤ بت على هدف ٣٢ بت بتتعمل بـ`مقاطعات` أو `قفل_عتاد` وبس، ومرفوضة بالاسم تحت `عتاد` (مفيش `ldrexd` على `Cortex-M` ولا `amo` ٦٤ بت على `RV32`)».
- **٠٢ §9.5 (`٠٢-البنية-اللفظية.md:295`)** — the `@نداء(…)` row gains `@متجه("…")`: «ومدخل جدول المتجهات لمعالج مقاطعة».
- **٠٧ §8 (`٠٧-المكتبة-الأساسية.md:219`)** — add the row `نظام.عند_الطباعة(ف: دالة(ط٣٢، []ثابت بايت))` «بتركّب خطّاف الخرج في البناء من غير نظام (الصنف الأول: ١ خرج و٢ خطأ — نفس عقد `__ain_write`)»; mark `عند_الوقف` «متنفّذة من M11». **New ٠٧ §11 `عتاد`**: the traits of I-7 and the two bodies (`عتاد.لينكس`, board modules). **٠٧ §9** (Topic 2's `معدن`): the three `@مدمج` primitives of A-5, and the Linux-only `خيوط.لينكس` items of A-6.
- **٠٦ (bootstrap subset)** — one sentence: «واصفات الأهداف والمكتبات اللي بتخدم اللوحات بتعيش في `مترجم/أهداف/` و`مكتبة/`، مش في `مكتبة٠` (D-13)».
- **New appendix «ملحق — الأهداف» (`docs/مواصفة/ملحق-الأهداف.md`, mirror `appendix-targets.md`)** — the tier table of §1; the descriptor fields of §2.1 and the board keys of §2.3; the placement order, reserved section names and startup symbols; the per-target `@نداء(مقاطعة)`/atomics table; the helper-routine contract (`__ain_*` names, emitted lazily, «مفيش libgcc على هدف مدعوم»); what the C route is and is not (GCC/clang only; never supported by itself); wasm32's boundaries; and the two policy sentences: «كل هدف جديد له حَكَم مستقل على المكتب قبل أول سطر كود (D-27)، ولا هدف من الطبقة الأولى بيعتمد على مترجم `C` (O-1)» and R4's sentence for the VMs: «عين ما بتترجمش لـJVM ولا لـ.NET؛ جافا وسي-شارب بينادوا عين زي ما بينادوا `C`، وعين بتناديهم زي ما `C` بتناديهم — يعني ما بتناديهمش، إلا من خلال نداءات رجوع هما اللي بيدّوها».
- **Glossary (`docs/معجم-المصطلحات.md`)** — add: target tier → درجة الهدف، board descriptor → واصف اللوحة، flash (verb) → احرق، bare metal → المعدن (Topic 2), hardware abstraction → عتاد, vector slot → مدخل جدول المتجهات، shared object → ملف مشترك، relocatable object → ملف كائني، image prefix → مقدمة الصورة.

### 7.2 Roadmap (`docs/خريطة-الطريق.md` §5, form of D-16; numbering D-20… to be merged with Topics 1–2)

**M10 amendments** («التسليمات» gains four requirements): «فصل المختار عن `مولّد.عين` (D-a) بيتعمل هنا لأن التوزيع بيعيد كتابته على أي حال»؛ «التمثيل بعد `SSA` لازم يفضل فيه مستوى مركّب (`لو`/`طول ما`) أو بيانات تداخل اللفّات، والا تتكتب `Ramsey relooper` جوه M10 — عشان خلفية `واسم٣٢`»؛ «`ت_واطي` مايفترضش إن الكلمة ٦٤ بت: شوط `خفض_العرض` للعمليات ٦٤ بت على كلمة ٣٢ بت بيقرا واصف الهدف»؛ «موزّع الرجيسترات بيعرف أصناف الرجيسترات والأزواج الزوجي/الفردي وملف من ١٦ رجيستر (`rv32ec`)». `M10` splits into `M10-أ` (SSA, D-a, linear scan, the four requirements) and `M10-ب` (passes, build system, package manager); `عين اربط` and the interop story move to M13.

- **D-20 — الأهداف على تلات درجات، والقاعدة «مفيش مترجم `C` على الدرجة الأولى».** *اتقرر (٢٠٢٦-٠٩-١٣).* «مدعوم» = خلفية أصلية **و**حَكَم مستقل في الـCI **و**`عين ابني` بتطلّع الصورة من غير مترجم `C` (O-1)؛ «بيوصل من سي» = `--بالسي` بتطلّع `C` (و`.ld` للوحة) وبتقف، ومترجم `C` بتاع المستخدم بيكمّل — طريق **قبل** الخلفية الأصلية (حَكَم وجسر — D-16 قالت إن الترجمة المتقاطعة بتحتاج خلفية أصلية «خلاص») وطريق **دايم** للدرجة التانية (Xtensa، ومكوّنات ESP-IDF/Zephyr)؛ «بره النطاق» = مرفوض بسببه. البدايل اللي اترفضت: «C للمعدن خلاص» (كانت عن نظامنا إحنا، `خريطة-الطريق.md:780`، مش عن لوحة الهواة)؛ «C للأبد للوحات» (بيخالف O-1 ويخلّي المشروع رهن `arm-none-eabi-gcc`)؛ «أصلي بس» (بيأخّر أول لوحة سنة). اللي بيغيّره: خلفية أصلية بتوصل لدرجة «مدعوم» بتنقل هدفها من الدرجة التانية للأولى — والدرجة التانية بتفضل شاهد تاني؛ ولو لغة من غير `C` على لوحة طلعت مش ممكنة في حجم الفلاش — وده اللي مقياس M14 بيقيسه.
- **D-21 — `مقاس ≥ ٣٢` للأبد، والطرف صغير للأبد؛ AVR وMSP430 وPIC بره.** *اتقرر.* المواصفة قالتها في §3 كملاحظة؛ بقت قرار، والواصف اللي بيقول أقل من ٤ بايت أو `كبير` بيترفض عند التحميل. البدايل: «ملف صغير» يخلّي `مقاس` ١٦ بت (بيكسر `نص` والترقيات وكل الأحجام الذهبية، ومحتاج سمة للفلاش الهارفارد) — اترفض لأن أردوينو نفسها راحت `Cortex-M4/M33`؛ وهدف كبير الطرف (مفيش حَكَم على المكتب). اللي بيغيّره: تعديل مواصفة مكتوب لـ«ملف هدف صغير» — مش في الخطة؛ وحَكَم كبير الطرف على المكتب.
- **D-22 — Xtensa عمرها ما هتبقى خلفية أصلية؛ وأي ESP32 بالراديو هو مكوّن ESP-IDF (أو `.o` في ربطهم).** *اتقرر.* الراديو مكتبات ثنائية مقفولة بيربطها `ld` بتاع Espressif؛ الطريق يا `C` كمكوّن، يا `.o` (RISC-V بس) في ربطهم. البديل (نعيد كتابة الراديو) مرفوض. اللي بيغيّره: Espressif تفتح الراديو أو تسيب Xtensa (وهي سايباها فعلاً).
- **D-23 — `واسم٣٢` هدف أصلي؛ `wasm64` راية مش خلفية؛ JVM و.NET عمرهم ما هيبقوا أهداف.** *اتقرر.* JVM مافيهاش عناوين (أي طريق = مفسّر)، وCIL بتشتغل جوه VM بجامع قمامة (خلاف §2 من الجزء ١). الاتنين مستهلكين من خلال `.so`/`.dll` والترويسة اللي `عين صدّر` بتطلّعها. اللي بيغيّره: مفيش.
- **D-24 — الترتيب: الواصف → طريق `C` → `واسم٣٢` أصلي → الجيران → `M10-أ` → `RV32` أصلي → `Thumb-2` أصلي → `v6-M`؛ والخلفيات الأصلية ٣٢ بت بتتكتب بعد موزّع الرجيسترات، على مختار واحد بعرض الكلمة كمعامل.** *اتقرر.* ضريبة الأزواج على نموذج «قيمة في رجيستر ٦٤ بت» ٢٠٠٠–٢٨٠٠ سطر لكل مختار (U3 §2.1)؛ بعد `M10-أ` هي شوط `خفض_العرض` وقيد في الموزّع، مكتوبين مرة واحدة. البديل (نكتب RV32 دلوقتي على `ت_متوسط` ونعيده) مرفوض لأن الكود بيتكتب مرتين. اللي بيغيّره: لو `M10-أ` اتأخّرت أكتر من ستة شهور بعد M13 — ساعتها تتكتب RV32 على المختار الحالي وتتقبل الإعادة.
- **D-25 — المترجم هو اللي بيكتب الصورة على الدرجة الأولى؛ ومفيش سكربت ربط من المستخدم أبداً؛ والرابط الغريب بيدخل من `.o` وبس.** *اتقرر.* `عين ابني` عمرها ما بتنادي `ld`؛ واصف اللوحة ومحرّك التخطيط بيعملوا شغل `memory.x`+`link.x`؛ والمكدس افتراضياً في أول الرام. البدايل: نسيب lld يربط لينا على اللوحات (بيرجّع اعتماد O-1 من الباب التاني)؛ نقرا سكربتات الربط (محلل وكل عيوب `link.x` تاني). اللي بيغيّره: مفيش.
- **D-26 — أول آلة QEMU هي `lm3s6965evb`، وأول لوحة هي Pico 2، والترتيب RV32 بعدين Thumb-2 بعدين v6-M.** *اتقرر.* `lm3s6965evb`: فلاش على صفر، PL011 زي بتاع النواة، خروج بكود من semihosting. Pico 2: ٥ دولار، UF2 من غير أداة، M33 وHazard3 على نفس اللوحة — فبتشهد للمعماريتين. RV32 الأول لأن ترميزه ثابت ومفيش أعلام ولا برك حرفية والحَكَم (`gcc`) موجود؛ Thumb-2 هو المطلوب للروبوتات وبيتبني على نفس المختار بعدها بأسابيع. **اللي بيغيّره (تصحيح لشرط الفائز — «لوحة في الإيد» بيتحقق من M11 أصلاً، فما ينفعش يبقى الشرط):** مستخدم فعلي على `Thumb` بس (STM32/روبوتات) قبل ما `14-أ` تبدأ، أو غياب حَكَم RV32 عن الجهاز — ساعتها Thumb-2 الأول.
- **D-27 — مفيش هدف من غير شاهد على المكتب.** *اتقرر.* إعادة صياغة D-18 كسياسة لإضافة الأهداف: قبل أول سطر في خلفية، الحَكَم التنفيذي (QEMU أو لوحة) والمفكّك المستقل يتأكدوا على الجهاز ده؛ والمثال المقاس: ESP32-C3 (درجة تانية) — الشاهد **مش في الإيد** → مفيش شغل أصلي ليه.

**Open items:** **O-6** RP2350 RISC-V `ENTRY_POINT` required vs defaulted (datasheet §5.9.5 + `picotool`), decide at W-26; **O-7** `probe-rs` RP2350 status vs OpenOCD/`picotool` for the SWD path, decide at W-25 (UF2 + a serial reader needs no probe, so the first-board path does not depend on it); **O-8** float-literal default on FPU-less targets: lint (this design) vs descriptor-driven default, revisit after the first size ratchet; **O-9** stack placement default (bottom) once a SoftDevice board exists; **O-10** `@تجميع` pass-through on the C route — decide at M11's end from the `نواة` port attempt; **O-11** Wokwi as a hosted second witness for RP2040/ESP32-C3 in CI (never the only one).

---

## 8. Milestone proposal (form of M8/M9 in `خريطة-الطريق.md` §3)

| Milestone | Scope | Depends on | Measured | Conventional |
|---|---|---|---|---|
| **M11 — «٣٢ بت عن طريق سي»** | W-1..W-6 (+ W-7 tail). Acceptance: (a) arm64/x64 corpora and `test_matches_stage0` byte-identical after the descriptor refactor; (b) the golden corpus agrees (stdout, stderr, exit) between arm64-native and `--بالسي` on: node (`wasm32`), QEMU `lm3s6965evb` and `mps2-an385` (`cortex-m3`, floats included via compiler-rt), QEMU `virt` (`rv32imc`, gcc); (c) `لوحات/أهلا.عين` (§3.1) prints its five lines and exits 3 on `lm3s6965evb`, `netduinoplus2` (descriptor swap) and `sifive_e` through the C route; (d) `readelf -l` on the lld-linked ELF shows `.data` with `p_paddr` in flash; (e) `عين ابني` self-build still has no C dependency; (f) tail: a UF2 converted from the C route's ELF32 runs §3.1 on a Pico 2 and `picotool info -a` accepts it. | M9 (done); Topic 1's descriptor loader and `--كل_الأهداف`; Topic 2's `@مدمج معدن.*` (A-5) | 6–9 | 20–35 |
| **M12 — «واسم٣٢»** | W-8. Acceptance: corpus agrees under node against arm64 and against the C→wasm build (three witnesses, one corpus); `WebAssembly.validate` never fails; `عين.wasm` compiles `مترجم/` under wasmtime/node to the bytes the native compiler produces (`fc /b`); the §3.6 plugin runs under node; a browser page runs the compiler through `browser_wasi_shim`. | M11 (not M10) | 8–13 | 25–45 |
| **M13 — «الجيران»** | `13-أ`: W-9, W-10, W-11, W-12, W-13 — dynamic ELF, SysV, `.so`/`.dll`, `.o` (arm64/x64), `عين صدّر`. `13-ب`: W-14, W-15, W-16 — `عين اربط`, `عتاد.لينكس`, `خيوط.لينكس`. Acceptance: a ROS 2 node in عين publishes through `librcl.so` on a Pi/Jetson (or `ainbox` with an `rcl` install); `libX.so` + the emitted header consumed by Python `ctypes`, Java `jextract`, C# `ClangSharp`, Node `koffi` with the same results; a bounds trap inside the `.so` reaches the host's `عند_الوقف`; a `.o` links into a C program with `ld.lld` and GNU `ld`; the SysV harness passes both ways on `ainbox`; a `بره`-free program still has no `PT_INTERP`; `عتاد.لينكس` reads a real I²C sensor on a Pi 5 with no libc; a 1 kHz `SCHED_FIFO` loop shows bounded jitter under PREEMPT_RT. | M11; Topic 2's `خيوط` for W-16 only. Independent of M10. `13-ب` may slide behind `M10-أ` if the optimizer is more urgent. | 15–22 | 50–100 |
| **`M10-أ` — «التمثيل والمختار والموزّع»** | SSA IR, D-a selector split, linear scan, the four requirements of §7.2. Judge: arm64/x64 byte-identity until regalloc lands, then the corpora at `-O0` and `-O1`; the `عين٢ == عين٣` fixpoint with optimisation off and on. | M9 | (M10's own) | 30–45 of M10's 60–90 |
| **M14 — «على اللوحة»** | `14-أ` RV32: W-17..W-26 — corpus on `virt` (floats refused, then W-20), §3.1 on `sifive_e` and on the Pico 2's Hazard3 from a drag-and-dropped UF2, `readelf` shows ELF32/`EM_RISCV`/`p_paddr` in flash, gcc ABI harness 144 shapes, the `virt-arm64.هدف` kernel boots with `.data` copied from its LMA, `احرق` transcript verbatim (§3.3), size ratchet seeded. `14-ب` Thumb-2: W-27, W-28 — corpus on `mps2-an385`/`an386`/`an505` and `lm3s6965evb`/`netduinoplus2`; three disassemblers agree; clang ABI harness in QEMU; §3.1 on `lm3s6965evb` then Pico 2 (M33) then Nucleo-F401RE; a micro-ROS node on the Pico 2 via `.o`; blinky < 4 KB flash and hello < 12 KB on M3. `14-ج` v6-M: W-29 — `mps2-an385 -cpu cortex-m0` with `SYS_EXIT`; §3.1 on a Pico (RP2040) with `boot2` + CRC. W-30 throughout. | `M10-أ`, M11, M13's `.o` writer (W-12). Hardware before `14-أ`: Pico 2 ×2, Debug Probe (already bought for M11's tail); before `14-ب`: Nucleo-F401RE; ESP32-C3 and CH32V003 only when their item starts. | 40–65 (`14-أ` 22–35, `14-ب` 12–20, `14-ج` 4–8) | 130–250 |
| `M10-ب` — passes, build system, package manager, `عين وثّق` | as the roadmap has them, minus `عين اربط` (moved to M13) | `M10-أ` | — | the rest of 60–90 |

Where M10 lands relative to native 32-bit backends: **`M10-أ` before `14-أ`, and nothing else waits on it.** M11, M12 and M13 touch the types, the checker, the C backend, a new generator and the writers — none of which `M10-أ` rewrites — so they run before or beside it. The fallback is named in D-24.

---

## 9. Questions for the owner

1. **Names bundle (naming preference).** `أصل` for descriptor inheritance («بيكو ٢ أصلها rp2350»), `كان_باص` for the CAN trait, `كومة` for the static heap key, `جهاز_الخرج` over `الخرج`. *Recommendation:* accept all four; each has the rejected row in §2.9 and follows the spoken-aloud test.
2. **Canonical board/chip/core names Latin inside strings (`"pico2"`, `"cortex-m33"`) with Arabic CLI aliases, or Arabic canonical (`"بيكو٢"`).** *Recommendation:* Latin canonical — QEMU, `picotool`, `probe-rs`, SVD files and every diagnostic then agree on one spelling; Arabic aliases (`أسامي = "بيكو٢"`) keep the CLI Egyptian, as `أرم٦٤` does today.
3. **Scope cut: keep the UF2/HEX tail in M11 (+1 measured day) so a Pico 2 runs عين through the C route two milestones early, or defer the writers to `14-أ`.** *Recommendation:* keep it — it buys the first board in M11, judges the writers by `picotool` early, and forces the Pico 2 + Debug Probe purchase (≈ $22) now.
4. **Order of M13 «الجيران» versus `M10-أ`.** The judge and this design put interop first (independent of M10; ROS 2 demand is on the SBC, R3 §5.1). *Recommendation:* M13-أ first (dynamic ELF, `.so`, `.o`, `صدّر` — 8–12 measured), and let `13-ب` (`اربط`, `عتاد.لينكس`, RT) slide behind `M10-أ` if the optimizer's "1.5× of clang -O2" pressure wins.
5. **Flash verb.** `عين احرق --لوحة X` for hardware and `عين شغّل --لوحة X` for the emulator, or one verb that does both by descriptor. *Recommendation:* two verbs — a descriptor may name both `محاكي` and `حارق`, and the user should choose when silicon is touched.
6. **Hardware to buy now versus later.** *Recommendation:* now: Raspberry Pi Pico 2 ×2 and a Raspberry Pi Debug Probe (needed by M11's tail); at `14-ب`: Nucleo-F401RE; ESP32-C3-DevKitM-1 and a CH32V003 + WCH-LinkE only when their tier-2 / size-witness items start (D-27 says a board bought before its item is a promise, not a witness).

---

## 10. Risks

1. **`M10-أ` slips and `14-أ` waits.** Boards are already served by M11's C route and M13's `.o` (vendor builds) meanwhile; D-24 names the fallback (RV32 on today's selector, accept the rewrite) with a six-month trigger.
2. **M10's SSA IR removes the structured level wasm32 consumes.** Written into M10 as a requirement (§7.2); fallback is the Ramsey relooper (800–1,500 lines) inside M10.
3. **Flash size.** A stack-machine-shaped selector is unusable on 2–16 KB parts; that is why native 32-bit waits for the allocator and why M14 carries `test_size_budget.py`. The `ص٦٤`/`ع٦٤` literal defaults and `تنسيق_عشري` pull 64-bit helpers into hello-world (R5 §9) — W-6's fast paths and lint C-5 address it, not a language change.
4. **Silent misreads on a new width** (`silent-misreads-vs-counters.md`): a 32-bit bug shows as a corpus diff, not a crash — hence three witnesses per ISA (native, C route, arm64 reference) and the wasm route first, where diffs cost seconds; W-1's byte-identity guard proves the six literals are all of them.
5. **`bkpt` with no debugger is a HardFault on real boards.** Gated on `C_DEBUGEN` (B-8); on RV32 semihosting only when the descriptor names it; the Pico 2 test asserts the UART line then a reset so QEMU is never the only place traps are exercised.
6. **Descriptor drift** (a wrong UART base passes on QEMU and fails on silicon): every shipped descriptor names its emulator *and* a board on which it was run once; SVD-derived addresses round-trip in W-24; `test_board_qemu.py` varies the UART base like `-m 256`.
7. **Dynamic Linux drags in libc** — accepted per program (I-1); the static path and the kernel keep the property; a test asserts a program without `بره` still has no `PT_INTERP`.
8. **Oracle fragility**: `probe-rs` RP2350 support and the RISC-V `ENTRY_POINT` rule are open items (O-6/O-7), checked on hardware before the writers hard-code anything; `wasm3` is not a required oracle; the RV32 gcc lives in an Arduino core directory — pin its version in the harness and skip, never fail silently, when absent.
9. **Cross-topic drift**: this design consumes Topic 1's descriptor/binding and Topic 2's `معدن`/`ذرّيات`/`خيارات_خيط`; the two requirements it places on them (A-5 `@مدمج` primitives; A-6 the Linux extension) must be in their final texts or M11's acceptance (c) cannot pass on the C route.
10. **Estimates** are calibrated on two same-width backends; 32-bit adds a writer, an emulator harness, the pair tax and hardware in the loop — hence the 3–5× band and the honest note that M8's own ratio was nearer 10×; plan with the conventional column.

**Deliberately excluded, with reasons.** AVR, MSP430, PIC 8/16-bit, PIC24/dsPIC — 16-bit pointers (D-21). Native Xtensa — LLVM-upstream-immature, Espressif is leaving it, the radio blobs make it moot (D-22). wasm64 as a backend, WASI components/WIT bindings (the adapter makes components; bindings are `M10-ب`/FFI territory), wasm threads (no standard spawn), wasm-on-MCU as a product (an application sandbox, not a systems story — R4 §2.9). JVM/.NET targets (D-23). A C++ FFI (a C shim, as M10's interop story says). PLT/lazy binding, PIE executables, big-endian targets (D-21), armv7-A and RV64 Linux natively (C route on request), MPU/PMP setup, TrustZone/secure boot, nested-interrupt policy (kernel-ABI appendix), Helium/NEON/RVV, an RTOS of our own (Embassy/RTIC-style frameworks are made *writable* by `@متجه`, `@بدون_مقدمة`, constant-initialised `قفل`/`ذرّي` — not shipped), defmt-style interned logging (a later flash-saving option on top of the compile-time interpolation lowering; the hook design leaves room; `سجّل` is **not** added to the prelude without a written case), `.debug_frame` CFI in the first DWARF32 cut, Renode/Wokwi as required CI, reading `.o`/`.a` inputs (output only; vendor static libraries are the vendor linker's job), board descriptors inside `عين.حزمة` (the package names a default `لوحة`; the descriptor is shared data), and any new keyword (the count stays 41).
