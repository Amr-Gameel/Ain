# R1 — Conditional compilation and platform-specific code from one codebase

Research report for the عين design phase. Date: 2026-09-13. Scope: how modern languages let one codebase carry
code for several targets, judged against عين's commitments — **no macros, no preprocessor, cross-platform code
rather than preprocessor tricks, and (the bar this report proposes) every alternative checked from one host.**

Sections:

1. What عين does today (codebase evidence)
2. The survey, language by language
3. Cross-cutting comparison (the six evaluation axes)
4. How "the target" is defined, and how it is exposed to ordinary code
5. Inline assembly per architecture
6. Failure modes seen in practice
7. Recommendation for عين
8. Syntax sketches (surveyed languages, then عين adaptations)
9. Open questions

---

## 1. What عين does today (codebase evidence)

The project has already made — and written down — a decision that this report has to respect: **there is no
conditional compilation in the language, and none was added for Linux.** The mechanism that carries the
Windows/Linux split is *module binding by target* inside the checker, plus a file *overlay* for the compiler's
own build. The evidence:

**1.1 Module binding by target (`اربط_المضيف`).** `مترجم/مدقق.عين:2653-2684` binds two module *names* that have
no file of their own: `نظام.مضيف` → `نظام.ويندوز` or `نظام.لينكس` (by `هدف_لينكس`), and `نظام.نواة_لينكس` →
`نظام.لينكس_arm64` or `نظام.لينكس_x64` (by `هدف_x64`). The doc comment is explicit (`مدقق.عين:2655`):
«**مفيش ترجمة شرطية في اللغة**، ولا لازم يبقى فيه عشان المكتبة تشتغل على نظامين». The flags come from the driver:
`مترجم/مدقق.عين:609-619` (`بدون_نظام`, `مقتطف`, `هدف_لينكس`, `هدف_x64`); the accepted targets are listed at
`مترجم/سواق.عين:229`: `--هدف <arm64|x64|سي|لينكس-arm64|لينكس-x64|سي-لينكس-arm64|سي-لينكس-x64>`. The same
decision is recorded in `docs/roadmap-en.md:525-528` ("**No conditional compilation.** The checker binds two module
names by target…") and in `مترجم/خطة-لينكس.md:25-41`: «اللغة مفيهاش `@لو_هدف` ولا أي نظير، ومش هيبقى فيها عشان لينكس».

**1.2 Both alternatives are loaded — and checked — in every build.** `مدقق.عين:2658`: «الاتنين بيتحمّلوا في كل بناء
(المكتبة بتتمسح كلها)». The pass `افحص_اللي_محدش_وصله` (`مدقق.عين:6091-6122`) type-checks *every* function of every
module "even if nobody calls it" — the only exemption is library modules under `--بدون_نظام` (`مدقق.عين:6094-6102`,
justified by 04 §19: the two OS-touching leaves have no meaning without an OS). So a Linux build on a Windows host
already parses, name-resolves and type-checks `نظام.ويندوز`, and vice versa. The `بره "kernel32"` block is only
declarations, so it checks anywhere; it is refused **by name at codegen** on a static ELF (`مترجم/خطة-لينكس.md:22-23`:
«بره مالوش معنى في صورة ثابتة… فبيترفض بالاسم»). This split — *check everything, lower only what is selected* — is
the property that most surveyed languages lack, and it is worth protecting when a language-level mechanism is
designed.

**1.3 The contract between the alternatives is enforced by a comment.** `مكتبة/نظام/ويندوز.عين:322-331`: «الدوال اللي
تحت **لازم تفضل بنفس التواقيع بالحرف في `لينكس.عين`** — ده العقد الوحيد بين الوحدتين، **ومفيش حاجة غيره بتجبره**». Mirror
text at `مكتبة/نظام/لينكس.عين:267-271`, and for the machine pair at `مكتبة/نظام/لينكس_arm64.عين:3-4` / `لينكس_x64.عين:3`.
The consumers know nothing about the OS: `مكتبة/نظام/ملفات.عين:3-8` («الوحدة دي مش عارفة هي على أنهي نظام»),
`مكتبة/نظام.عين:3` (`هات نظام.مضيف`). A missing or mistyped `مضيف_…` function in one OS module is only found when
that OS is the selected target. **This is the gap a checked interface would close.**

**1.4 Name pollution is the cost of "always load everything".** `ويندوز.عين:328-329`: the surface functions are
prefixed `مضيف_` «عشان المكتبة بتتحمّل كلها مع كل برنامج، ودالة عامة باسم مقدمة في وحدة مش مستوردة بتغطّي عليه في كل مكان».
Any mechanism that keeps all alternatives loaded must scope their public names better than a prefix does.

**1.5 The compiler's own OS needs use a file overlay, not the language.** `مترجم/منصة.عين:1-11`: the Windows
module is the one stage 0 compiles; the Linux twin «بنفس الأسامي والتواقيع بالحرف» lives in
`bootstrap/تراكب_لينكس/حزمة/منصة.عين` and `--تراكب` puts it in place «من غير ترجمة شرطية في اللغة ومن غير ما المرحلة صفر
تعرف». `مترجم/تحميل.عين:376-385` documents the overlay (`حمّل_بتراكب`: every file under `تراكب/مكتبة/` replaces the
same-relative-path library file; `تراكب/حزمة/` is searched first for package modules; the module path never changes,
only the file). The overlay tree is `bootstrap/تراكب_لينكس/{حزمة/منصة.عين، مكتبة/نظام.عين، مكتبة/ذاكرة.عين،
مكتبة/نظام/{لينكس.عين، لينكس_arm64.عين، لينكس_x64.عين، ملفات.عين}}`. The reason is the frozen stage-0 library (D-13),
i.e. a bootstrap constraint, not a language preference — so this is the piece most likely to be replaced once a
language mechanism exists.

**1.6 "One declaration, a body per backend" already exists: `@مدمج`.** `مكتبة/نظام/لينكس_arm64.عين:72-74` declares
`@مدمج عام دالة نداء_نظام(رقم: ص٦٤، أ…ز: ص٦٤): ص٦٤` with no body; each backend emits it (arm64 instructions, x64
instructions, `return ain_sys(...)` in the C backend). `خطة-لينكس.md:38-41` records why: the layer used to be seven
`@تجميع` blocks, and the C backend cannot assemble. `مكتبة/README.md:423` notes `@مدمج` is accepted on the body-less
declarations. This is the Zig `Impl` / Ada body pattern in miniature and is a natural home for the *tiny* set of
things every backend must supply.

**1.7 Target facts that are already compile-time constants.** `@حجم`, `@محاذاة`, `@إزاحة` are compile-time constants
usable in array types (`docs/spec-en/02-lexical.md:302`, `04-semantics.md:372`); `ثابت` is evaluated by a small
compile-time evaluator over integers, floats, bools, chars, strings and those intrinsics (`04-semantics.md:51, 326`).
There is **no** constant that names the OS, the machine, the pointer width or the endianness; the checker knows them
(`هدف_لينكس`, `هدف_x64`) but user code cannot ask. Some target-dependence is already baked into semantics:
`@نداء(مقاطعة)` has different handler shapes on arm64 and x64 (`04-semantics.md:394`), and "one convention per
target" (`04-semantics.md:377-378`).

**1.8 Extra target dimensions.** Besides OS and machine, the checker distinguishes `بدون_نظام` (freestanding,
`04-semantics.md:421`) and `مقتطف` (isolated snippet check) (`مدقق.عين:609-612`), and the driver has `--خام` and the C
backend (`سواق.عين:96-99, 811`). Any `هدف` model needs at least: OS, machine, "with OS / freestanding", backend
(machine vs C).

---

## 2. The survey

Each entry: mechanism → target model → exposure to ordinary code → the six axes (a) other targets checked from one
host? (b) granularity (c) std OS layer (d) ergonomics (e) inline asm (f) failure modes.

### 2.1 C / C++ `#ifdef` — the baseline

- **Mechanism.** Preprocessor conditional groups. A false group is *skipped at the token level*: "directives are
  processed only through the directive name that determines the directive in order to keep track of the level of
  nested conditionals; the rest of the directives' preprocessing tokens are ignored"
  ([C++ draft [cpp.cond]](https://eel.is/c++draft/cpp.cond)). Nothing in the skipped group is parsed.
- **Target model.** Vendor macros, not a standard: `_WIN32`/`_WIN64`, `__linux__`, `__APPLE__ && __MACH__`,
  `__FreeBSD__`, `__ANDROID__`; the predef wiki warns they are compiler/vendor-specific and that some compilers
  don't define them ([predef wiki](https://sourceforge.net/p/predef/wiki/OperatingSystems/)).
- **Exposure.** `sizeof`, `CHAR_BIT`, C++20 `std::endian`; but the OS/arch itself only via macros.
- **`if constexpr` is not a way out.** The discarded substatement is *not instantiated* only "during the
  instantiation of an enclosing templated entity"; outside a template it is fully checked
  ([[stmt.if]](https://eel.is/c++draft/stmt.if)) — so OS-specific calls cannot be hidden behind it.
- (a) No — skipped text is invisible. (b) Any token span: expression fragments, half a statement, part of a
  declaration. (c) libc/libstdc++ are a maze of `#ifdef`s per OS/arch. (d) Trivially easy to write, impossible to
  reason about; formatters and IDEs see only one configuration. (e) `__asm__` inside `#ifdef __aarch64__`. (f) The
  archetype of every failure mode in §6: silent typos (`#ifdef _WIN23`), dead-code rot, `#if` mazes, "works on my
  OS".

### 2.2 Rust — `#[cfg]`, `cfg_attr`, `cfg!`, `cfg_select!`, `cfg_if!`

- **Mechanism.** Attributes on *items, statements, fields, match arms, some expressions*. "If any predicate is
  false, the form is removed from the source code" ([Rust Reference — Conditional
  compilation](https://doc.rust-lang.org/reference/conditional-compilation.html)). Removal happens on the AST, so the
  form must still parse but is neither name-resolved nor type-checked. Predicates: `all/any/not` over key-value
  options. `#[cfg_attr(pred, attr…)]` conditionally applies attributes — including `path`, which is how a *module file*
  is chosen per platform:
  ```rust
  #[cfg_attr(target_os = "linux", path = "linux.rs")]
  #[cfg_attr(windows, path = "windows.rs")]
  mod os;
  ```
  `cfg!(pred)` gives a `bool` literal (both branches still compiled). `cfg_select!` picks the first true arm ("It is
  a compile error if none of the predicates evaluate to true"; each arm "must be a syntactically valid expansion for
  the position") — the built-in successor of the `cfg_if!` crate, whose cascade is a chain of `if #[cfg(...)] { items }
  else if …` ([cfg-if docs](https://docs.rs/cfg-if/latest/cfg_if/)). RFC 3239 added `cfg(target(os = "linux",
  arch = "arm"))` as shorthand because spelling `target_arch/vendor/os/env/abi` separately "can be very cumbersome";
  the `cfg(target = "full-triple")` half was withdrawn as too strict ([RFC 3239](https://rust-lang.github.io/rfcs/3239-cfg-target.html)).
- **Target model.** Compiler-set options: `target_arch`, `target_feature`, `target_os` (incl. `"none"`),
  `target_family` (`unix`/`windows`/`wasm`, several may be set), `target_env` (`gnu`/`msvc`/`musl`…), `target_abi`,
  `target_endian`, `target_pointer_width` (`16/32/64`), `target_vendor`, `target_has_atomic`; plus non-target
  dimensions `test`, `debug_assertions`, `panic`, `proc_macro` (Reference, above). Targets are triples
  `arch-vendor-os-env` with tiers ("Tier 2 … guaranteed to build. … Automated tests are not always run so it's not
  guaranteed to produce a working build"; "Tier 3 … may or may not work")
  ([Platform Support](https://doc.rust-lang.org/rustc/platform-support.html)); custom targets are JSON specs
  (`rustc +nightly -Z unstable-options --print target-spec-json`; "not stable and subject to change")
  ([Custom targets](https://doc.rust-lang.org/rustc/targets/custom.html)).
- **Exposure.** `std::mem::size_of::<usize>()`, `usize` is pointer-sized; `cfg!()`; `core::arch::{x86_64,aarch64,…}`
  modules "only present on that particular target"; `#[cfg(target_feature = "avx2")]` static and
  `is_x86_feature_detected!` dynamic; `#[target_feature(enable=…)]` functions ([core::arch](https://doc.rust-lang.org/core/arch/index.html)).
- **std OS layer.** `library/std/src/sys/` has per-area modules (`fs`, `net`, `thread`, `sync`, `alloc`, `io`,
  `process`, `time`, `stdio`…) over a PAL: "The PAL (platform abstraction layer) contains platform-specific
  abstractions"; `pal/mod.rs` is one `cfg_select!` chain selecting `unix`, `windows`, `solid_asp3`, `hermit`, `trusty`,
  `wasi`, `wasm`, `xous`, `uefi`, `sgx`, `teeos`, `zkvm` or `unsupported`, each `pub use self::<platform>::*`
  ([pal/mod.rs](https://raw.githubusercontent.com/rust-lang/rust/master/library/std/src/sys/pal/mod.rs),
  [sys tree](https://github.com/rust-lang/rust/tree/master/library/std/src/sys)). The "same interface" is enforced
  only by *use*: if a platform module forgets a function that `std::fs` calls, the build for that platform fails.
  The `libc` crate shows the nesting this produces: `src/unix/linux_like/linux/gnu/b64/{aarch64,x86_64,riscv64,
  powerpc64,s390x,mips64,sparc64,loongarch64}` ([libc](https://github.com/rust-lang/libc/tree/main/src/unix/linux_like/linux/gnu/b64)).
- (a) **No.** cfg-removed items are not checked; you must `cargo check --target <triple>` per target ("Flag may be
  specified multiple times", [cargo check](https://doc.rust-lang.org/cargo/commands/cargo-check.html)), with that
  target's std installed. rust-analyzer analyses one target (`rust-analyzer.cargo.target`) and reports
  `inactive-code` for the rest ([rust-analyzer config](https://rust-analyzer.github.io/book/configuration.html)).
  The Rust project itself guards drift with CI matrices (dist jobs per platform, PR jobs, try builds)
  ([rustc-dev-guide CI](https://rustc-dev-guide.rust-lang.org/tests/ci.html)).
- (b) Item, statement, field, match arm, and a restricted set of expression positions: attributes are allowed
  "before an expression used as a statement", on elements of array/tuple/call/struct expressions and on a block's
  tail expression, and "never allowed before" range or binary-operator expressions
  ([Reference — Expressions](https://doc.rust-lang.org/reference/expressions.html),
  [Statements](https://doc.rust-lang.org/reference/statements.html)).
- (c) See std OS layer. (d) Everyday user: fine for one function; library author: `all(any(…))` trees, `cfg_attr`
  for module paths, `cfg_if!`, and a per-target CI. (e) `asm!` "will emit an error if an assembly macro is used on an
  unsupported target"; each architecture has its own register classes and syntax (Intel on x86, `.syntax unified`
  on ARM); so every `asm!` sits under `#[cfg(target_arch = …)]`
  ([Inline assembly](https://doc.rust-lang.org/reference/inline-assembly.html)).
- (f) **cfg typos were silent until 2024.** `--check-cfg` / the `unexpected_cfgs` lint: "Cargo 1.80 is enabling those
  checks for all cfg names and values that it knows"; the lint "is meant to catch typos or other misconfiguration"
  ([Rust 1.80](https://blog.rust-lang.org/2024/07/25/Rust-1.80.0/), [rustc check-cfg](https://doc.rust-lang.org/rustc/check-cfg.html),
  [RFC 3013](https://rust-lang.github.io/rfcs/3013-conditional-compilation-checking.html)). Feature-flag
  powersets need external tools (`cargo hack --feature-powerset`, "Having lots of independent features potentially
  leads to a combinatorial explosion") ([cargo-hack](https://github.com/taiki-e/cargo-hack),
  [Effective Rust item 26](https://effective-rust.com/features.html)).

### 2.3 Zig — comptime `if`/`switch` on `builtin`, lazy analysis, `@import` selection

- **Mechanism.** No attribute; ordinary `if`/`switch` whose condition is comptime-known, on constants from
  `@import("builtin")` (`builtin.target`, `builtin.cpu`, `builtin.os`, `builtin.abi`, `builtin.mode`,
  `builtin.link_libc`, `builtin.single_threaded`; the `cpu/os/abi` aliases are being folded into `target`
  ([zig#22267](https://github.com/ziglang/zig/issues/22267))). Because analysis is *lazy*, the untaken branch is not
  analysed: `if (comptime builtin.os.tag == .macos) { … }` — "I can use the adwaita library in the runtime conditions
  as well as the code block and I won't get compiler errors if the library isn't available"
  ([Hashimoto](https://mitchellh.com/writing/zig-comptime-conditional-disable)). `@compileError` in the else arm
  makes "unsupported target" explicit. Files are parsed whole; laziness is semantic.
- **Module selection.** `const Impl = if (native_os == .windows) WindowsThreadImpl else if (use_pthreads)
  PosixThreadImpl else if (native_os == .linux) LinuxThreadImpl else if (native_os == .wasi) WasiThreadImpl else
  UnsupportedImpl;` where `UnsupportedImpl`'s methods call `@compileError("Unsupported operating system " ++
  @tagName(native_os))` ([std/Thread.zig](https://raw.githubusercontent.com/ziglang/zig/master/lib/std/Thread.zig)).
  The same trick with `@import("linux.zig")` per arm selects a *file*.
- **std OS layer.** `std.posix` "is more cross platform than using OS-specific APIs, however, it is lower-level and
  less portable than other namespaces such as std.fs and std.process"; its backing is one declaration:
  `pub const system = if (use_libc) std.c else switch (native_os) { .linux => linux, .plan9 => std.os.plan9,
  else => struct { pub const pid_t = void; pub const fd_t = void; … } }` — the fallback defines missing symbols
  as `void` so that unreferenced code still analyses ([std/posix.zig](https://raw.githubusercontent.com/ziglang/zig/master/lib/std/posix.zig)).
  Layers: `std.os.linux` / `std.os.windows` (raw), `std.c` (libc), `std.posix` (portable-ish), `std.fs`/`std.process`
  (portable).
- **Target model.** `std.Target { cpu, os, abi, ofmt, dynamic_linker }`; `Os.Tag` includes `freestanding, other,
  fuchsia, hermit, haiku, hurd, illumos, linux, plan9, rtems, serenity, dragonfly, freebsd, netbsd, openbsd,
  driverkit, ios, maccatalyst, macos, tvos, visionos, watchos, windows, uefi, ps4, ps5, emscripten, wasi, amdhsa,
  cuda, opencl, vulkan…`; `Cpu.Arch` has 60+ entries (`aarch64, aarch64_be, arm, armeb, avr, csky, hexagon,
  loongarch64, m68k, mips*, msp430, nvptx*, powerpc*, riscv32/64, …`); `Abi` (`none, gnu, gnueabihf, musl, msvc,
  android, eabi, eabihf, ilp32, simulator, ohos…`); **OS version ranges are part of the target**
  (`Os.VersionRange = union { none, semver, hurd, linux, windows: WindowsVersion.Range }`); helpers `ptrBitWidth()`,
  `cpu.has(family, feature)`, `isDarwin()`, `isMinGW()`, `isGnu()`, `isMusl()`, `stackAlignment()`
  ([std/Target.zig](https://raw.githubusercontent.com/ziglang/zig/master/lib/std/Target.zig)). Command line:
  `-target arch-os-abi`, `-mcpu <name>[+feat-feat]`, `zig targets` lists everything
  ([zig.guide cross-compilation](https://zig.guide/build-system/cross-compilation/)).
- **Exposure.** `@sizeOf`, `@bitSizeOf`, `usize/isize`; the whole `builtin`/`std.Target` value is ordinary data.
- (a) **No, by design.** "Lazy analysis is one of the core design premises of zig; it's going to be very difficult to
  change at this point. Lots of things rely on it." (andrewrk, [zig#2529](https://github.com/ziglang/zig/issues/2529),
  where the opener's typo "in a rarely tested code-path … took weeks before it was discovered"). The planned answer
  is *multibuilds*: tell the compiler "the complete set of targets / build flags that are supported by the project"
  and analyse them all, keeping "separate analyses per target while connecting them for diagnostics"
  ([zig#3028](https://github.com/ziglang/zig/issues/3028), open, milestone "urgent").
- (b) Expression, statement, declaration (`const X = if …`), file (`@import` in an arm), whole struct (Impl).
  Unusually uniform: it's all just values.
- (d) Excellent for both roles — one concept, no attribute language, no CI-only feedback loop except for laziness.
- (e) `asm` is target-specific; the idiom is `switch (builtin.cpu.arch) { .aarch64 => asm volatile(…), .x86_64 =>
  asm volatile(…), else => @compileError(…) }` (std uses exactly this in `std.os.linux` syscall shims).
- (f) Lazy analysis hides errors (#2529); `zig build` module imports "do not respect target OS"
  ([zig#20492](https://github.com/ziglang/zig/issues/20492)); the `void` fallbacks in `posix.zig` are a smell that
  exists only to keep unreferenced code analysable.

### 2.4 Go — `//go:build`, filename suffixes, `runtime.GOOS/GOARCH`

- **Mechanism.** File-level only. `//go:build` boolean expression ("must appear before the package clause"; "It is
  an error for a file to have more than one //go:build line") over terms: GOOS, GOARCH, `GOARCH.feature` (e.g.
  `amd64.v2`), `unix`, compiler (`gc`/`gccgo`), `cgo`, `go1.N`, custom tags, `ignore`
  ([cmd/go build constraints](https://pkg.go.dev/cmd/go#hdr-Build_constraints)). The old `// +build` was replaced
  because the new syntax "should be less error-prone"; gofmt migrates automatically
  ([Go 1.17](https://go.dev/doc/go1.17#go-build-lines)). Implicit constraints from file names `*_GOOS.go`,
  `*_GOARCH.go`, `*_GOOS_GOARCH.go` (and `.s` files). `unix` (Go 1.19) covers `aix, android, darwin, dragonfly,
  freebsd, hurd, illumos, ios, linux, netbsd, openbsd, solaris` ([Go 1.19](https://go.dev/doc/go1.19)).
- **Target model.** `GOOS`×`GOARCH` table (44 pairs incl. `js/wasm`, `wasip1/wasm`, `windows/arm64`), with per-arch
  feature levels: `GOAMD64=v1..v4`, `GOARM=5/6/7`, `GOARM64=v8.0…`, `GO386=softfloat|sse2`, `GORISCV64=rva20u64|
  rva22u64|rva23u64`, `GOPPC64=power8|9`, `GOWASM=satconv,signext` ([go.dev install/source](https://go.dev/doc/install/source#environment)).
- **Exposure.** `runtime.GOOS` "the running program's operating system target", `runtime.GOARCH`, `runtime.Compiler`
  ([runtime](https://pkg.go.dev/runtime)) — *runtime string constants*, so `if runtime.GOOS == "windows"` compiles
  both arms and both must type-check (which forces the referenced names to exist on every GOOS). `unsafe.Sizeof/
  Alignof/Offsetof` are "a Go constant if the type of the argument x does not have variable size"
  ([unsafe](https://pkg.go.dev/unsafe)). Internally `internal/goarch` has generated `zgoarch_<arch>.go` files:
  `PtrSize` "the size of a pointer in bytes … but as an ideal constant", `BigEndian` ([internal/goarch](https://pkg.go.dev/internal/goarch)).
- **std OS layer.** The `os` package is one API implemented by suffixed files: `file_unix.go`, `file_windows.go`,
  `file_plan9.go`, `file_wasip1.go`, `file_posix.go`, `exec_{linux,unix,windows,plan9,posix}.go`,
  `dir_{darwin,unix,windows,plan9}.go`, `dirent_{aix,dragonfly,freebsd,linux,netbsd,openbsd,solaris,wasip1}.go`,
  `pidfd_linux.go`/`pidfd_other.go`, … ([src/os](https://github.com/golang/go/tree/master/src/os)). Underneath,
  "Package syscall contains an interface to the low-level operating system primitives. The details vary depending
  on the underlying system… The primary use of syscall is inside other packages that provide a more portable
  interface to the system, such as os, time and net" ([syscall](https://pkg.go.dev/syscall)).
- **How the same API is enforced per OS.** Two ways. (1) By use: the shared files of `os` call e.g. `openFileNolog`,
  so each OS file must define it or that GOOS fails to compile. (2) By the API checker: `cmd/api` walks a
  `contexts` list of `build.Context{GOOS, GOARCH, CgoEnabled}` combinations and records features that appear in only
  some contexts with a suffix — `pkg syscall (windows-amd64), func …` — while features present in all contexts are
  recorded bare; the `api/go1.N.txt` files are frozen per release
  ([cmd/api/main_test.go](https://raw.githubusercontent.com/golang/go/master/src/cmd/api/main_test.go),
  [api/README](https://raw.githubusercontent.com/golang/go/master/api/README)).
- (a) **Yes, cheaply, but one target at a time**: `GOOS=windows GOARCH=arm64 go vet ./...` type-checks another
  target with no extra toolchain, because there is nothing to link and the std source is all there. But the editor
  sees one context: gopls "requires defining GOOS, GOARCH, and a set of build tags for the entire project", files
  outside it get "No packages found for open file" ([go#42028](https://github.com/golang/go/issues/42028), frozen;
  also [go#29202](https://github.com/golang/go/issues/29202), [go#68549](https://github.com/golang/go/issues/68549)).
- (b) File only. Anything smaller is a runtime `if` on `runtime.GOOS`.
- (d) Everyday user: excellent — "prefer the filename suffix … It reads at a glance in a directory listing"
  ([oneuptime](https://oneuptime.com/blog/post/2026-01-23-go-build-tags/view)). Library author: fine until the
  matrix grows (`dirent_*.go` ×9) and until a package's whole content is excluded ("build constraints exclude all
  Go files", [go#39398](https://github.com/golang/go/issues/39398)).
- (e) Assembly lives in separate `.s` files with the same suffix rules (`math_386.s`), never inline.
- (f) Excluded files are invisible to the compiler and to the editor (§6).

### 2.5 Swift — `#if os()/arch()/canImport()`, `@available`

- **Mechanism.** `#if … #elseif … #else … #endif` with platform conditions `os()` (macOS, iOS, watchOS, tvOS,
  visionOS, Linux, Windows), `arch()` (arm, arm64, i386, wasm32, x86_64), `swift()`/`compiler()` (version
  comparisons), `canImport(Module)`, `targetEnvironment(simulator|macCatalyst)`; combinable with `&&`, `||`, `!`.
  The crucial rule: "**Each statement in the body of a conditional compilation block is parsed even if it's not
  compiled**" — except under `swift()`/`compiler()` conditions, where "the statements are parsed only if the
  language or compiler version matches" ([TSPL Statements](https://raw.githubusercontent.com/swiftlang/swift-book/main/TSPL.docc/ReferenceManual/Statements.md)).
  `#if` blocks "must surround complete statements", which is why SE-0308 had to add `#if` around postfix member
  chains for SwiftUI ([SE-0308](https://github.com/swiftlang/swift-evolution/blob/main/proposals/0308-postfix-if-config-expressions.md)).
- **Availability (OS version) is a language feature.** `@available(platform version, *)` / full form
  `introduced:/deprecated:/obsoleted:/message:/renamed:/unavailable`, platforms `iOS, macOS, macCatalyst, watchOS,
  tvOS, visionOS` (+ `ApplicationExtension` variants) and `swift`; `*` = all other platforms
  ([TSPL Attributes](https://raw.githubusercontent.com/swiftlang/swift-book/main/TSPL.docc/ReferenceManual/Attributes.md)).
  Call sites are checked: "The compiler uses availability information in the SDK to verify that all of the APIs used
  in your code are available on the deployment target… Swift reports an error at compile time if you try to use an
  API that isn't available", guarded by `if #available(iOS 10, macOS 10.12, *) { … }`
  ([TSPL Control Flow](https://raw.githubusercontent.com/swiftlang/swift-book/main/TSPL.docc/LanguageGuide/ControlFlow.md)).
- **Exposure.** `MemoryLayout<T>.size/alignment/stride`; no first-class OS enum in the language (only `#if`).
- (a) Parsed, not type-checked. (b) Declaration and statement level, postfix-member chains since SE-0308; not
  arbitrary expressions. (c) Foundation/corelibs use `#if os(…)` heavily; SwiftPM can condition dependencies/settings
  with `.when(platforms:)`. (d) Familiar to C users; the "complete syntax" rule prevents the worst `#ifdef`
  abuses. (e) No inline asm in Swift. (f) `#if` mazes in Foundation; `canImport` drift.

### 2.6 Nim — `when defined()`, `system.hostOS`

- "The when statement is almost identical to the if statement with some exceptions": each condition "has to be a
  constant expression (of type bool)", "The statements do not open a new scope", and "**The statements that belong to
  the expression that evaluated to true are translated by the compiler, the other statements are not checked for
  semantics! However, each condition is checked for semantics.**" Examples: `when sizeof(int) == 2`, `when
  defined(windows)` ([Nim manual](https://nim-lang.org/docs/manual.html)). `hostOS` ∈ {"windows","linux","macosx",
  "freebsd","openbsd","netbsd","solaris","aix","android","ios",…}, `hostCPU` ∈ {"x86_64","i386","arm","arm64",…},
  `cpuEndian`, `sizeof` ([system](https://nim-lang.org/docs/system.html)). `-d:name` defines symbols.
- (a) No. (b) Statement, declaration, expression (`when` expression form). (d) Very ergonomic; strings as OS names
  invite typos (`hostOS == "macos"` is silently false). (e) `asm` under `when defined(amd64)`.

### 2.7 D — `version(...)`, `static if`, `debug`

- `version(Identifier)` / `version = Identifier;` / `version(unittest)`; `debug` / `debug(Identifier)` with
  "relaxed semantic checks"; `static if (constant)`. Rule: "Any DeclarationBlock or Statement that is not compiled
  in still must be syntactically correct" and "need only be syntactically correct. It does not have to be
  semantically correct". Predefined identifiers cover OS (`Windows, Win64, linux, OSX, iOS, FreeBSD, …, Posix, WASI,
  FreeStanding`), environment (`Cygwin, MinGW, CRuntime_*, CppRuntime_*`), CPU (`X86_64, AArch64, ARM, RISCV64, …`),
  `LittleEndian/BigEndian`, `D_LP64`, `D_BetterC`, `D_SIMD/AVX/AVX2`, `unittest`, `assert`, `none`, `all`
  ([D spec — Conditional Compilation](https://dlang.org/spec/version.html)). "Version identifiers defined in one
  module have no influence over other imported modules."
- **The deliberate restriction.** Only an identifier is allowed — no negation, AND, OR or XOR ("version algebra");
  Walter Bright: it is "clumsy and unattractive on purpose" and "meant to encourage thinking about versions in a
  positive manner", because `version(!Windows)`-style fallbacks make it "pointlessly difficult to add support for a
  new operating system"; the workaround is `version (A) version = AorB; version (B) version = AorB;`
  ([forum thread on `__traits(version)`](https://forum.dlang.org/thread/ntrnyewrxuaeiatrlhzl@forum.dlang.org), as
  reported by search summary; the rule itself is in the spec page above). This is the one design lesson from D worth
  carrying: **name positive capabilities, not negated platforms.**
- (a) Parsed, not checked. (b) Declaration and statement. (e) `asm` under `version(D_InlineAsm_X86_64)`.

### 2.8 Odin — `when ODIN_OS == …`, `#+build` tags, `_windows.odin` suffixes, `core:sys`

- `when` "is almost identical to the if statement" but each condition "must be a constant expression", the body
  "do[es] not create a new scope", "**The compiler checks the semantics and code only for statements that belong
  to the first condition that is true**", and "when statements are allowed at file scope" — the docs stress that
  unlike C's `#if` "in Odin, it is type checked" (meaning the condition and the taken arm)
  ([Odin overview](https://odin-lang.org/docs/overview/)). Built-ins: `ODIN_OS` (enum: `Unknown, Windows, Darwin,
  Linux, FreeBSD, OpenBSD, NetBSD, WASI, JS, Orca, Freestanding`), `ODIN_ARCH`, `ODIN_ENDIAN`, `ODIN_DEBUG`,
  `ODIN_TEST` ([base:builtin](https://pkg.odin-lang.org/base/builtin/)).
- **Files.** Suffix convention `foo_windows.odin`, `foo_linux_amd64.odin`, and `#+build linux, darwin` / `#+build
  !windows` tags before `package`. In `base/runtime`: `os_specific_{bsd,darwin,freestanding,js,linux,orca,wasi,
  windows}.odin`, `heap_allocator_{orca,other,unix,windows}.odin`, `entry_{unix,wasm,windows}.odin`,
  `procs_windows_amd64.{odin,asm}` ([base/runtime](https://github.com/odin-lang/Odin/tree/master/base/runtime));
  `os_specific_linux.odin` begins `#+private` and switches syscall numbers with `when ODIN_ARCH == .amd64 { SYS_write
  :: uintptr(1) } else when ODIN_ARCH == .arm64 { SYS_write :: uintptr(64) } …`
  ([os_specific_linux.odin](https://raw.githubusercontent.com/odin-lang/Odin/master/base/runtime/os_specific_linux.odin)).
  `core:sys` has `darwin, freebsd, info, kqueue, linux, llvm, orca, posix, unix, valgrind, wasm, windows`
  ([core/sys](https://github.com/odin-lang/Odin/tree/master/core/sys)); `core:sys/posix` "Targets glibc and musl
  compatibility" and uses `when ODIN_OS == .Darwin && ODIN_ARCH == .amd64 { INODE_SUFFIX :: "$INODE64" }`
  ([posix.odin](https://raw.githubusercontent.com/odin-lang/Odin/master/core/sys/posix/posix.odin)).
- **Imports cannot be conditional**; the maintainers' answer to "how to switch import library by platform" was
  the `*_<platform>.odin` file convention plus `#+build` tags ([Odin discussion #3438](https://github.com/odin-lang/Odin/discussions/3438)).
- (a) No (untaken `when` arms unchecked; tagged files excluded). (b) Statement, file-scope declaration, file.
  (f) `#+build`-tagged files were at one point "semantically checked even when targeting platform[s] that were
  excluded by that tag", unlike suffixed files ([Odin#2707](https://github.com/odin-lang/Odin/issues/2707), stale) —
  two mechanisms, two behaviours.

### 2.9 Hare — filename tagsets `+linux`, `-x86_64`, tagged directories, `rt`

- File name `name[tagset].ext`: "only included if all tags included (with +) in the tagset are present, and no tags
  excluded (with -) in the tagset are present" — `bar+linux.ha`, `bar+plan9.ha`, `bat-x86_64.ha`; subdirectories
  whose name "consists only of a tagset, e.g. '+linux' or '-x86_64'" are included the same way; `-T +foo-bar`
  edits the tag set; defaults shown by `hare version -v`
  ([hare-module(5)](https://manpages.ubuntu.com/manpages/stonking/man5/hare-module.5.html)). Cross-compiling:
  `hare build -a aarch64` "will cause the host architecture to be removed from the tag set, and the desired
  architecture added" ([Cross-compiling](https://harelang.org/documentation/usage/cross.html)). The `rt` module
  carries per-target linker scripts `rt/hare+x86_64.sc`, `rt/hare+aarch64.sc`
  ([Using Hare modules](https://harelang.org/documentation/usage/modules.html)).
- (a) No — untagged-for-this-target files are not read. (b) File and directory only. (c) `rt` (runtime, per
  OS/arch under tagged dirs) → `unix`/`linux` → `os`, `fs`. (d) Extremely simple; the whole mechanism is `ls`.
  (e) Assembly in tagged `.s` files. (f) Same as Go: exclusion is invisible; no checker across tags.

### 2.10 The "checked interface, several bodies" family: OCaml/dune, Ada/GNAT, Modula-2, Backpack, Kotlin

This family answers axis (a) differently: it doesn't try to type-check the *other* platform's body from this host;
it guarantees that **every body is checked against one declared interface**, so the *consumers* can never depend on
something a platform lacks.

- **OCaml + dune.** "If the interface file x.mli exists, the implementation x.ml is checked against the
  corresponding compiled interface x.cmi" ([OCaml manual — batch compilation](https://ocaml.org/manual/5.3/comp.html)).
  dune's `(select foo.ml from (lib -> foo.lib.ml) (!lib -> foo.nolib.ml) (-> foo.fallback.ml))` "will create
  <target-filename> by copying the file given by the first … case where all the literals evaluate to true", with a
  `(-> <file>)` fallback ([dune — library dependencies](https://dune.readthedocs.io/en/stable/reference/library-dependencies.html));
  the selected file is an ordinary module, so `foo.mli` constrains all alternatives. Selection is by *library
  availability*, and `enabled_if` handles OS/arch via the boolean language.
- **Ada / GNAT.** "A package_body shall be the completion of a previous package_declaration" ([ARM 7.2](https://www.adaic.org/resources/add_content/standards/22rm/html/RM-7-2.html));
  the spec is the interface and every body is checked against it. GNAT's own runtime is *one spec, many bodies
  chosen by the build*: `s-osinte.ads<libgnarl/s-osinte__linux.ads`, `s-osprim.adb<libgnat/s-osprim__posix.adb`,
  `a-intnam.ads<libgnarl/a-intnam__linux.ads` for Linux and `s-osinte.ads<libgnarl/s-osinte__mingw.ads`,
  `s-taprop.adb<libgnarl/s-taprop__mingw.adb` for Windows — "The members of each pair must be separated by a '<'"
  ([gcc/ada/Makefile.rtl](https://raw.githubusercontent.com/gcc-mirror/gcc/master/gcc/ada/Makefile.rtl)). Project
  files expose the same idea to users: `Naming` package `Spec`/`Body` (`Implementation`) attributes map a unit to a
  file, and scenario variables (`external("mode")` + `case … when …`) switch them
  ([GPR manager](https://docs.adacore.com/gprbuild-docs/html/gprbuild_ug/gnat_project_manager.html)). Target facts
  are constants in `package System`: `Storage_Unit`, `Word_Size`, `Memory_Size`, `Default_Bit_Order`, `Min_Int`,
  `Max_Int`, `type Address is implementation-defined` ([ARM 13.7](https://www.adaic.org/resources/add_content/standards/22rm/html/RM-13-7.html)).
- **Modula-2.** "A definition module, the interface portion, which contains only those parts of the subsystem that
  are exported" and "An implementation module, which contains the working code that is internal to the module";
  "no object from the outside is visible inside a module unless explicitly imported"
  ([Wikipedia — Modula-2](https://en.wikipedia.org/wiki/Modula-2)). The ancestor of the whole family.
- **Backpack (GHC/Cabal).** A signature file (`.hsig`) "specifies the signature of the module you want to
  parametrize over"; a package with unfilled signatures is *indefinite* and is instantiated by `mixins`;
  "instantiated packages are recompiled for each instantiation, which means you do not pay any runtime cost"
  ([Cabal — Backpack](https://cabal.readthedocs.io/en/latest/how-to-use-backpack.html);
  [paper](https://plv.mpi-sws.org/backpack/backpack-paper.pdf)). The most general form: the interface is a
  first-class thing, implementations are chosen in the build description, and the client is type-checked *once*
  against the signature.
- **Kotlin Multiplatform `expect`/`actual`.** Common code declares `expect fun`/`val`/`class`/`object`/`interface`/
  `typealias`/`annotation` with no body ("Expected declarations don't contain any implementation"); "Every expected
  declaration in the common source set has a matching actual declaration in every platform-specific source set" and
  actuals must share package and signature ("Mismatched declaration signatures" is an IDE/compiler error). The
  docs then say the important thing: "As a general rule, rely on standard language constructs wherever possible
  instead of using expected and actual declarations" — prefer "common interfaces with platform-specific
  implementations", because "With interfaces, you don't limit your design to one implementation per target
  platform. Also, it's much easier to substitute a fake implementation in tests"
  ([Kotlin — expect/actual](https://kotlinlang.org/docs/multiplatform/multiplatform-expect-actual.html)).

---

## 3. Cross-cutting comparison

| Language | Untaken alternative is… | Granularity | Target exposed as | Contract between alternatives | Other targets checked from one host? |
|---|---|---|---|---|---|
| C/C++ `#if` | not even parsed | any token span | vendor macros | none | no |
| Rust `#[cfg]` | parsed, stripped before name resolution | item / statement / field / arm / some exprs / module file (`cfg_attr path`) | key-value cfg set; `cfg!`; `size_of`; `core::arch` | by use only (std `sys`) | no (`cargo check --target` per target; CI matrix) |
| Zig comptime | parsed, not analysed (lazy) | expression → file (`@import` in an arm) | `@import("builtin")`, `std.Target`, `@sizeOf` | by use only (`Impl` switch; `void` fallbacks) | no (multibuilds proposed, #3028) |
| Go | excluded file not read | file | `runtime.GOOS/GOARCH` (runtime strings), `unsafe.Sizeof` (const), `internal/goarch` | by use + `cmd/api` contexts | yes, one GOOS/GOARCH per run (`go vet`), editor sees one |
| Swift `#if` | parsed, not compiled | declaration / statement / postfix chain | `#if os()/arch()`, `MemoryLayout`, `@available` | none | no |
| Nim `when` | condition checked, body not | statement / declaration / expression | `hostOS`, `hostCPU`, `cpuEndian`, `sizeof` | none | no |
| D `version` | parsed, not analysed | declaration / statement | predefined version identifiers, `D_LP64` | none | no |
| Odin `when` + tags | parsed, taken arm checked; tagged/suffixed files excluded | statement / file-scope decl / file | `ODIN_OS`, `ODIN_ARCH`, `ODIN_ENDIAN` (enums) | none (imports can't be conditional) | no |
| Hare tagsets | file not read | file / directory | tag set (`+linux +aarch64`) | none | no |
| OCaml/dune `select` | not built | module | `Sys.os_type`, `Sys.word_size` | `.mli` checked against every body | each body vs interface, yes |
| Ada/GNAT | not built | package body | `System.Word_Size`, `Default_Bit_Order` | spec checked against every body | each body vs spec, yes |
| Backpack | instantiated per mixin | package/module | n/a | `.hsig` signature | client checked once against signature |
| Kotlin expect/actual | compiled only for its target | declaration | `Platform` objects | expect vs actual signature match, all platforms must supply | yes: "every expected declaration … has a matching actual … in every platform-specific source set" |
| **عين today** | **loaded and type-checked in every build** (§1.2) | module (checker-bound name), backend body (`@مدمج`), whole-file overlay | `@حجم/@محاذاة/@إزاحة` only | comment only (§1.3) | **yes for bodies; no for the contract** |

Two observations fall out of the table:

1. Every *conditional* mechanism (rows 1–9) leaves the untaken alternative unchecked; every *interface* mechanism
   (rows 10–13) checks each alternative but never lets one function contain two platforms' code. Nobody has both,
   because "check the other platform's body" requires that body to be *typeable* on this host — i.e. the names it
   uses must exist here. عين is unusually close: the whole library is loaded on every build, so the names do exist.
2. Target facts are either untyped strings/macros (C, Nim, Go) or typed values (Zig `std.Target`, Odin enums,
   Ada `System`, Rust after `--check-cfg`). Typos are only caught in the typed camp.

---

## 4. Defining "the target" and exposing it to ordinary code

**Naming.** LLVM/clang triples `<arch><sub>-<vendor>-<sys>-<env>` (arch `x86_64, i386, arm, thumb, mips`; sub
`v5, v6m, v7a, v7m`; vendor `pc, apple, nvidia, ibm`; sys `none, linux, win32, darwin, cuda`; env `eabi, gnu,
android, macho, elf`; unknown parts default to "unknown") ([clang cross-compilation](https://clang.llvm.org/docs/CrossCompilation.html)).
Rust: triple + tier + JSON spec. Zig: `arch-os-abi` + `-mcpu` + OS *version range* inside the target. Go:
`GOOS/GOARCH` + per-arch level env vars (`GOAMD64=v3`, `GOARM64`, `GORISCV64=rva22u64`). Hare: a *set of tags*.
عين: `--هدف` strings `arm64|x64|سي|لينكس-arm64|…` (`سواق.عين:229`) — a flat list that already conflates OS, machine
and backend and cannot express "freestanding arm64" except through a second flag (`--بدون_نظام`).

**Dimensions that the survey shows matter** (union of Rust cfg keys, `std.Target`, D versions, Go env):
OS (incl. *none*), OS family (`unix`/`windows`/`wasm`), machine/arch, sub-arch/feature level (`v8.2-a`, `avx2`,
`rva22u64`), ABI/env (`gnu`/`musl`/`msvc`/`eabihf`), vendor (`apple`), pointer width, endianness, atomics available
per width, object format (`ofmt`), OS version range (Zig, Swift `@available`), and the non-target axes `test`,
`debug`, `panic strategy`, `libc linked` (`builtin.link_libc`), `single_threaded`.

**Exposure.** The good pattern is *ordinary constants of ordinary types*: Zig's `builtin` struct, Odin's
`ODIN_OS :: Odin_OS_Type.Linux`, Ada's `System.Word_Size`, Go's `goarch.PtrSize` "as an ideal constant", Rust's
`size_of::<usize>()`. Go's `runtime.GOOS` shows the wrong end: a runtime string, so an `if` on it compiles both
arms and the compiler cannot help you when a name is Windows-only. Swift's `@available` shows that *OS version* is
a separate, later concern with its own call-site checking.

---

## 5. Inline assembly per architecture

- **Rust**: `asm!`/`global_asm!`/`naked_asm!` are stable on x86/x86-64, ARM, AArch64/Arm64EC, RISC-V, LoongArch,
  s390x, PowerPC; "The compiler will emit an error if an assembly macro is used on an unsupported target"; syntax
  follows LLVM's assembler (Intel on x86 by default, `att_syntax` option; `.syntax unified` on ARM); options
  `pure, nomem, readonly, preserves_flags, noreturn, nostack, att_syntax, raw` — every use is under
  `#[cfg(target_arch = …)]` and typically wrapped in a per-arch function exposed by `cfg_if!`
  ([Reference — inline assembly](https://doc.rust-lang.org/reference/inline-assembly.html)).
- **Zig**: `asm volatile ("svc #0" : [ret] "={x0}" (-> usize) : [num] "{x8}" (n) … : "memory")`, chosen with
  `switch (builtin.cpu.arch)`; the untaken arm is never assembled (lazy analysis), the `else => @compileError`
  arm documents "unsupported".
- **C**: `__asm__` inside `#ifdef __aarch64__` … `#elif defined(__x86_64__)`; nothing checks the other arm.
- **Go/Hare**: assembly only in separate suffixed/tagged files.
- **عين today**: `@تجميع("…", مخرجات: […], مدخلات: […], يبوظ: […])` (`02-lexical.md:310`), `@بدون_مقدمة` needs an
  `@تجميع` body, and `@نداء(مقاطعة)` already has per-arch semantics (`04-semantics.md:393-394`). The library moved
  its syscall shim from seven `@تجميع` blocks to one `@مدمج` because the C backend cannot assemble
  (`خطة-لينكس.md:38-41`). Lesson: the C backend is a *fourth architecture* for asm purposes — any per-arch asm
  construct needs a "no asm available" arm, and the intrinsic route is the right answer for the handful of
  things every backend must provide.

---

## 6. Failure modes seen in practice

1. **Silent typos in the condition.** `#ifdef _WIN23`; Rust `#[cfg(feechure = "lion")]`, `#[cfg(windows = "unix")]`
   — code vanished with no diagnostic until `--check-cfg` (Rust 1.80, 2024); Nim/Go string comparisons
   (`hostOS == "macos"`) are false forever. Typed enums (Odin, Zig, Ada) do not have this failure.
2. **Dead-code rot / "works on my OS".** Zig #2529's typo "in a rarely tested code-path … took weeks"; Rust tier-3
   targets "may or may not work"; every conditional mechanism needs a CI matrix as its real checker
   (rustc-dev-guide CI jobs; Go's `cmd/api` contexts).
3. **Combinatorial explosion.** Rust `all(any(unix, target_os = "…"), not(target_env = "musl"))` trees; feature
   powersets need `cargo hack`; `libc`'s directory tree is eight levels deep. D forbids version algebra *on purpose*
   to stop `version(!Windows)` fallbacks from breaking the next OS port.
4. **Editor blindness.** rust-analyzer's `inactive-code`, gopls's "No packages found for open file" (go#42028,
   go#29202, go#68549): one configuration at a time, everything else is grey or wrong.
5. **Two mechanisms, two behaviours.** Odin's `#+build` tags vs `_linux` suffixes checked differently (#2707);
   Go's `// +build` vs `//go:build` needed gofmt to keep them in sync; Zig's build-system imports "do not respect
   target OS" (#20492).
6. **Shape-only checking.** Swift/D/Odin parse the untaken arm; Rust strips it after parsing; Zig doesn't analyse it.
   None of them notice a renamed function in the other arm.
7. **Placeholder implementations to keep the checker quiet.** Zig `posix.zig`'s `pid_t = void` fallback; Rust
   `sys/pal/unsupported`; these exist because "the interface" is implicit and consumers must still compile.
8. **Name pollution when everything is loaded.** عين's own `مضيف_` prefix (`ويندوز.عين:328-329`) is the symptom.
9. **Whole-file overlays drift.** `bootstrap/تراكب_لينكس` copies library modules; `خطة-لينكس.md:61` notes a test
   exists only to ensure the copies "مطابقة للمكتبة".

---

## 7. Recommendation for عين

### 7.1 The bar

Adopt as a language rule: **every alternative is name-resolved and type-checked in every build; only the selected
alternative is lowered.** This is what the checker already does for the OS modules (§1.2); the survey shows no
mainstream language offers it, and Zig's maintainers consider it important enough to plan "multibuilds" (#3028).
It is feasible for عين because (i) compilation is whole-program and the library is loaded whole
(`04-semantics.md:403`, `مدقق.عين:2658`), (ii) `افحص_اللي_محدش_وصله` already checks unreachable functions, and (iii)
per-target refusals happen at codegen by name (`خطة-لينكس.md:22-23`).

Corollary: **no token-skipping construct of any kind.** Not `#if`, not `@لو_هدف` that hides its body from the
checker. `نسّق` (the formatter) and the parser must see one grammar.

### 7.2 Two mechanisms, deliberately different in scope

**A. Swappable modules against a checked interface — for the OS layer, FFI-heavy code, and anything with a
different *set of names* per target.** This formalises `اربط_المضيف` and replaces the comment-enforced contract:

- The binding table moves out of the checker into the package manifest `عين.حزمة` (or a fixed file convention),
  so a user package can declare its own bound names, not just `نظام.مضيف` and `نظام.نواة_لينكس`.
- The compiler **compares the `عام` surfaces of all candidates as signatures** and errors on any difference, in
  every build. This is the smallest step (no new syntax; the checker already compares signatures for `طبّق … على`,
  see `مترجم/اختبارات/صفات/15_غلط_توقيع.عين`). A stronger step is an explicit interface module of body-less
  declarations (the grammar already accepts body-less `@مدمج` declarations, `مكتبة/README.md:423`) — the OCaml
  `.mli` / Ada spec / Modula-2 definition module / Kotlin `expect`. Kotlin's own advice applies: prefer this only
  where an ordinary `صفة` + a value cannot do the job (the OS layer is exactly that place: no allocator yet, no
  vtable wanted at the bottom of the runtime).
- Candidates stay loaded and checked on every host (today's behaviour). The bound name gets a proper namespace so
  candidates' public names don't need the `مضيف_` prefix; the *unselected* candidates' names must not be reachable
  by ordinary imports (this fixes §1.4 and the module-shadowing class of bugs).
- Cost: one extra pass comparing surfaces; scaling is linear in the number of candidates.

**B. A target-`لو` on target constants — for leaf differences inside one function (a syscall number, a path
separator, one asm block).** Not an attribute, not a new keyword: an ordinary `لو`/`والا لو`/`والا` whose condition
is a compile-time constant of a target type, with four rules:

- R1. Both arms are parsed, name-resolved and type-checked (unlike Nim/Odin/D/Swift/Rust/Zig).
- R2. The false arm is dropped **before lowering**, so a `بره "kernel32"` call or an arm64 `@تجميع` in it never
  reaches the ELF writer or the x64 encoder. (Codegen-level refusals such as «بره مالوش مكان في صورة ثابتة» stay as a
  safety net for code *outside* a target-`لو`.)
- R3. `@خطأ_ترجمة("…")` (Zig `@compileError`) fires only when its arm is *selected*, never when merely checked —
  the one construct exempt from R1's spirit, because its whole purpose is "this target is unsupported".
- R4. Allowed at file scope for declarations (Odin's file-scope `when`), so a per-target `ثابت` or `نوع` can be
  chosen without a second module. Alternatives at file scope must declare the same names (so consumers type-check
  once) — which is rule A in miniature.
- Because target constants are typed enums, condition typos are compile errors by construction (no `--check-cfg`).
- Follow D's lesson in the *library*, not the grammar: publish positive capability constants (`هدف.فيه_نظام`,
  `هدف.فيه_libc`, `هدف.فيه_ذرّيات_٦٤`) so code asks "is there a filesystem?" rather than "is this not Windows?".

**C. Target facts as compile-time constants — a compiler-supplied module, no preprocessor.** The driver already
knows `هدف_لينكس`, `هدف_x64`, `بدون_نظام`, `هدف_سي` (`مدقق.عين:609-619`, `سواق.عين:94-99`); expose them as `ثابت`s of
payload-less unions in a module the compiler synthesises (Zig `@import("builtin")`, Go `internal/goarch`, Ada
`System`), evaluated by the existing `ثابت` evaluator (`04-semantics.md:326`). Minimum set, from §4: OS, OS family,
machine, pointer width (`@حجم(مقاس)` already), endianness, "with OS / freestanding", backend (machine vs C),
`libc` linked (macOS will need it: `لينكس.عين:7-8`), atomics widths; leave slots for sub-arch features and OS
version. Keep test-ness *out* of it (`@اختبار` / `عين اختبر` is orthogonal, `04-semantics.md:423`).

**D. Selection lives in one place.** Do not add Go/Hare-style filename tags for ordinary modules: `+linux` and
`-x86_64` are ASCII punctuation glued to Arabic names (a bidi hazard the project already lives with in
`لينكس_arm64.عين`), the excluded file is invisible to the checker, and a typo in the tag drops the file silently
(Go's "build constraints exclude all Go files"). If a naming convention is wanted for candidate files, make it
purely informational and require the manifest entry.

**E. `--كل_الأهداف` (check all targets).** With A–C, "checked from one host" still has one gap: values that are
only wrong on another target's *facts* — a `ثابت` that overflows at 32-bit pointer width, an array sized by
`@حجم(مقاس)`. Because the checker is fast and whole-program, offer a mode that reruns checking once per declared
target with its own constants (Zig #3028's multibuild, but N sequential passes, no new machinery). Cheap to add,
and it is the honest answer to "is this code really portable?".

**F. Inline asm and intrinsics.** User code: `@تجميع` under a target-`لو` with an `@خطأ_ترجمة` else-arm (R2 keeps
the C backend from seeing it). Language/library plumbing that every backend must supply: `@مدمج` body-less
declarations, as `نداء_نظام` already is. Don't invent a third route.

**G. OS-version availability.** Nobody in the survey except Swift (and Zig's version range in the target) models
it; عين targets raw syscalls and `kernel32`, so this can wait. Reserve an attribute shape (`@متاح(...)`) and do
nothing else in year one.

### 7.3 The trade-off, stated plainly

| | Swappable modules vs. a checked interface (A) | Per-item target-`لو` (B) |
|---|---|---|
| Fits when | the *set of names* differs per target (`kernel32` vs `svc`), or a whole data layout differs (`stat`) | one value, one instruction, one branch differs |
| Checking | each body vs the interface, always; consumers checked once | both arms always (R1); consumers see one type |
| Ergonomics — user | `هات نظام.مضيف`, never sees the split | reads like an `if` |
| Ergonomics — library author | one file per target, duplicated skeletons (Go's `dirent_*.go` ×9) | inline, but D's lesson: it multiplies into `والا لو` chains |
| Failure mode | lowest-common-denominator interfaces; forgotten body found by the surface check, not by luck | drift between arms; combinatorial `و`/`أو` conditions |
| Testing | a fake candidate for tests (Kotlin's argument for interfaces) | none |
| Precedent in عين | `اربط_المضيف`, `--تراكب`, `@مدمج` | none (deliberately, `خطة-لينكس.md:27`) |

Recommendation: A is mandatory (it exists; give it teeth). B is a convenience that becomes safe *only because* of
R1+R2 and because A guarantees the names exist everywhere; without A, B degenerates into Nim's `when`. If the design
phase wants to ship one thing first, ship A's surface check and C's constants; B and E can follow.

---

## 8. Syntax sketches

### 8.1 From the survey (verbatim shapes)

```rust
// Rust — item-level attribute, and module-file selection through cfg_attr(path)
#[cfg(all(unix, target_pointer_width = "32"))] fn on_32bit_unix() {}
#[cfg_attr(target_os = "linux", path = "linux.rs")]
#[cfg_attr(windows, path = "windows.rs")]
mod os;
cfg_select! { unix => { fn foo() {} } target_pointer_width = "32" => { fn foo() {} } _ => { fn foo() {} } }
```

```zig
// Zig — implementation chosen by a comptime value; unsupported arm is a compile error only if reached
const Impl = if (native_os == .windows) WindowsThreadImpl
    else if (use_pthreads) PosixThreadImpl
    else if (native_os == .linux) LinuxThreadImpl
    else UnsupportedImpl;
fn unsupported(_: anytype) noreturn { @compileError("Unsupported operating system " ++ @tagName(native_os)); }
```

```go
// Go — file-level only
//go:build linux && (amd64 || arm64)
package os          // or: file_windows.go, dirent_linux.go, math_386.s
```

```swift
// Swift — parsed even when not compiled; OS version is a checked attribute
#if os(Linux) || os(Windows)
  …
#endif
@available(macOS 10.12, *) func f() {}
if #available(iOS 10, macOS 10.12, *) { … } else { … }
```

```nim
when defined(windows): …         # body not semantically checked
elif hostOS == "linux": …
```

```d
version (linux) { … } else version (Windows) { … }     // no `||`: version(A) version = AorB;
```

```odin
when ODIN_OS == .Windows { … } else when ODIN_ARCH == .arm64 { … }   // taken arm only
#+build linux, darwin        // file tag; or foo_windows.odin
```

```
Hare:  platform+linux.ha   platform+freebsd.ha   bat-x86_64.ha   rt/+linux/   rt/hare+aarch64.sc
OCaml: (select foo.ml from (lib -> foo.lib.ml) (-> foo.fallback.ml))   ; foo.mli checks every one
Ada:   s-osinte.ads<libgnarl/s-osinte__linux.ads   s-osinte.ads<libgnarl/s-osinte__mingw.ads
```

```kotlin
// Kotlin — declaration-level contract, one actual per platform, all required
expect fun platformName(): String                 // commonMain
actual fun platformName(): String = "Linux"       // linuxMain (compile error if any platform lacks it)
```

### 8.2 Adapted for عين (sketches only — names are placeholders for the design phase)

**C. Target constants (compiler-supplied module `هدف`).**
```
هات هدف

// كلها ثوابت وقت الترجمة من أنواع اتحاد بلا حمولة — الخطأ الإملائي خطأ ترجمة
ثابت النظام:    نظام_تشغيل   // يا ويندوز يا لينكس يا ماك يا مفيش
ثابت العائلة:   عائلة        // يا ويندوز يا يونكس يا ويب يا مفيش
ثابت الآلة:     آلة          // يا آرم٦٤ يا إكس٦٤ يا …
ثابت البايتات:  ترتيب_بايتات // يا الصغير_الأول يا الكبير_الأول
ثابت عرض_المؤشر: مقاس = @حجم(مقاس) * ٨
ثابت فيه_نظام:  منطقي        // مش --بدون_نظام
ثابت الخلفية:   خلفية        // يا آلة يا سي
ثابت فيه_libc:  منطقي        // ماك لاحقاً
```

**B. Target-`لو` (R1–R4).**
```
دالة فاصل_المسار(): نص {
    لو هدف.النظام == ويندوز { رجّع "\\" }        // بتتفحص دايماً؛ بتتخفّض بس لو اتاختارت
    والا { رجّع "/" }
}

عام دالة نداء_نظام(رقم: ص٦٤، أ: ص٦٤، …): ص٦٤ {
    لو هدف.الآلة == آرم٦٤ {
        رجّع @تجميع("svc #0"، مخرجات: [x0]، مدخلات: [x8: رقم، x0: أ، …]، يبوظ: [x1، …])
    } والا لو هدف.الآلة == إكس٦٤ {
        رجّع @تجميع("syscall"، …)
    } والا {
        @خطأ_ترجمة("نداء النظام مالوش تجميع على الخلفية دي")   // بيتنفّذ بس لو الفرع ده اتاختار
    }
}

// على مستوى الملف (R4): الفرعين لازم يعرّفوا نفس الأسامي
لو هدف.الآلة == آرم٦٤ { عام ثابت ن_write: ص٦٤ = ٦٤ }
والا                { عام ثابت ن_write: ص٦٤ = ١ }
```

**A. Bound modules with a checked surface (manifest form — smallest step).**
```
// عين.حزمة
[وحدات_بالهدف]
نظام.مضيف       = { ويندوز: نظام.ويندوز، لينكس: نظام.لينكس }
نظام.نواة_لينكس = { آرم٦٤: نظام.لينكس_arm64، إكس٦٤: نظام.لينكس_x64 }
// قاعدة المدقق: كل المرشّحين بيتحمّلوا ويتفحصوا في كل بناء، وسطحهم العام لازم يتطابق
// بالتوقيع — وإلا «سطح مختلف: `مضيف_افتح` في `نظام.لينكس` بس»
```

**A′. The same with an explicit interface module (stronger, more syntax).**
```
// نظام/مضيف.عين — واجهة: تصريحات من غير أجسام (زي @مدمج النهارده)
عام ثابت مضيف_أقصى_مسار: مقاس
عام دالة مضيف_افتح(مسار: نص، للكتابة: منطقي): مقاس والا ط٣٢
عام دالة مضيف_اقرا(مقبض: مقاس، هدف: []بايت): مقاس والا ط٣٢
// … والمنفّذين بيتسمّوا في عين.حزمة زي فوق؛ كل منفّذ بيتفحص ضد الواجهة دي في كل بناء
```

What each sketch buys, against the bar of §7.1: A/A′ turn the comment at `ويندوز.عين:326-327` into a check; B lets
the seven-`@تجميع` layer come back for user code without a C-backend problem (R2); C removes the need for the
`--تراكب` copy of `منصة.عين` once stage 0 is retired (one file, one target-`لو` around the `بره`/`svc` parts — or
better, A with two candidates); E catches the pointer-width class of bugs from one host.

---

## 9. Open questions for the design phase

1. Is the surface check (A) done as *signature equality of `عام` items across candidates*, or via an explicit
   body-less interface module (A′)? The first needs no grammar; the second gives documentation and lets a candidate
   export extra private helpers freely.
2. Namespace of unselected candidates: are their `عام` names invisible outside the bound name (recommended), and
   does that need a manifest rule or a module attribute?
3. Should R4 (file-scope target-`لو`) exist at all, or is "different declarations per target ⇒ use A" the cleaner
   rule? Odin allows it; OCaml/Ada/Kotlin do not.
4. Exact `هدف` constant set and Arabic names; whether `الخلفية == سي` is a target fact or a separate axis; whether
   `بدون_نظام` becomes `النظام == مفيش` (Rust `target_os = "none"`, Zig `.freestanding`, D `FreeStanding`).
5. Whether `@خطأ_ترجمة` is the only construct exempt from "both arms checked", and how it interacts with
   `--كل_الأهداف`.
6. Whether target-`لو` conditions may mix with runtime conditions (Zig allows `(comptime a) and b`; the answer
   affects R2's "drop before lowering").
7. Sub-arch features (`v8.2-a`, `avx2`) and OS versions: deferred, but the `هدف` module should have room.
