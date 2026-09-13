# R2 — Threads and shared-memory concurrency for عين

Research report for the design phase. Date: 2026-09-13. Scope: how a systems language with **no runtime scheduler, no GC, no hidden allocation, no exceptions and (year one) no borrow checker** should expose threads, so that the result is expressive, modern, user-friendly and powerful — and still maps onto kernels, RTOSes and bare-metal boards. Every عين identifier, keyword and file name is kept verbatim; repo claims carry `file:line`; research claims carry URLs.

---

## 0. Executive summary

1. **The spec's sketch is directionally right and shape-wrong.** `خيوط` is a library over intrinsics (`docs/spec-en/04-semantics.md:442-444`), which is the correct posture (Hare shows the *no-threads-at-all* alternative is a scope decision, not a safety win). But the sketched API (`docs/spec-en/07-stdlib-core.md:222-235`) violates the language's own "no hidden allocation" rule (`خيوط.شغّل(ف)` names neither a stack nor an allocator), makes the user do join bookkeeping by hand (`docs/spec-en/05-samples.md:1050-1052` loops over `عمال` calling `استنى`), has a non-owning `قفل` (the 2010 mistake every modern language reversed), has no select, no cancellation, no `اكتساب_إطلاق` ordering, and its `مجموعة` (structured scope) is a footnote instead of the front door.

2. **Nothing in "modern and user-friendly" requires a runtime.** Structured scopes (Rust `thread::scope`, Trio nurseries, Java `StructuredTaskScope`, Swift task groups), owning locks (`Mutex<T>`), channels with select (crossbeam, Go), cooperative cancellation tokens (C++20 `stop_token`, Swift), parallel iterators over a work-stealing pool (rayon), lazy statics (`LazyLock`), thread-locals — all of these are library types over OS threads plus atomics. What *does* need a runtime is green threads / goroutines / actors-with-executors, and the spec already excludes those.

3. **What needs ownership (year two) is narrower than the spec says.** `ابعت`/`شارك` as *structural* marker traits (Rust's auto traits) are a recursive type predicate, not a borrow checker; they can be year one. What genuinely needs year two is: use-after-move of values sent through a channel, mutable by-reference capture in scoped threads, and a lock guard's `&ت` outliving `سيب()` inside one frame.

4. **Thread creation without hidden allocation has three known-good shapes**, and عين should offer two of them: *caller supplies the stack* (Zephyr `k_thread_create`, FreeRTOS `xTaskCreateStatic`, CMSIS `osThreadAttr_t.stack_mem`, Zig's own `mmap` mapping) and *caller names the allocator* (the language's existing `&أي مخصص` convention). The closure environment (`ياخد` captures) travels by value inside a caller-owned `خيط` control block placed at the top of the new stack — no boxing (Rust boxes twice and `Arc`s once per spawn; Zig's Windows path even allocates on the process heap).

5. **The OS substrate is fully implementable from the existing toolbox.** Windows: `CreateThread` + `WaitOnAddress`/`SRWLOCK`/`CONDITION_VARIABLE` (all `kernel32`, no CRT) + PE `.tls` directory; Linux: `clone`/`clone3` with `CLONE_SETTLS|CLONE_CHILD_CLEARTID`, `mmap`'d stacks with a guard page, `futex`, `sched_getaffinity`, and a hand-laid PT_TLS block (variant I on aarch64, variant II on x86-64); macOS: `pthread_create` through `libSystem`, because raw thread syscalls are private and Apple breaks them. The arm64 inline assembler already encodes `ldaxr/stlxr/ldar/stlr/dmb/isb/wfe/sev/yield` (`مترجم/تجميع.عين:2229-2236, 2122-2125, 2055-2060`), so a kernel spinlock is writable today; the `@ذرّي_*` intrinsics the spec promises for "stage 1" are **not implemented anywhere** (grep of `مترجم/`, `bootstrap/ain`, `مكتبة/` finds `ذرّي` only in the assembler's section comments).

6. **Recommended design (section 10):** make `مجموعة` (a nursery that joins, cancels and propagates the first failure) the primary API; `شغّل_على`/`شغّل` for unstructured threads with explicit stack or allocator; owning `قفل[ت]` with a closure form `بـ`; `قناة[ت]` with caller-supplied buffer and a ready-index `اختار`; `طلب_وقف` cancellation; `ذرّي[ت]` with five orderings; `مرة_واحدة`/`كسول[ت]`; `@محلي_للخيط` with constant initializers only; `عدد_المعالجات()`; `لكل_متوازي` and `مجمّع` on top of `مجموعة`. Kernels and single-core boards get the same method names over `نواة.قفل_دوّار` and `نواة.قسم_حرج` (IRQ masking with saved state), and Cortex-M0+ gets a per-target atomics strategy because it has no `ldrex/strex`.

---

## 1. Where the repo stands today (evidence)

**Language commitments that bind the design**

- Memory model, year one: explicit allocators as values, `بعدين` for cleanup; no borrow checker, no RAII, no ARC — with the reasons spelled out (`docs/spec-en/04-semantics.md:305`; roadmap D-2 `docs/roadmap-en.md:709-716`). Data races are explicitly *unchecked* in year one (`docs/spec-en/04-semantics.md:357`).
- Closures: by-reference captures cannot escape the frame — "passing it to a thread is a compile error (a syntactic check)" (`docs/spec-en/04-semantics.md:258`, `:271`); `ياخد(…)` captures by value and such a closure may escape; the environment lives inside the closure value, and boxing is explicit via `صندوق[ت].جديد(مخ، …)` (`docs/مواصفة/٠٤-الدلالة.md:279`). The checker's diagnostic hint already says it: `مترجم/مدقق.عين:1495` — "امسك اللي محتاجاه بالقيمة بـ«ياخد(…)» عشان تقدر تخرجها"; the escape check is at `مترجم/مدقق.عين:11429`.
- Globals must be initialised by a folded constant (`docs/spec-en/04-semantics.md:271`) — so every synchronisation type must have a **constant initial state** (zero = unlocked), the way `SRWLOCK_INIT`/`CONDITION_VARIABLE_INIT` and futex words are zero.
- Traps and `وقّف` terminate immediately without running `بعدين` (`docs/spec-en/04-semantics.md:462`) — there is no unwinding, so *lock poisoning has nothing to detect*.
- Fences and volatile exist and are implemented: `@حاجز(قراءة|كتابة|كامل|مترجم)` → `dmb ishld/ishst/ish`, `mfence` on x64 (`docs/spec-en/04-semantics.md:344`; `مترجم/مولّد.عين:8824-8830`, `مترجم/مدقق.عين:10433-10446`, `مترجم/مرمّز.عين:1345`); `@اكتب_متقلب` (`:346`); `@تجميع` with `يبوظ: ["memory"]` and `@بدون_مقدمة` (`:344`).

**What the spec promises for concurrency**

- `docs/spec-en/04-semantics.md:442-444` (§21, mirrored at `docs/مواصفة/٠٤-الدلالة.md:466`): "Nothing in the language." Stage 1 intrinsics `@ذرّي_اقرا(م، ترتيب)`, `@ذرّي_اكتب`, `@ذرّي_زوّد` (fetch-add), `@ذرّي_بدّل_لو` (CAS returning old) on `*ت` of integer/pointer type, orderings `مرتاح`/`اكتساب`/`إطلاق`/`متتابع`, lowered to `ldaxr/stlxr`/`ldadd` and `lock`-prefixed ops; memory model "C11's/LLVM's, no more and no less"; year-two library `ذرّي[ت]`, `قفل`, `إشارة`, `قناة[ت]`, `خيوط.شغّل`/`خيط.استنى` over `CreateThread`; year-two `ابعت`/`شارك` marker traits checked at `خيوط.شغّل`; `async`, if ever, "a pure compile-time state-machine transform with user-supplied executors"; "No green threads, no runtime scheduler."
- `docs/spec-en/07-stdlib-core.md:222-235` (§9 table): `خيوط.شغّل(ف)` → `خيط والا مشكلة_خيط`, `ف` must `ياخد`; `خيط.استنى(ده)`; `خيوط.قناة[ت].جديد(مخ، سعة)`; `قناة.ابعت/استلم/اقفل`; `خيوط.قفل.جديد()`/`امسك(): ماسك`/`ماسك.سيب()`; `خيوط.إشارة` with `استنى`/`نبّه`/`نبّه_الكل`; `خيوط.ذرّي[ت].جديد(ق)` with `.اقرا() .اكتب(ق) .زوّد(ن) .بدّل_لو(قديم، جديد)` + optional trailing ordering; `خيوط.مجموعة(ف)` "structured scope: all spawned threads join before it returns"; kernels get `نواة.قفل_دوّار`, `نواة.امنع_المقاطعات`.
- `docs/spec-en/05-samples.md:1032-1062` (§22 sketch): two `شغّل` calls with `ياخد(ق)`, a manual `لكل ع في عمال { ع.استنى() }` join loop, `بعدين ق.اقفل()`, `{ خلي ماسك = قفل.امسك() ؛ بعدين ماسك.سيب() ؛ }`.
- `docs/spec-en/02-lexical.md:296` lists `@محلي_للخيط` among attributes; `:311` lists the four atomics intrinsics as "stage 1".

**What is actually implemented**

- **Atomics intrinsics: none.** `grep -rln "ذري\|ذرّي" مترجم/*.عين مترجم/خلفية bootstrap/ain مكتبة/` hits only `مترجم/تجميع.عين:20,2228`, `مترجم/مرمّز.عين:1198-1200`, `مترجم/مفكّك.عين` — the assembler's "الوصول الذري" section. No `@ذرّي_*` in `مترجم/مدقق.عين`, no `@محلي_للخيط` anywhere.
- **arm64 assembler/encoder already has the building blocks:** `ldxr/ldaxr/stxr/stlxr` (`مترجم/تجميع.عين:2229-2232`), `ldar/stlr` (`:2235-2236`), `dmb/dsb` (`:2122-2125`), `isb` (`:2060`), `yield/wfe/wfi/sev` (`:2055-2058`), and the system registers `tpidr_el0/tpidrro_el0/tpidr_el1` (`:219-221`). The encoder comment at `مترجم/مرمّز.عين:1200` says it: "تحميل/تخزين حصري ومكتسب/محرَّر — أساس أي قفل".
- **Windows imports** (`مكتبة/نظام/ويندوز.عين:8-59`): `GetStdHandle, WriteFile, ReadFile, CreateFileW, CloseHandle, GetFileSizeEx, DeleteFileW, GetFileAttributesW, VirtualAlloc, VirtualFree, ExitProcess, GetLastError, GetCommandLineW, QueryPerformanceCounter, Sleep, IsDebuggerPresent, GetConsoleMode, WriteConsoleW` — no thread or sync function yet. The extern form is `عام بره "kernel32" { @اسم("…") @نداء(سي) دالة … }` (`ويندوز.عين:7-12`), and every such call must be inside `على مسؤوليتي` (`ويندوز.عين:3`).
- **Linux syscall tables** (`مكتبة/نظام/لينكس_arm64.عين:40-59`, `مكتبة/نظام/لينكس_x64.عين:34`): `ن_clone` (220 / 56), `ن_exit` (93), `ن_exit_group` (94), `ن_mmap` (222), `ن_munmap` (215) exist; **no** `futex`, `clone3`, `set_tid_address`, `sched_getaffinity`, `mprotect`. Raw syscall helpers `نداء٠…نداء٦` come from `نظام.نواة_لينكس` (`مكتبة/نظام/لينكس.عين:24-28`). The module header already records the macOS reality: "وماك حكاية تانية — هناك `libSystem` إجبارية" (`لينكس.عين:7-8`).
- **PE stack reserve** defaults to 8 MiB (`مترجم/ملف_تنفيذي.عين:152`, `:816`, `:1483`; CLI `--مكدس=` at `docs/spec-en/07-stdlib-core.md:239`). Every `CreateThread` with `dwStackSize = 0` inherits this reservation (see §7.1).
- **x18 is already reserved** as the Windows TEB register (`مترجم/مرمّز.عين:87`).
- **Kernel** (`نواة/بداية.عين`): `wfi` at `:234`, GIC/timer setup at `:386-436`; no lock or IRQ-mask primitive yet.
- **Allocator trait** (`مكتبة/ذاكرة.عين:16-27`): `عام صفة مخصص { احجز_خام, كبّر_خام, سيب_خام }` with typed helpers `احجز[ت]`, `احجز_واحد[ت]`, `سيب[ت]`; containers carry `&أي مخصص` (`مكتبة/قايمة.عين:5-16`).
- **Roadmap**: milestones run M0–M10 (`docs/roadmap-en.md:99-603`); M10 is the optimizer. There is no milestone for `خيوط`; nothing in the roadmap mentions threads beyond the TEB/ABI risk note (`docs/roadmap-en.md:825`).

---

## 2. Survey notes (what each design does, and what it teaches عين)

### 2.1 Rust

- **`thread::spawn` / `JoinHandle`**: unjoined threads are detached; "When the main thread of a Rust program terminates, the entire program shuts down, even if other threads are still running" ([std::thread](https://doc.rust-lang.org/std/thread/index.html)). Default stack 2 MiB on Tier-1 platforms, overridable by `Builder::stack_size` or `RUST_MIN_STACK` ([same page](https://doc.rust-lang.org/std/thread/index.html); `Builder` doc: "The actual stack size may be greater than this value if the platform specifies a minimal stack size" — [Builder](https://doc.rust-lang.org/std/thread/struct.Builder.html)). `Builder::spawn` returns `io::Result` instead of panicking on OS failure; `name` becomes the OS thread name where supported.
- **Hidden allocations per spawn** (current `library/std/src/thread/lifecycle.rs`, fetched 2026-09-13): `let thread = Thread::new(id, name)` (an `Arc`), `Arc::new(Packet { … })` for the result slot, `Box::into_raw(Box::new(rust_start))` for the closure, `Box::new(ThreadInit { … })` for the trampoline, then `imp::Thread::new(stack_size, init)?` — three heap objects plus the OS stack. `join` is `self.native.join(); Arc::get_mut(&mut self.packet)…result.take()`. This is the model عين must *not* copy.
- **Scoped threads** (`thread::scope`, 1.63): the pre-1.0 `thread::scoped` returned a `JoinGuard` whose `Drop` joined; leaking the guard (`mem::forget`, `Rc` cycles) let the thread outlive the borrowed frame — the "Leakpocalypse" ([rust-lang/rust#24292](https://github.com/rust-lang/rust/issues/24292), [rust.cologne](https://rust.cologne/2022/08/24/avoiding-leakpocalypse.html)). The fix is *structural*: "all unjoined threads will be automatically joined at the end of the scope", the closure-based `scope()` joins before returning and "propagates unhandled panics from child threads" ([RFC 3151](https://rust-lang.github.io/rfcs/3151-scoped-threads.html), [Rust 1.63 announcement](https://blog.rust-lang.org/2022/08/11/Rust-1.63.0/)). **Lesson for عين:** a language without guaranteed destructors (عين has none at all) must make the scope a *function that joins*, never a value whose cleanup joins.
- **`Send`/`Sync`**: "A type is Send if it is safe to send it to another thread. A type is Sync if it is safe to share between threads (T is Sync if and only if &T is Send)." They are auto-derived from the fields, unsafe to implement, and the exceptions are raw pointers, `UnsafeCell`/`Cell`/`RefCell` (not `Sync`), `Rc` (neither) ([Nomicon](https://doc.rust-lang.org/nomicon/send-and-sync.html)). What they *prevent* is exactly: sending a non-atomic refcount or a single-threaded cell to another thread, and sharing interior mutability without a lock. What they do *not* prevent by themselves is a dangling reference — that is the borrow checker's job (`'static`/`'scope` bounds on `spawn`).
- **`Mutex<T>` owns its data**; `lock()` returns a guard that derefs to `T` and unlocks on drop; `Mutex::new` is `const` (1.63) so statics work. **Poisoning**: "a mutex becomes poisoned if it recognizes that the thread holding it has panicked"; `lock()` returns `LockResult`, `PoisonError::into_inner` recovers ([Mutex](https://doc.rust-lang.org/std/sync/struct.Mutex.html)). The std team is adding `std::sync::nonpoison` and discussing making it the edition-2027 default ([rust-lang/rust#149359](https://github.com/rust-lang/rust/issues/149359), tracking [#134645]); the counter-argument is at [sunshowers, "In defense of lock poisoning"](https://sunshowers.io/posts/on-poisoning/). For عين the question is moot: traps do not unwind.
- **`RwLock`, `Condvar`, `mpsc`**: std `mpsc` has *no select* ([crossbeam select doc](https://docs.rs/crossbeam-channel/latest/crossbeam_channel/macro.select.html): "The Rust standard library's channel implementation lacks a built-in selection mechanism"); crossbeam's `select!` picks uniformly at random among ready cases (`select_biased!` for order), with `recv`/`send`/`default(timeout)` cases, and a `Select` struct for dynamic case lists.
- **Atomics** with `Ordering::{Relaxed, Acquire, Release, AcqRel, SeqCst}`; `OnceLock` (1.70) and `LazyLock` (1.80) — "A value which is initialized on the first access … can be used in statics"; an initializer panic poisons it permanently ([LazyLock](https://doc.rust-lang.org/std/sync/struct.LazyLock.html)). `thread_local!` gives a `LocalKey<T>` with lazy per-thread init, `const { … }` fast path, and destructor caveats at thread exit ([thread_local!](https://doc.rust-lang.org/std/macro.thread_local.html)).
- **rayon**: `par_iter`, `join` ("potentially runs them in parallel"), `scope`, `ThreadPoolBuilder{num_threads, stack_size}`, work-stealing; "guarantees data-race free executions" by requiring `Send`/`Sync` ([rayon](https://docs.rs/rayon/latest/rayon/)).
- **`available_parallelism`**: Linux honours `sched_getaffinity` *and* cgroup CPU quotas; Windows counts only the current processor group (max 64) unless you are group-aware; not cached, "an approximation" ([available_parallelism](https://doc.rust-lang.org/std/thread/fn.available_parallelism.html)).

### 2.2 C++ (C++11 memory model, C++20 threads, C++26 execution)

- Memory model: six `memory_order`s; "An atomic operation A that performs a release operation on an atomic object M synchronizes with an atomic operation B that performs an acquire operation on M…"; "There is a single total order S on all memory_order::seq_cst operations, including fences" ([[atomics.order]](https://eel.is/c++draft/atomics.order)). عين's spec adopts exactly this ("C11's/LLVM's, no more and no less").
- `std::jthread` (C++20): destructor "If joinable() is true, calls request_stop() and then join()"; the callable may take a `stop_token` as first argument ([[thread.jthread.class]](https://eel.is/c++draft/thread.jthread.class)). `stop_source`/`stop_token`/`stop_callback` are the reusable cooperative-cancellation vocabulary ([cppreference stop_token](https://en.cppreference.com/cpp/thread/stop_token)).
- `std::latch` (single use) and `std::barrier` (phases, completion function, `arrive_and_drop`) ([[thread.barrier]](https://eel.is/c++draft/thread.barrier)).
- `std::execution` (P2300, C++26): senders are "a lazy description of what work runs", "a sender does nothing until you connect it to a receiver and start it"; cancellation is cooperative via `stop_token` in the receiver's environment ([StreamHPC 2026](https://streamhpc.com/blog/2026-06-11/asynchronous-and-parallel-programming-in-c26), [cppreference execution](https://en.cppreference.com/cpp/execution)). P2300 itself: `connect()` returns an operation state "the caller owns (typically on the stack / inline in the parent operation state)", "work can be scheduled onto this thread with zero allocations", and cites bare-metal senders as "a domain for which senders are particularly well-suited due to their very low dynamic memory requirements" ([P2300R10](https://www.open-std.org/jtc1/sc22/wg21/docs/papers/2024/p2300r10.html)). The only runtime piece is the parallel scheduler ([P2079](https://www.open-std.org/jtc1/sc22/wg21/docs/papers/2025/p2079r10.html)). **Lesson:** a runtime-free async model exists in a mainstream standard; its shape is "compile-time state + user-supplied scheduler", which is what the عين spec already says `async` would be.

### 2.3 C11 threads

`<threads.h>`: `thrd_create(thrd_t*, thrd_start_t, void*)`, `thrd_join`, `thrd_detach`, `thrd_exit`, `thrd_yield`, `thrd_sleep`, `mtx_init` with `mtx_plain|mtx_timed|mtx_recursive`, `cnd_*`, `tss_*`, `call_once`, `_Thread_local`; optional (`__STDC_NO_THREADS__`); no stack-size parameter; glibc added it only in 2.28 ([glibc manual, ISO C Threads](https://sourceware.org/glibc/manual/latest/html_node/ISO-C-Threads.html)). **Lesson:** the minimal C surface is a *floor*; its lack of stack control, ownership and structure is why every later language re-did it.

### 2.4 Zig

- `std.Thread.spawn(config, fn, args)` with `SpawnConfig { stack_size: usize = 16 MiB, allocator: ?Allocator = null }`; `join`/`detach`; `getCpuCount` via `sched_getaffinity(0)` on Linux, `peb().NumberOfProcessors` on Windows, `sysctlbyname("hw.logicalcpu")` on Darwin ([Thread.zig](https://raw.githubusercontent.com/ziglang/zig/master/lib/std/Thread.zig)).
- **Linux impl is the reference for "no hidden allocation":** one `mmap` laid out as *guard page (PROT_NONE) → stack → TLS area → Instance struct*, cloned with `CLONE_THREAD|CLONE_DETACHED|CLONE_VM|CLONE_FS|CLONE_FILES|CLONE_PARENT_SETTID|CLONE_CHILD_CLEARTID|CLONE_SIGHAND|CLONE_SYSVSEM|CLONE_SETTLS`; `join` loops `futex_wait(&child_tid, tid)` until the kernel clears it; the dying thread unmaps its own stack with an asm `munmap; exit` sequence that touches no stack. The Windows impl, by contrast, *does* hide an allocation: `RtlAllocateHeap(GetProcessHeap())` for the Instance ([Thread.zig](https://raw.githubusercontent.com/ziglang/zig/master/lib/std/Thread.zig)).
- `std.Thread.Mutex`: Windows `SRWLOCK` via ntdll, Darwin `os_unfair_lock`, else a futex state machine `unlocked/locked/contended` with `while (state.swap(contended, .acquire) != unlocked) Futex.wait(&state, contended)` ([Mutex.zig](https://raw.githubusercontent.com/ziglang/zig/master/lib/std/Thread/Mutex.zig)). `Futex` per OS: `RtlWaitOnAddress`/`RtlWakeAddressSingle|All`, Linux `FUTEX_WAIT|PRIVATE`, Darwin `__ulock_wait2`/`__ulock_wake`, FreeBSD `_umtx_op`, WASI `memory.atomic.wait32`, and a pthread mutex+condvar bucket fallback ([Futex.zig](https://raw.githubusercontent.com/ziglang/zig/master/lib/std/Thread/Futex.zig)). `Condition`, `ResetEvent`, `WaitGroup`, `Pool` (`Pool.Options { allocator, n_jobs, stack_size }`, `spawnWg`) ([Pool.zig](https://github.com/ziglang/zig/blob/master/lib/std/Thread/Pool.zig)).
- Atomics: `std.atomic.Value(T)` wraps `@atomicLoad/@atomicStore/@atomicRmw/@cmpxchgWeak/@cmpxchgStrong` with `AtomicOrder`; `spinLoopHint` is `pause`/`isb`/`yield`; `cache_line` per arch ([atomic.zig](https://raw.githubusercontent.com/ziglang/zig/master/lib/std/atomic.zig)). Zig 0.14 **removed `@fence`** in favour of ordered operations ([0.14.0 release notes, "Removal of @fence"](https://ziglang.org/download/0.14.0/release-notes.html)) — a data point that fences-as-a-separate-builtin are considered a footgun; عين keeps `@حاجز` because MMIO needs it (`docs/spec-en/04-semantics.md:344`).
- **Async, 2025–2026:** `std.Io` is passed like an allocator; `io.async` / `Future.await` / `io.concurrent`; implementations `Io.Threaded` (thread pool) and evented (io_uring/kqueue + stackful/stackless coroutines); "Setting up a std.Io implementation is a lot like setting up an allocator", shipped in 0.16 (2026-04-14) with the evented backends still experimental ([Andrew Kelley, text version](https://andrewkelley.me/post/zig-new-async-io-text-version.html), [Loris Cro](https://kristoff.it/blog/zig-new-async-io/), [Zig in 2026](https://blog.bokvi.com/blog/zig-in-2026/)). **Lesson:** "the executor is a parameter" removes function colouring without a runtime.

### 2.5 Go (usability benchmark; needs a runtime)

`go f()` spawns with no join ("goto for concurrency" — [njs](https://vorpus.org/blog/notes-on-structured-concurrency-or-go-statement-considered-harmful/)); `select` picks "a single one that can proceed … via a uniform pseudo-random selection", `default` for non-blocking, nil channels never ready, close + `v, ok := <-ch` ([Go spec](https://go.dev/ref/spec#Select_statements)). `sync.WaitGroup.Go` (Go 1.25) removed the `Add/Done` boilerplate: "Go calls f in a new goroutine and adds that task to the WaitGroup" ([sync](https://pkg.go.dev/sync#WaitGroup.Go)); `errgroup` adds "error propagation, and Context cancellation for groups of goroutines", `SetLimit` for bounded concurrency ([errgroup](https://pkg.go.dev/golang.org/x/sync/errgroup)). **Lesson:** the *ergonomics* people love (channels, select, WaitGroup.Go, errgroup) are library shapes; only the cheap spawn is runtime.

### 2.6 Swift structured concurrency

`withTaskGroup` / `async let`: "a function that creates a child task must wait for it to end before returning"; cancellation "fully cooperative and synchronous"; `Task {}` / `Task.detached` are the unstructured escape hatches ([SE-0304](https://raw.githubusercontent.com/swiftlang/swift-evolution/main/proposals/0304-structured-concurrency.md)). What needs a runtime: executors — "A service that can execute jobs"; a `SerialExecutor` "guarantees mutual exclusion between job executions"; the default global executor is Dispatch on Apple platforms, thread pools elsewhere; actors pick theirs via `unownedExecutor` ([SE-0392](https://raw.githubusercontent.com/swiftlang/swift-evolution/main/proposals/0392-custom-actor-executors.md)). Embedded Swift: "defaults to NoThreads … the Swift runtime assumes it is not being executed concurrently across multiple cores"; multicore needs "mutexes, condition variables, thread identity … TLS" plus an executor, being prototyped on RP2350 ([forums: multicore Embedded Swift](https://forums.swift.org/t/exploring-multicore-concurrency-for-embedded-swift/87129)); users must port the executor hooks ("easier to port a new thread pool to your environment's thread system than to port all of libdispatch" — [forums: Swift Embedded Concurrency](https://forums.swift.org/t/swift-embedded-concurrency/74515)); Swift 6.4 adds throwing tasks to the embedded concurrency library but notes `any Error` allocates ([swift.org blog](https://www.swift.org/blog/embedded-swift-improvements-coming-in-swift-6.4/)). **Lesson:** actor *isolation* is compile-time structure; actor *execution* is a runtime; the split is exactly where عين should stop.

### 2.7 Java Loom — `StructuredTaskScope` (JEP 505, 5th preview, JDK 25)

`try (var scope = StructuredTaskScope.open()) { fork; fork; scope.join(); }`; owner-thread rule ("Attempts to call a fork method from a thread that is not the scope's owner will fail"); leaving without `join` cancels the children; policies are `Joiner`s (`awaitAllSuccessfulOrThrow`, `anySuccessfulResultOrThrow`, `awaitAll`); timeouts via config; goal: "eliminate common risks arising from cancellation and shutdown, such as thread leaks" ([JEP 505](https://openjdk.org/jeps/505); sixth preview [JEP 525](https://openjdk.org/jeps/525)). **Lesson:** the *policy* (first failure cancels the rest vs. wait for all vs. first success) is a parameter of the scope, not five scope types.

### 2.8 Kotlin coroutines / Trio nurseries

Trio: a `go`-like statement is "goto" because "you can't tell from local inspection" whether a function spawned something; the nursery makes "every time our control splits into multiple concurrent paths … they join up again"; errors "propagate up this call tree towards the root"; "Nursery objects have to be passed around explicitly, so you can immediately identify which functions violate normal flow control" ([njs](https://vorpus.org/blog/notes-on-structured-concurrency-or-go-statement-considered-harmful/)). Kotlin: "A parent coroutine waits for its children to complete before it finishes. If the parent coroutine fails or gets canceled, all its child coroutines are recursively canceled too"; coroutines are compiled to state machines, dispatchers are library runtime ([kotlinlang](https://kotlinlang.org/docs/coroutines-basics.html)). **Lesson:** pass the scope explicitly — it doubles as the cancellation token.

### 2.9 Odin, Hare, Austral, Vale, Hylo, Mojo

- **Odin** `core:thread`: `create(procedure, priority, name) -> ^Thread` (allocated through the context allocator, recorded in `creation_allocator`), `start`/`join`/`destroy`, `Pool` with an explicit allocator; `core:sync`: `Mutex`, `RW_Mutex`, `Recursive_Mutex`, `Cond`, `Sema`, `Futex`, `Wait_Group`, `Barrier`, `Once`, `Ticket_Mutex`, `Benaphore`, `Parker`, `Atomic_Memory_Order` with six orders, `mutex_guard` helpers ([core:thread](https://pkg.odin-lang.org/core/thread/), [core:sync](https://pkg.odin-lang.org/core/sync/)). Closest existing "explicit allocator, no runtime" stdlib; but locks do not own data and there is no structured scope.
- **Hare**: "the standard library explicitly provides no multi-threading support, synchronization primitives, or re-entrancy guarantees", though "nothing stopping you from … calling clone(2)"; the Helios kernel and its Vulcan test harness build their own ([DeVault, kernel hacking part 2](https://drewdevault.com/blog/Kernel-hacking-with-Hare-part-2/); [scope post](https://harelang.org/blog/2022-05-02-what-is-hares-scope/)). **Lesson:** it is a legitimate scoping decision, but it "rules out many use-cases" and cannot be عين's — a C++ replacement needs threads in the box.
- **Austral**: linear types make "imperative mutation … safe, since we know that no other thread can write to our linear value"; the author is deliberately "procrastinating on concurrency models" and expects structured concurrency when it lands ([lambdaclass interview](https://blog.lambdaclass.com/austral/)).
- **Vale**: "When inside a parallel statement, we see everything outside as a read-only region" — a `parallel foreach` needs no `Send`/`Sync` because the outside world is immutable for the block; shared mutation is deferred to "mutexes, channels, splitting, atomics, isolated sub-regions" ([Ovadia](https://verdagon.dev/blog/seamless-fearless-structured-concurrency)). **Lesson (important for a no-borrow-checker year one):** *immutable-outer-region + owning sync types* is a checkable rule without lifetimes.
- **Hylo**: `spawn`/`await` with no `async` keyword; "concurrent code has the same syntax/semantics as non-concurrent code"; mutable value semantics remove the need for "low-level synchronization primitives, like mutexes and semaphores"; a thread-pool scheduler is the runtime piece ([Hylo tour](https://docs.hylo-lang.org/language-tour/concurrency)).
- **Mojo**: no green threads ("Goroutine stacks use more memory, introduce a lot of complexity, and the runtime makes C integration less trivial"); stackless coroutines and an async runtime "for 'I just need to do some async IO'"; `TaskGroup`/`Task` in `runtime.asyncrt` ([Modular forum](https://forum.modular.com/t/green-threads-and-runtime/576), [TaskGroup docs](https://docs.modular.com/mojo/std/runtime/asyncrt/TaskGroup/)).

### 2.10 Embedded: Embassy, RTIC, FreeRTOS, Zephyr, CMSIS-RTOS2

- **Embassy**: "Tasks get transformed at compile time into state machines"; "Each task gets its own static, with the exact size to hold the task … calculated automatically at compile time"; "No alloc, no heap needed"; thread-mode `Executor::run` sleeps with `WFE/SEV`; `InterruptExecutor` runs executors *inside* interrupt handlers so priorities preempt ([embassy-executor docs](https://docs.embassy.dev/embassy-executor/git/cortex-m/index.html), [Embassy book](https://embassy.dev/book/)). This is the concrete instance of the spec's "state-machine transform with user-supplied executors".
- **RTIC**: hardware tasks bound to interrupts; shared resources locked by raising `BASEPRI` to a compile-time ceiling (SRP/ICPP), `#[lock_free]` when all users share a priority; "All the tasks share a single call stack and there's no hard dependency on a dynamic memory allocator" ([rtic.rs](https://rtic.rs/2/book/en/), [resources](https://rtic.rs/2/book/en/by-example/resources.html)).
- **FreeRTOS**: `xTaskCreateStatic(pxTaskCode, pcName, uxStackDepth, pvParameters, uxPriority, StackType_t *puxStackBuffer, StaticTask_t *pxTaskBuffer)` under `configSUPPORT_STATIC_ALLOCATION == 1` ([task.h](https://raw.githubusercontent.com/FreeRTOS/FreeRTOS-Kernel/main/include/task.h)); `xQueueCreateStatic`, `xSemaphoreCreateBinaryStatic`, `xSemaphoreCreateMutexStatic`, `xSemaphoreCreateCountingStatic` ([semphr.h](https://raw.githubusercontent.com/FreeRTOS/FreeRTOS-Kernel/main/include/semphr.h)). The caller supplies the stack **and** the control block.
- **Zephyr**: `K_THREAD_STACK_DEFINE(name, size)`, `k_thread_create(&thread, stack, size, entry, p1, p2, p3, prio, options, delay)`, `K_THREAD_DEFINE` for compile-time threads, `k_thread_join`, negative priorities cooperative / non-negative preemptible ([Zephyr threads](https://docs.zephyrproject.org/latest/kernel/services/threads/index.html)). Under SMP: "the fact that your CPU will not be interrupted while you are in your critical section says nothing about whether a different CPU will be running simultaneously"; `k_spin_lock` = local IRQ disable + spin, returns a key; never sleep holding one ([Zephyr SMP](https://docs.zephyrproject.org/latest/kernel/services/smp/smp.html)).
- **CMSIS-RTOS2**: `osThreadNew(func, arg, &osThreadAttr_t{ name, attr_bits(osThreadJoinable), cb_mem/cb_size, stack_mem/stack_size, priority, tz_module, affinity_mask })`, `osThreadJoin`, `osThreadGetStackSpace` ([CMSIS-RTOS2 thread management](https://arm-software.github.io/CMSIS_6/latest/RTOS2/group__CMSIS__RTOS__ThreadMgmt.html)).
- **Critical sections as a pluggable impl**: the `critical-section` crate exposes `with(|cs| …)` and lets the *binary* choose the implementation (single core: disable IRQs; multicore: IRQs + hardware spinlock; RTOS: scheduler lock; std: a mutex), refusing to link two implementations ([critical-section](https://docs.rs/critical-section/latest/critical_section/)). `portable-atomic` emulates CAS on Cortex-M0 by disabling interrupts under `unsafe-assume-single-core`, which "for multi-core systems is always unsound" ([portable-atomic README](https://github.com/taiki-e/portable-atomic/blob/main/README.md)). The Embedded Rust book: "thumbv6 (Cortex-M0, Cortex-M0+) only provide atomic load and store instructions, while thumbv7 (Cortex-M3 and above) provide full Compare and Swap" ([Embedded Rust book](https://docs.rust-embedded.org/book/concurrency/)).

---

## 3. Comparison table

Legend: ✅ yes · ➖ partial · ❌ no · **RT** = needs a runtime scheduler · **HA** = hidden allocation on spawn.

| Design | Spawn / join | Structured scope | Type-level race safety | Owning lock | Channels + select | Cancellation | Parallel iter / pool | Stack control | Runtime | Hidden alloc on spawn |
|---|---|---|---|---|---|---|---|---|---|---|
| **Rust** std | `spawn`/`JoinHandle`; detached if unjoined | ✅ `thread::scope` (joins, propagates panics) | ✅ `Send`/`Sync` + borrow checker | ✅ `Mutex<T>`, poisoning (nonpoison coming) | ➖ `mpsc` no select; crossbeam `select!` | ➖ none in std (AtomicBool by hand) | ➖ rayon (crate) | `Builder::stack_size`, 2 MiB default | ❌ | **HA** ×3 (`Arc`, `Box`, `Box`) |
| **C++20/26** | `thread`/`jthread` (auto-join) | ➖ `jthread` RAII only; C++26 senders give structure | ❌ | ❌ (`mutex` + `lock_guard`, data separate) | ❌ | ✅ `stop_token` | ➖ `par` algorithms; `parallel_scheduler` | via native handle only | ❌ (senders: user schedulers) | `thread` allocates state |
| **C11** | `thrd_create/join/detach` | ❌ | ❌ | ❌ `mtx_t` | ❌ | ❌ | ❌ | ❌ none | ❌ | libc-defined |
| **Zig** | `Thread.spawn/join/detach` | ➖ `Pool`+`WaitGroup` | ❌ | ❌ `Mutex` (no data) | ❌ | ➖ `Io.Future.cancel` (0.16) | ➖ `Thread.Pool` | `SpawnConfig.stack_size`, allocator | ❌ (Io is a parameter) | Linux: none (one mmap); Windows: **HA** (process heap) |
| **Go** | `go` (no join) | ➖ `WaitGroup.Go`, `errgroup` | ❌ (race detector) | ❌ | ✅ `chan` + `select` | ✅ `context` | ❌ | ❌ (growable) | **RT** | runtime |
| **Swift** | `Task`, `async let` | ✅ task groups | ✅ `Sendable` + actor isolation | actors | `AsyncStream` | ✅ cooperative | ➖ | ❌ | **RT** (executors) | runtime |
| **Java Loom** | `Thread.ofVirtual`, `fork` | ✅ `StructuredTaskScope` + `Joiner` | ❌ | ❌ | ❌ | ✅ scope cancel / timeout | streams | ❌ | **RT** | runtime |
| **Kotlin** | `launch`/`async` | ✅ `coroutineScope` | ❌ | ❌ | ✅ `Channel` + `select` | ✅ | ➖ | ❌ | **RT** (dispatchers) | runtime |
| **Odin** | `create/start/join` | ❌ | ❌ | ❌ `sync.Mutex` | ❌ | ❌ | ➖ `Pool` | priority only | ❌ | context allocator |
| **Hare** | none in stdlib | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ | — | ❌ | — |
| **Austral** | not yet designed | (planned) | ✅ linear types | — | — | — | — | — | ❌ | — |
| **Vale** (design) | `parallel foreach` | ✅ | ✅ regions (read-only outer) | planned | planned | — | ✅ | — | ❌ | — |
| **Hylo** | `spawn`/`await` | ✅ | ✅ mutable value semantics | not needed | — | — | `spawn(bulk:)` | — | thread-pool scheduler | pool |
| **Mojo** | `parallelize`, `TaskGroup` | ➖ | ➖ | — | — | — | ✅ | — | async runtime | runtime |
| **Embassy** | `#[task]` static | ➖ (executor-owned) | ✅ (Rust) | `Mutex<RawMutex,T>` | `Channel` + `select` (futures) | ➖ | — | single stack | ❌ (interrupts drive) | ❌ static |
| **RTIC** | tasks bound to IRQs | — | ✅ ceilings (SRP) | ✅ `lock(|r| …)` | `channel` | — | — | single stack | ❌ (NVIC schedules) | ❌ |
| **FreeRTOS** | `xTaskCreateStatic` | ❌ | ❌ | ❌ | queues, no select | `vTaskDelete` | ❌ | caller stack + TCB | RTOS kernel | ❌ static variant |
| **Zephyr** | `k_thread_create` | ❌ (`k_thread_join`) | ❌ | ❌ `k_mutex` | `k_msgq`, `k_poll` | `k_thread_abort` | ❌ | `K_THREAD_STACK_DEFINE` | RTOS kernel | ❌ |
| **CMSIS-RTOS2** | `osThreadNew` | ❌ | ❌ | ❌ | `osMessageQueue` | `osThreadTerminate` | ❌ | `stack_mem/stack_size` | RTOS kernel | ❌ with attrs |
| **عين spec today** | `شغّل`/`استنى` | ➖ `مجموعة(ف)` (footnote) | ❌ year two `ابعت`/`شارك` | ❌ `قفل.جديد()` no data | `قناة`, no select | ❌ | ❌ | ❌ **none** | ❌ | **HA** (stack + env unnamed) |

---

## 4. What "modern and user-friendly" concretely means for threads in 2026

Distilled from the survey; each item names the precedent and the failure it removes.

1. **Structured scope by default** — a nursery that spawns, joins, cancels siblings on first failure and returns the first error (Trio, Kotlin, Swift, Java JEP 505, Rust `scope`). Removes: leaked threads, forgotten joins, use-after-scope of borrowed data. The `go`-style fire-and-forget remains available but is *the* marked escape hatch (`Task.detached`, Trio "pass the nursery").
2. **No manual join bookkeeping** — no `Add/Done` counting (Go 1.25 `WaitGroup.Go`), no loop over handles (the current `docs/spec-en/05-samples.md:1050-1052` does exactly the thing everyone else has retired).
3. **Data-race safety by types** — `Send`/`Sync`-class markers checked at the spawn boundary (Rust, Swift `Sendable`), *or* an immutable-outer-region rule for the fork-join case (Vale). Removes: sending a single-threaded structure to another thread.
4. **Owning locks** — the lock *contains* the data; you cannot touch the data without the guard (Rust `Mutex<T>`, RTIC `lock(|r| …)`, Embassy). Removes: "forgot to lock" bugs; also makes "which lock protects this field" self-documenting.
5. **Closure-form critical sections** — `lock.with(|data| …)` / `critical_section::with(|cs| …)` so the release is impossible to forget and the guard cannot leak (RTIC, critical-section, Odin `mutex_guard`).
6. **Channels with select** — bounded channels with close semantics and a multi-way wait (Go, crossbeam, Kotlin). Removes: hand-rolled condition-variable protocols for the 80% case.
7. **Cooperative cancellation tokens** — a stop flag that flows with the scope and that blocking operations observe (C++20 `stop_token`, Swift, Go `context`, Java scope cancel). Removes: `pthread_cancel`-style killing and "how do I stop this worker".
8. **Parallel iterators over a work-stealing pool** — `par_iter`, `join`, bounded `SetLimit` (rayon, errgroup, Hylo `spawn(bulk:)`). Removes: hand-chunking loops and thread-count arithmetic.
9. **Atomics with explicit orderings, seq_cst default** (everyone since C11) and **lazy/once statics** (`OnceLock`/`LazyLock`, `call_once`).
10. **Thread-locals as a declaration** (`_Thread_local`, `thread_local!`, Odin `@(thread_local)`), not a key API.
11. **Explicit stack size and name at spawn** (Rust `Builder`, Zig `SpawnConfig`, Zephyr/CMSIS/FreeRTOS), plus **failure as a value** (`Builder::spawn -> io::Result`): the OS can refuse.
12. **Parallelism query that is honest** (cgroup quotas, affinity, processor groups) — `available_parallelism`.
13. **One vocabulary from desktop to kernel** — the same lock/scope names over futexes, spinlocks and IRQ masking (Zephyr `k_spinlock`, critical-section, the spec's own "kernels get the same names").

Things 2026 has *stopped* asking for: recursive mutexes by default, thread killing, fairness guarantees on locks (SRW locks are explicitly "neither fair nor FIFO" — [MS SRW](https://learn.microsoft.com/en-us/windows/win32/sync/slim-reader-writer--srw--locks)), and poisoning (Rust is moving away; C++/Zig/Go never had it).

---

## 5. Achievability with NO runtime and NO hidden allocation

| Feature | Runtime needed? | Hidden allocation? | Year one (no ownership) | Needs year two |
|---|---|---|---|---|
| OS threads with explicit stack/allocator | no | no, if the API names one | ✅ | — |
| Structured scope `مجموعة` (join + first-error + cancel) | no (a counter + futex/event) | control blocks come from the scope's named allocator or caller storage | ✅ | mutable by-`&` capture needs the local borrow checker |
| Owning lock `قفل[ت]` + guard | no (futex/WaitOnAddress; spin+IRQ in kernels) | no (zero-initialised word) | ✅ | guard's `&ت` used after `سيب()` in the *same* frame is unchecked (return/store already refused by the syntactic escape rule, `مدقق.عين:11429`) |
| Closure-form `بـ` | no | no | ✅ | — |
| `قناة[ت]` bounded, close, `ابعت/استلم/جرّب_*` | no | buffer from named allocator or caller slice | ✅ | sending a `صندوق` and still using it = use-after-move |
| `اختار` (select) | no | no (ready-index over a caller array) | ✅ as a library ready-index; a `select`-statement needs language work | — |
| Cancellation `طلب_وقف` | no (atomic + wake) | no | ✅ | — |
| `ذرّي[ت]`, fences | no | no | ✅ needs the unimplemented `@ذرّي_*` | — |
| `مرة_واحدة`, `كسول[ت]` | no | no (value stored inline) | ✅ | — |
| `@محلي_للخيط` | no | no, if initialisers are constants (Rust's lazy `thread_local!` is the thing to avoid) | ✅ compiler work (PE `.tls`, PT_TLS) | — |
| Parallel `لكل_متوازي`, `مجمّع` (pool) | no (work-stealing deque is a library) | pool takes allocator; worker stacks named | ✅ | closure captures of mutable outer state |
| `ابعت`/`شارك` markers | no | no | ✅ **structural auto-traits are a recursive predicate, not a borrow check** — the spec (`04-semantics.md:444`) parks them in year two; they can move up | reasoning about *when* a borrowed value stops being used (lifetimes) |
| Async as state machines | no | no (Embassy/P2300 model) | ❌ not year one; keep vocabulary compatible | linear moves help pinning |
| Green threads / goroutines / actors | **yes** | yes | excluded by spec | excluded |

**Why marker traits can be year one.** `شارك`/`ابعت` are computed exactly like Rust's auto traits (Nomicon): a struct is `ابعت` iff every field is; `*ت` and `&ت` (mutable reference) are neither; `&ثابت ت` is `ابعت` iff `ت` is `شارك`; `قفل[ت]` is `شارك` iff `ت` is `ابعت`; `ذرّي[ت]`, `قناة[ت]`, `إشارة`, `مجموعة` are `شارك`; a closure is `ابعت` iff its environment fields are. The trait machinery exists (`صفة`/`طبّق`, `docs/spec-en/04-semantics.md:175-226`); the addition is a checker rule "derive structurally unless explicitly `طبّق ابعت على …` inside `على مسؤوليتي`". This gives real bugs a compile error today (a struct holding a raw pointer or a non-atomic counter cannot be `ياخد`-captured into `شغّل`), with zero lifetime analysis.

**What year two actually buys**: (a) mutable by-reference captures in `مجموعة` (two threads writing one local) — needs the local borrow checker; (b) use-after-move of a value sent via `ابعت` — needs linear moves (roadmap D-2); (c) lock guard `&ت` used after `سيب()` within one frame; (d) pinning for state-machine async.

---

## 6. Thread creation without hidden allocation

What has to exist per thread: a **stack** (with a guard page), a **control block** (OS handle or tid, result slot, join word), the **closure environment** (by-value captures), and on Linux a **TLS block copy**. Where each language puts them:

| | Stack | Control block | Closure env | TLS |
|---|---|---|---|---|
| Rust | OS/pthread (size explicit) | `Arc<Packet>` heap | `Box<dyn FnOnce>` heap ×2 | glibc/OS |
| Zig Linux | inside one `mmap` (guard + stack + TLS + Instance) | same mapping | copied into Instance | same mapping |
| Zig Windows | OS (`CreateThread`) | **process heap** | in Instance | OS |
| Odin | OS | `new(Thread)` via context allocator | `data` pointer | OS |
| Zephyr / FreeRTOS static / CMSIS | caller (`K_THREAD_STACK_DEFINE`, `puxStackBuffer`, `stack_mem`) | caller (`struct k_thread`, `StaticTask_t`, `cb_mem`) | 1–3 `void*` args | RTOS |
| Embassy | none (single stack, state machine) | static `TaskStorage` | inside the static | — |

**Rules for عين (all consistent with `docs/spec-en/04-semantics.md:305` "make every allocation visible in the signature"):**

1. Two spawn forms. `شغّل_على(&خ، مكدس: []بايت، ف)` — caller owns both the control block `خ: خيط[ت]` and the stack slice (kernels, RTOS bindings, boards; also unit tests). `شغّل(مخ: &أي مخصص، خيارات، ف)` — the named allocator provides both, in one allocation laid out as Zig does (guard page, stack, TLS copy, then the `خيط` block at the top). On Linux the natural `مخ` is a page allocator over `mmap` (`نظام.مخصص_صفحات` — `مكتبة/ذاكرة.عين` already has "مخصص الصفحات"); on Windows the *stack* cannot be user-supplied (`CreateThread` reserves it — [CreateThread](https://learn.microsoft.com/en-us/windows/win32/api/processthreadsapi/nf-processthreadsapi-createthread)), so `شغّل_على` on Windows uses the slice only for the environment/control block and passes `حجم_المكدس` as `STACK_SIZE_PARAM_IS_A_RESERVATION`; document this asymmetry rather than hide it.
2. The environment is copied **by value** into the `خيط` block — `أي دالة(): ت` in argument position is a monomorphised generic (`docs/spec-en/04-semantics.md:225`), so `@حجم(ف)` is known; no `صندوق`. The block must not move while the thread runs: the API takes `&خيط[ت]`, and the syntactic escape rule already refuses storing that reference; a *detached* thread therefore needs a `خيط` in a global or from `مخ` (`صندوق[خيط[ت]]`) — which is the honest statement of the lifetime.
3. The result slot `ت؟` lives in the block; `استنى` waits on the join word (`CLONE_CHILD_CLEARTID`/futex on Linux, `WaitForSingleObject` on Windows) then moves the value out.
4. Thread exit on Linux must not touch the stack it is about to free: the same asm `munmap` + `exit` tail as Zig, or (simpler, no self-unmap) let the *joiner* free the mapping after the futex wakes, and require detached threads to use a stack that is never freed (kernel style). Recommend the second for year one: fewer moving parts, no asm in the library path.
5. `مشكلة_خيط` is a value: `{ يا مفيش_ذاكرة، يا النظام_رفض(كود: ص٣٢)، يا مكدس_صغير }` — the `Builder::spawn -> io::Result` lesson.

---

## 7. The OS substrate a static-ELF, no-libc language must implement

### 7.1 Windows (arm64 and x64) — via `بره "kernel32"`

- **Create**: `CreateThread(NULL, dwStackSize, fn, arg, flags, &id)`; "If this parameter is zero, the new thread uses the default size for the executable"; `STACK_SIZE_PARAM_IS_A_RESERVATION` (0x10000) makes `dwStackSize` the reserve, otherwise the commit; returning from `fn` implicitly calls `ExitThread`; the handle must be `CloseHandle`d; join = `WaitForSingleObject(handle, INFINITE)` ("When a thread terminates, the thread object attains a signaled state") ([CreateThread](https://learn.microsoft.com/en-us/windows/win32/api/processthreadsapi/nf-processthreadsapi-createthread)). Default reserve comes from the PE header (`SizeOfStackReserve`; linker default 1 MB; the last reserved page is the guard page; "If the initially committed size specified by dwStackSize is larger than or equal to the default reserve size, the reserve size is this new commit size rounded up to the nearest multiple of 1 MB") ([Thread Stack Size](https://learn.microsoft.com/en-us/windows/win32/procthread/thread-stack-size)). **عين note:** `ملف_تنفيذي.عين:152` sets the reserve to 8 MiB, so a `dwStackSize = 0` thread reserves 8 MiB of address space; fine on 64-bit, but `خيارات_خيط.حجم_المكدس` should be passed as a reservation.
- **Stack probes**: frames ≥ 4 KiB must touch pages in order (`__chkstk`, "so no code can leap over the guard pages") ([ARM64 ABI](https://learn.microsoft.com/en-us/cpp/build/arm64-windows-abi-conventions)) — the compiler presumably already handles this for `ابدأ`; new threads have the same guard mechanism.
- **TEB / TLS**: on ARM64 "x18 … Reserved platform register: … In user mode, points to TEB" ([ARM64 ABI](https://learn.microsoft.com/en-us/cpp/build/arm64-windows-abi-conventions)); on x64 the TEB is at `gs:[0x30]`. Implicit TLS: a `.tls` section + `IMAGE_TLS_DIRECTORY` (AddressOfIndex → `_tls_index`, callbacks); the access sequence reads `ThreadLocalStoragePointer` (TEB + 0x58, "offset 88"), indexes by `_tls_index`, adds the variable's offset within `.tls` ([MaskRay, TLS](https://maskray.me/blog/2021-02-14-all-about-thread-local-storage), [MS TLS](https://learn.microsoft.com/en-us/windows/win32/procthread/thread-local-storage)). The loader allocates each thread's block for you — this is the *cheapest* TLS of the three platforms for a static executable; `ملف_تنفيذي.عين` needs to emit the directory and section.
- **Wait/wake**: `WaitOnAddress(addr, &compare, size 1|2|4|8, ms)` returns when the value differs, may wake spuriously ("the caller should compare the new value with the original undesired value"); `WakeByAddressSingle/All`; Windows 8+, exported from `Kernel32.dll` (also `API-MS-Win-Core-Synch-l1-2-0.dll`) ([WaitOnAddress](https://learn.microsoft.com/en-us/windows/win32/api/synchapi/nf-synchapi-waitonaddress)). That is a futex; a single generic futex-based `قفل`/`إشارة`/`قناة` implementation (Zig's `FutexImpl`) then covers Windows and Linux.
- **Alternatively SRWLOCK**: pointer-sized, `SRWLOCK_INIT` = 0, shared/exclusive, non-recursive, "neither fair nor FIFO", no destroy; `CONDITION_VARIABLE` with `SleepConditionVariableSRW`, spurious and stolen wakeups ("recheck a predicate … in a while loop"), user-mode only ([SRW](https://learn.microsoft.com/en-us/windows/win32/sync/slim-reader-writer--srw--locks), [Condition Variables](https://learn.microsoft.com/en-us/windows/win32/sync/condition-variables)). Zig uses SRWLOCK for `Mutex` and `WaitOnAddress` for everything else.
- **Parallelism**: `GetSystemInfo().dwNumberOfProcessors` is group-relative (max 64); use `GetActiveProcessorCount(ALL_PROCESSOR_GROUPS)`; since Windows 11 / Server 2022 processes span all groups by default ([Processor Groups](https://learn.microsoft.com/en-us/windows/win32/procthread/processor-groups)).
- **Exit**: `ExitThread` for one, `ExitProcess` for all (already imported).

### 7.2 Linux without libc (arm64 and x86-64)

- **clone / clone3**: `CLONE_THREAD` requires `CLONE_SIGHAND` which requires `CLONE_VM`; `exit_signal` must be 0 for threads; raw argument order differs — x86-64 `clone(flags, stack, parent_tid, child_tid, tls)` vs aarch64 `clone(flags, stack, parent_tid, tls, child_tid)`; `clone3` takes `struct clone_args { flags, pidfd, child_tid, parent_tid, exit_signal, stack, stack_size, tls, set_tid, set_tid_size, cgroup }` where "cl_args.stack … points to the lowest byte of the stack area" (vs. `clone()`'s top-of-stack pointer) ([clone(2)](https://man7.org/linux/man-pages/man2/clone.2.html)). Flag set (Zig): `CLONE_VM|FS|FILES|SIGHAND|THREAD|SYSVSEM|SETTLS|PARENT_SETTID|CHILD_CLEARTID` (Zig adds `CLONE_DETACHED`, a no-op today). Numbers: `clone` 220/56 (already in the tables), `clone3` 435 on both, `set_tid_address` 96/218, `futex` 98/202, `sched_getaffinity` 123/204, `mprotect` 226/10, `exit` 93/60, `exit_group` 94/231.
- **CLONE_SETTLS**: "On x86-64 it is the new value to be set for the %fs base register … On architectures with a dedicated TLS register, it is the new value of that register" (aarch64: `tpidr_el0`) ([clone(2)](https://man7.org/linux/man-pages/man2/clone.2.html)); the alternative on x86-64 is `arch_prctl(ARCH_SET_FS)` from inside the thread ("Programs that use ARCH_SET_FS directly are very likely to crash" — only because glibc owns FS; عين has no glibc) ([arch_prctl(2)](https://man7.org/linux/man-pages/man2/arch_prctl.2.html)).
- **Join**: `CLONE_CHILD_CLEARTID` — "Clear (zero) the child thread ID at the location pointed to by child_tid … when the child exits, and do a wakeup on the futex at that address"; the joiner loops `futex(FUTEX_WAIT|FUTEX_PRIVATE_FLAG, &ctid, tid)` until `ctid == 0`. `FUTEX_WAIT` compares and sleeps atomically, returns `EAGAIN` if the value already differs, may wake spuriously; futex words are 32-bit and 4-aligned ([futex(2)](https://man7.org/linux/man-pages/man2/futex.2.html)).
- **Stack**: `mmap(PROT_READ|PROT_WRITE, MAP_PRIVATE|MAP_ANONYMOUS)` with the lowest page `mprotect(PROT_NONE)` as guard; Zig's layout puts the TLS block and the instance above the stack in the same mapping ([Thread.zig](https://raw.githubusercontent.com/ziglang/zig/master/lib/std/Thread.zig)).
- **Exit**: raw `exit` (93/60) ends only the calling thread; `exit_group` (94/231) "terminates all threads in the calling process's thread group" — glibc's `_exit` is `exit_group` ([exit_group(2)](https://man7.org/linux/man-pages/man2/exit_group.2.html)). `نظام.اطلع` must use `ن_exit_group` once threads exist (both numbers are already in `لينكس_arm64.عين:49-50`).
- **TLS layout for static executables** (local-exec model): aarch64 is **Variant I** — the thread pointer points at a 16-byte reserved TCB and the executable's block follows: `exe.tls.offset = GAP_ABOVE_TP + ((-GAP_ABOVE_TP + p_vaddr) & (p_align-1))` with `GAP_ABOVE_TP = 16`; x86-64 is **Variant II** — the block sits *below* the TP and `fs:0` must contain the TCB's own address "since compilers emit instructions like `mov %fs:0,%rax`": `tls_offset = p_memsz + ((-p_vaddr - p_memsz) & (p_align-1))`, addressed as `fs:-offset` ([MaskRay](https://maskray.me/blog/2021-02-14-all-about-thread-local-storage), [Drepper, ELF TLS](https://www.akkadia.org/drepper/tls.pdf), [Android ELF TLS](https://android.googlesource.com/platform/bionic/+/HEAD/docs/elf-tls.md)). Startup copies `p_filesz` bytes of the PT_TLS image and zeroes `p_memsz - p_filesz`; **every new thread needs its own copy** placed in its mapping and its TP set via `CLONE_SETTLS`. The main thread's block must be set up by the `_start` stub (`ملف_تنفيذي.عين:808` names it) before `ابدأ`. The DWARF work in M9 already reads these program headers, so emitting `PT_TLS` is incremental.
- **Parallelism**: raw `sched_getaffinity(0, size, mask)` "returns the number of bytes placed … into the mask buffer"; count set bits; use 128 bytes and grow on `EINVAL` for >1024 CPUs ([sched_getaffinity(2)](https://man7.org/linux/man-pages/man2/sched_getaffinity.2.html)). Rust additionally reads cgroup quotas — worth copying for containers.

### 7.3 macOS (when the M9 Apple half opens)

- Raw syscalls are not a supported interface: Go 1.11 — "On macOS and iOS, the runtime now uses libSystem.dylib instead of calling the kernel directly. This should make Go binaries more compatible with future versions of macOS and iOS" ([Go 1.11 notes](https://go.dev/doc/go1.11)); old binaries died on Monterey with "bsdthread_register error" ([golang/go#49425](https://github.com/golang/go/issues/49425)). The kernel entry points exist — `bsdthread_create` 360, `bsdthread_register` 366, `bsdthread_terminate` 361, `sys_ulock_wait` 515 / `sys_ulock_wait2` 544 / `sys_ulock_wake` 516, `thread_selfid` 372, `workq_open` 367 — but all are `NO_SYSCALL_STUB` (private) ([xnu syscalls.master](https://raw.githubusercontent.com/apple-oss-distributions/xnu/main/bsd/kern/syscalls.master)). Therefore: `pthread_create` with `pthread_attr_setstacksize`, `pthread_join`, `pthread_mutex`/`os_unfair_lock`, and `__ulock_wait/__ulock_wake` only the way Zig does (through libSystem symbols, with the macOS 11 gating for `__ulock_wait2`) ([Futex.zig](https://raw.githubusercontent.com/ziglang/zig/master/lib/std/Thread/Futex.zig), [Mutex.zig](https://raw.githubusercontent.com/ziglang/zig/master/lib/std/Thread/Mutex.zig)). The `لينكس.عين:7-8` comment already anticipates this.
- TLS: Mach-O `__DATA,__thread_vars` descriptors `{thunk, key, offset}` resolved by dyld to `tlv_get_addr`, code calls through the descriptor ([MaskRay](https://maskray.me/blog/2021-02-14-all-about-thread-local-storage)); or `pthread_key_create` for a portable fallback.
- CPU count: `sysctlbyname("hw.logicalcpu")`.

### 7.4 What this means for `مكتبة/نظام`

A `نظام.مضيف` surface of about ten primitives makes every `خيوط` type portable: `اعمل_خيط(كتلة، مكدس، حجم، دخول)`, `استنى_خيط(كتلة)`, `اطلع_خيط()`, `استنى_على(عنوان، متوقع، مهلة)`, `صحّي_واحد(عنوان)`, `صحّي_الكل(عنوان)`, `عدد_المعالجات()`, `سيب_الدور()` (yield/`SwitchToThread`/`sched_yield`), `احجز_مكدس(حجم)`/`سيب_مكدس`, and the TLS hooks. Windows binds them to `CreateThread`/`WaitForSingleObject`/`ExitThread`/`WaitOnAddress`/`WakeByAddress*`/`GetActiveProcessorCount`/`VirtualAlloc`; Linux to `clone`/`futex`/`exit`/`sched_getaffinity`/`mmap`+`mprotect`; macOS to `pthread_*`/`__ulock_*`/`sysctlbyname`; the kernel to its own scheduler (or "one thread per core, no scheduler" for `نواة/`).

---

## 8. Memory-ordering lowering per ISA

Sources: C/C++11 mappings ([Cambridge, Sewell et al.](https://www.cl.cam.ac.uk/~pes20/cpp/cpp0xmappings.html)), RISC-V unprivileged spec Appendix A.5 "Mappings from C/C++ primitives to RISC-V primitives" ([ISA manual, 2024-03 release](https://riscv-specs.timhutt.co.uk/spec/riscv-isa-release-aa5dce0-2024-03-20/unpriv-isa-asciidoc.html)), Zaamo/Zalrsc ([spec, ratified](https://github.com/riscv/riscv-zaamo-zalrsc)), LSE ([Arm LSE learning path](https://learn.arm.com/learning-paths/servers-and-cloud-computing/lse/example/), [Rust Atomics and Locks ch. 7](https://mara.nl/atomics/hardware.html)), Cortex-M ([Embedded Rust book](https://docs.rust-embedded.org/book/concurrency/)).

| عين op | arm64 v8.0 (today's encoder) | arm64 LSE (v8.1+) | x86-64 | RISC-V (A = Zaamo+Zalrsc) | Cortex-M3/M4/M7/M33 (v7-M/v8-M) | Cortex-M0/M0+ (v6-M) |
|---|---|---|---|---|---|---|
| `اقرا(مرتاح)` | `ldr` | `ldr` | `mov` | `lw` | `ldr` | `ldr` |
| `اقرا(اكتساب)` / `(متتابع)` | `ldar` / `ldar` | same | `mov` / `mov` | `lw; fence r,rw` / `fence rw,rw; lw; fence r,rw` | `ldr; dmb ish` | `ldr; dmb` |
| `اكتب(إطلاق)` / `(متتابع)` | `stlr` / `stlr` | same | `mov` / `xchg` (or `mov; mfence`) | `fence rw,w; sw` / same | `dmb; str` | `dmb; str` |
| `زوّد` (fetch-add) | `ldaxr; add; stlxr; cbnz` loop | `ldadd`/`ldadda`/`ldaddal` | `lock xadd` | `amoadd.w.aqrl` (Zaamo) or `lr.w.aqrl; add; sc.w.rl; bnez` (Zalrsc) | `ldrex; add; strex; cmp; bne` | **IRQ-mask critical section** (`cpsid i; ldr; add; str; msr primask`) |
| `بدّل_لو` (CAS) | `ldaxr; cmp; b.ne; stlxr` loop | `cas`/`casa`/`casal` | `lock cmpxchg` | `lr.w.aqrl; bne; sc.w.rl` loop (or Zacas `amocas`) | `ldrex/strex` loop | IRQ-mask |
| `بدّل` (swap) | `ldaxr/stlxr` loop | `swp` | `xchg` | `amoswap.w` | `ldrex/strex` | IRQ-mask |
| `@حاجز(كامل)` | `dmb ish` (implemented) | same | `mfence` | `fence rw,rw` | `dmb ish` | `dmb` |
| `@حاجز(قراءة)`/`(كتابة)` | `dmb ishld`/`dmb ishst` | same | none needed / none needed (TSO) | `fence r,rw` / `fence rw,w` | `dmb` | `dmb` |
| spin hint | `isb` or `yield` (encoder has both) | same | `pause` | `pause` (Zihintpause) | `yield` | `nop` |

Notes:
- ARMv8's `ldar`/`stlr` "appear to be strong enough to implement the C/C++11 SC atomic operations" ([Cambridge](https://www.cl.cam.ac.uk/~pes20/cpp/cpp0xmappings.html)) — one instruction each, which is why the spec's default-seq_cst costs nothing on arm64.
- LSE (`ldadd`, `cas`, `swp`) is "an order of magnitude faster" than LL/SC on Graviton ([Arm](https://learn.arm.com/learning-paths/servers-and-cloud-computing/lse/example/)); compilers use "outline atomics" (runtime check, branch to `ldadd` or the loop). For عين: emit the v8.0 loop first (encoder exists), add a `--ميزات=lse` build flag later; the C backend gets it for free from `<stdatomic.h>`.
- The spec lists four orderings; add **`اكتساب_إطلاق`** (acq_rel) for RMW — it is a distinct row on every ISA above and every peer language has it.
- **Cortex-M0+ has no `ldrex/strex`**, only load/store atomics and `dmb`; RMW must be a critical section (`PRIMASK`), which is "always unsound" on multi-core ([portable-atomic](https://github.com/taiki-e/portable-atomic/blob/main/README.md)) — RP2040 is the famous dual-M0+ case (§9.2).
- RISC-V microcontrollers may implement only Zaamo ("microcontroller class implementations … may not be able to naturally support the LR/SC instructions") — so CAS on such cores must go through IRQ masking or `amocas` (Zacas) ([Zaamo/Zalrsc](https://github.com/riscv/riscv-zaamo-zalrsc)). The RP2350's Hazard3 implements AMOs "as an exclusive read/write pair which retries" ([element14 RP2350](https://community.element14.com/products/raspberry-pi/b/blog/posts/raspberry-pi-rp2350-dual-arm-cortex-m33-and-dual-risc-v-hazard3-chipset)).

Backend status: the arm64 encoder has every instruction in column 1 (`مترجم/تجميع.عين:2229-2236`, `2122-2125`, `2055-2060`); the intrinsics that would *use* them do not exist. The x64 encoder has the fences (`LFENCE/SFENCE/MFENCE` = `0F AE` + byte, `مترجم/خلفية/مشفر_س٦٤.عين:831-835`, `سياج_كامل = 0xF0`) but **no `lock`-prefixed `xadd/cmpxchg/xchg`** — grep of `مترجم/خلفية/*.عين` for `lock|xchg|cmpxchg|xadd` finds nothing. The C backend today emits fences as one-line asm stubs (`ain_fence_f: mfence; ret`, `مترجم/خلفية/سي.عين:1813-1825`) and has no `<stdatomic.h>` use; `@ذرّي_*` should lower there to `atomic_*_explicit` with `memory_order_*` so the C witness checks the other two backends.

---

## 9. Kernels, RTOSes, single-core boards, RP2040

### 9.1 Kernel (`نواة/`) and freestanding builds

- Same method names, different substrate (the spec's promise at `07-stdlib-core.md:235`): `نواة.قفل_دوّار[ت]` = `ldaxr/stlxr` (or `cas`) spin with `wfe` in the wait loop and `sev` on release (all encodable today), **plus** local IRQ masking with a saved key — Zephyr's `k_spin_lock -> k_spinlock_key_t` and the pico SDK's `spin_lock_blocking` returning `saved_irq` are the two reference shapes ([Zephyr SMP](https://docs.zephyrproject.org/latest/kernel/services/smp/smp.html), [pico high-level](https://www.raspberrypi.com/documentation/pico-sdk/high_level.html)). `نواة.قسم_حرج(ف)` = `مقاطعات_كانت = امنع_المقاطعات(); ف(); ارجع_المقاطعات(مقاطعات_كانت)` — the `critical_section::with` shape, nestable because the state is saved ([critical-section](https://docs.rs/critical-section/latest/critical_section/)). Never sleep/`استنى` while holding a spinlock.
- Per-CPU data: `tpidr_el1` (encodable, `تجميع.عين:221`), which is also what Windows uses for `KPCR` ([ARM64 ABI](https://learn.microsoft.com/en-us/cpp/build/arm64-windows-abi-conventions)); `@محلي_للخيط` in a kernel means per-CPU, with the block set up by the kernel's own boot code — so the attribute should lower to "TP-relative access" and let the target decide what TP is.
- Bring-up of secondary cores is outside `خيوط` (PSCI `CPU_ON` on arm64 virt, SIO FIFO on RP2040), but `شغّل_على(&خ، مكدس، ف)` is exactly the payload a core-start routine needs (stack + entry + environment); the kernel's scheduler, if any, is user code.

### 9.2 Single-core MCUs and RP2040/RP2350

- Single core (any Cortex-M, RV32 with one hart): `قفل` = `قسم_حرج`; `ذرّي[ت]` RMW = critical section on v6-M, `ldrex/strex` on v7-M/v8-M; a build-time target fact (`@هدف(نواة_واحدة)` or a `--ذرّيات=مقاطعات` flag) selects the strategy — the same decision `portable-atomic` makes with `unsafe-assume-single-core`, and it must be *global to the binary* so two strategies never mix (the `critical-section` "one impl per binary" rule).
- **RP2040**: two Cortex-M0+ — no exclusives — so cross-core atomics use the SIO's 32 hardware spinlocks (reading `SPINLOCKn` atomically tests-and-sets) and the inter-core FIFO; the SDK's `critical_section`, `mutex`, `semaphore` are "implemented over hardware spin locks", and `spin_lock_blocking` disables IRQs on the acquiring core; core 1 is launched via the FIFO handshake ([pico high-level](https://www.raspberrypi.com/documentation/pico-sdk/high_level.html), [rp2040_hal::sio](https://docs.rs/rp2040-hal/latest/rp2040_hal/sio/index.html)). For عين: `ذرّي[ت]` on RP2040 lowers RMW to *SIO spinlock + IRQ mask*; `قفل_دوّار` is a thin wrapper on one hardware lock; `قناة` over the FIFO is a natural `نواة.rp2040` module. **RP2350** (dual M33 or dual Hazard3) has an exclusive monitor for `ldrex/strex` / `lr/sc`, so it gets the normal path ([SparkFun RP2350 vs RP2040](https://news.sparkfun.com/11692)).
- RTIC's ceiling-priority locks and Embassy's interrupt-driven executors are *frameworks over* the same primitives (IRQ masking, `wfe/sev`, static task storage); عين should make them writable, not ship them. What makes them writable: `@مقاطعة` handlers (already a recognised attribute name, `مترجم/مدقق.عين:242`), `@بدون_مقدمة`, `@تجميع`, constant-initialised `قفل`/`ذرّي` statics, and (year two) the state-machine `async`.

### 9.3 RTOS bindings (FreeRTOS, Zephyr, CMSIS-RTOS2)

`شغّل_على(&خ، مكدس، ف)` maps one-to-one: FreeRTOS `xTaskCreateStatic(dخول، اسم، طول_المكدس_بالكلمات، &خ، أولوية، مكدس.مؤشر، &خ.كتلة_rtos)`; Zephyr `k_thread_create(&خ.كتلة، مكدس.مؤشر، مكدس.طول، دخول، &خ، …، أولوية، خيارات، K_NO_WAIT)`; CMSIS `osThreadNew(دخول، &خ، &osThreadAttr_t{ stack_mem: مكدس.مؤشر، stack_size: مكدس.طول، cb_mem: &خ.كتلة، priority })`. The `خيارات_خيط.أولوية` field exists for these targets and is ignored by desktop OSes (Odin has the same `Thread_Priority` enum). RTOS queues/semaphores back `قناة`/`إشارة` where the user prefers the RTOS's own blocking to spinning.

---

## 10. Recommended design for `خيوط`

Design principles, each traceable to a finding above: (P1) **structured first** — `مجموعة` is the front door; (P2) **every allocation named** — a stack slice or an allocator in every spawn signature; (P3) **locks own data**; (P4) **closure forms** so release cannot be forgotten; (P5) **cancellation is a token carried by the scope**; (P6) **zero-initialised, constant-constructible** sync types so kernels can put them in globals; (P7) **one vocabulary from OS to bare metal**; (P8) **structural `ابعت`/`شارك` in year one**, lifetimes in year two; (P9) nothing new in the *language* — only the promised intrinsics (`@ذرّي_*`, `@حاجز`, `@محلي_للخيط`, `@تجميع`).

### 10.1 Types and signatures (sketch; names follow the spec's existing choices)

```
هات ذاكرة                                        // &أي مخصص

// ── الخيط الواحد ──────────────────────────────────────────────
عام نوع خيارات_خيط {
    اسم: نص                     // بيتحط اسم الخيط في النظام لو بيدعم
    حجم_المكدس: مقاس            // ٠ = افتراضي الهدف
    أولوية: ص٣٢                 // للـRTOS؛ النظام بيتجاهلها
}
عام ثابت خيارات_افتراضية: خيارات_خيط = خيارات_خيط { اسم: ""، حجم_المكدس: ٠، أولوية: ٠ }

عام نوع مشكلة_خيط { يا مفيش_ذاكرة  يا النظام_رفض(كود: ص٣٢)  يا مكدس_صغير }

/// كتلة التحكم — بيملكها اللي نادى؛ لازم ما تتحركش طول ما الخيط شغّال.
عام نوع خيط[ت] {
    مقبض: ط٦٤                   // HANDLE على ويندوز، tid على لينكس
    كلمة_الاستنى: ط٣٢           // futex / WaitOnAddress — ٠ لما الخيط يخلص
    النتيجة: ت؟
    المكدس: []بايت              // اللي اتحجز، عشان الجوين يسيبه (أو فاضية لو من عند اللي نادى)
    المخصص: &أي مخصص؟
}

/// مكدس وكتلة من عند اللي نادى (نواة، RTOS، لوحات).
عام دالة شغّل_على[ت](خ: &خيط[ت]، مكدس: []بايت، ف: أي دالة(): ت): فاضي والا مشكلة_خيط
/// مخصص مسمّى بيدي المكدس والكتلة والبيئة في حجز واحد.
عام دالة شغّل[ت](مخ: &أي مخصص، خيارات: خيارات_خيط، ف: أي دالة(): ت): *خيط[ت] والا مشكلة_خيط

طبّق[ت] على خيط[ت] {
    عام دالة استنى(&ده): ت                       // join وأخد النتيجة
    عام دالة خلص(&ده): منطقي                    // من غير استنى
}
عام دالة عدد_المعالجات(): مقاس                   // sched_getaffinity / GetActiveProcessorCount / sysctl
عام دالة سيب_الدور()                             // yield
```

`ف` must `ياخد` its captures (unchanged from the spec); with structural markers, `ف` must also be `ابعت`.

```
// ── المجموعة: الباب الرئيسي ────────────────────────────────────
/// بتشغّل خيوط، وبتستناهم كلهم قبل ما ترجع، وبتوقّف الباقي عند أول مشكلة،
/// وبترجّع أول مشكلة. الإغلاق بياخد &مجموعة صراحةً (درس Trio).
عام دالة مجموعة[غ](مخ: &أي مخصص، ف: أي دالة(&مجموعة): فاضي والا غ): فاضي والا غ
عام دالة مجموعة_على[غ](خيوط: []خيط[فاضي]، مكادس: [][]بايت، ف: أي دالة(&مجموعة): فاضي والا غ): فاضي والا غ

طبّق على مجموعة {
    عام دالة شغّل[ت](&ده، ف: أي دالة(&مجموعة): ت): *خيط[ت] والا مشكلة_خيط
    عام دالة شغّل_بخيارات[ت](&ده، خيارات: خيارات_خيط، ف: …): *خيط[ت] والا مشكلة_خيط
    عام دالة وقّف(&ده)                              // طلب إيقاف تعاوني لكل الخيوط
    عام دالة اتطلب_الوقف(&ده): منطقي                // الخيط بيسأل
    عام دالة سياسة(&ده، س: سياسة_المجموعة)           // أول_مشكلة_توقّف (افتراضي) | استنى_الكل | أول_نجاح
}
```

Rules inside a `مجموعة` closure (the year-one substitute for Rust's `'scope`):
1. By-reference captures are **allowed** (the scope joins before the frame dies — the Leakpocalypse-safe shape), but only of `&ثابت` values or of `شارك` types (`قفل`, `ذرّي`, `قناة`, `إشارة`, `مجموعة`) — Vale's "everything outside is read-only" plus owning sync types. This is a syntactic check on the capture list, like the existing escape check (`مدقق.عين:11429`).
2. The closure may not escape the scope (already the rule for any closure with by-reference captures).
3. Errors: each child returns `فاضي والا غ`; the first `غ` calls `وقّف()` and is returned after all children are joined (errgroup / JEP 505 `awaitAllSuccessfulOrThrow`).
4. A trap in any child terminates the process (spec `04:462`) — document it; there is no partial recovery.

Rewriting the spec's sample (`05-samples.md:1044-1052`) with this API:

```
خلي ق = قناة[ص٦٤].على(مخزن[..])                         // مخزن: [١٦]ص٦٤ محلي — مفيش حجز
حط مجموع = ٠
مجموعة(مخ، دالة(م: &مجموعة): فاضي والا غ ياخد(ق) {
    م.شغّل(دالة(_: &مجموعة) ياخد(ق) { لكل ي في ٠..١٠ { ق.ابعت(ي) } })؟
    م.شغّل(دالة(_: &مجموعة) ياخد(ق) { لكل ي في ١٠..٢٠ { ق.ابعت(ي) } })؟
    لكل _ في ٠..٢٠ { مجموع += أكيد(ق.استلم()) }
    رجّع تمام(فاضي)
})؟
اطبع("{مجموع}")                                          // ١٩٠ — ومفيش لفة استنى
```

(`مجموع` is captured mutably by the *scope closure*, which runs on the calling thread — legal; the child closures capture only `ق`, a `شارك` type.)

```
// ── القفل بيملك بياناته ──────────────────────────────────────
عام نوع قفل[ت] { حالة: ط٣٢، قيمة: ت }                 // ٠ = مفتوح؛ ينفع في ثابت/عام
طبّق[ت] على قفل[ت] {
    عام دالة جديد(ق: ت): ده { رجّع ده { حالة: ٠، قيمة: ق } }   // بتتطوى كثابت
    عام دالة امسك(&ده): ماسك[ت]
    عام دالة جرّب(&ده): ماسك[ت]؟
    عام دالة بـ[ن](&ده، ف: أي دالة(&ت): ن): ن              // امسك، شغّل، سيب — الشكل المفضّل
}
عام نوع ماسك[ت] { القفل: &قفل[ت] }
طبّق[ت] على ماسك[ت] {
    عام دالة قيمة(&ده): &ت
    عام دالة سيب(ده)
}
عام نوع قفل_قراءة_كتابة[ت] { … }                        // اقرا(): ماسك_قراءة[ت]، اكتب(): ماسك[ت]
عام نوع إشارة { كلمة: ط٣٢ }                              // condvar
طبّق على إشارة {
    عام دالة استنى[ت](&ده، م: &ماسك[ت])
    عام دالة استنى_لحد[ت](&ده، م: &ماسك[ت]، شرط: أي دالة(&ت): منطقي)   // بيلف على الشرط — spurious wakeups
    عام دالة نبّه(&ده)
    عام دالة نبّه_الكل(&ده)
}
```

No poisoning (nothing to detect); no recursion; no fairness promise (document, as SRW does). `بعدين ماسك.سيب()` remains available; `بـ` is what examples show.

```
// ── القناة و«اختار» ─────────────────────────────────────────
عام نوع قناة[ت] { … }
طبّق[ت] على قناة[ت] {
    عام دالة جديد(مخ: &أي مخصص، سعة: مقاس): ده والا مشكلة_ذاكرة
    عام دالة على(مخزن: []ت): ده                          // مخزن من عند اللي نادى — للنواة واللوحات
    عام دالة ابعت(&ده، ق: ت): فاضي والا مقفولة           // بيستنى لو مليانة
    عام دالة استلم(&ده): ت؟                              // مفيش = اتقفلت وفضيت
    عام دالة جرّب_ابعت(&ده، ق: ت): منطقي
    عام دالة جرّب_استلم(&ده): ت؟
    عام دالة اقفل(&ده)
}
/// بيرجّع رقم أول حالة جاهزة (عشوائي لو أكتر من واحدة — زي Go وcrossbeam)،
/// أو مفيش لو المهلة خلصت. بعدها نادي جرّب_استلم/جرّب_ابعت على الحالة دي.
عام دالة اختار(حالات: []حالة_اختيار، مهلة_ملي: ص٦٤): مقاس؟
عام نوع حالة_اختيار { يا استلام(&أي قابل_للاستلام)  يا إرسال(&أي قابل_للإرسال) }
```

The ready-index form is what a language without macros and without heterogeneous tuples can express honestly; the two-phase race (ready, then `جرّب_*` fails) is handled by looping, as `poll`/`WaitForMultipleObjects` users do. A `select` *statement* is a later language question and only worth it if `async` lands.

```
// ── ذرّي، مرة واحدة، محلي للخيط، إيقاف ──────────────────────
عام نوع ترتيب { يا مرتاح  يا اكتساب  يا إطلاق  يا اكتساب_إطلاق  يا متتابع }
عام نوع ذرّي[ت] { قيمة: ت }                             // ت صحيح أو مؤشر أو منطقي
طبّق[ت] على ذرّي[ت] {
    عام دالة جديد(ق: ت): ده
    عام دالة اقرا(&ده): ت ؛ عام دالة اقرا_بترتيب(&ده، ر: ترتيب): ت
    عام دالة اكتب(&ده، ق: ت) ؛ عام دالة اكتب_بترتيب(&ده، ق: ت، ر: ترتيب)
    عام دالة زوّد(&ده، ن: ت): ت ؛ عام دالة نقّص(&ده، ن: ت): ت
    عام دالة بدّل(&ده، ق: ت): ت
    عام دالة بدّل_لو(&ده، قديم: ت، جديد: ت): ت           // بترجّع القديم
    عام دالة و_بتّي / أو_بتّي / إما_بتّي(&ده، ن: ت): ت
}
عام نوع مرة_واحدة { حالة: ط٣٢ }                          // call_once / Once
طبّق على مرة_واحدة { عام دالة نفّذ(&ده، ف: أي دالة()) }
عام نوع كسول[ت] { مرة: مرة_واحدة، قيمة: ت؟ }              // LazyLock بقيمة جوّه، مفيش كومة
طبّق[ت] على كسول[ت] { عام دالة جيب(&ده، ف: أي دالة(): ت): &ثابت ت }

عام نوع طلب_وقف { علم: ذرّي[ط٨] }                         // stop_token؛ المجموعة فيها واحد
طبّق على طلب_وقف { عام دالة اطلب(&ده) ؛ عام دالة اتطلب(&ده): منطقي }

@محلي_للخيط حط عدّاد_الخيط: ط٦٤ = ٠                       // مهيّأ بثابت بس — مفيش تهيئة كسولة مخفية
```

The optional-trailing-ordering the spec proposes ("each takes an optional trailing ordering") needs default arguments, which the language does not have; the `_بترتيب` twin is the no-new-syntax version. Whether `ترتيب` is a type or a bare name (as `@حاجز(كامل)` is — `مدقق.عين:10433`: "النوع اسم مجرّد، مش قيمة") should follow `@حاجز`.

```
// ── التوازي على البيانات ─────────────────────────────────────
/// بتقسم الشريحة على عدد_المعالجات (أو ن) وبتشغّل ف على كل جزء جوه مجموعة.
عام دالة لكل_متوازي[ت](م: &مجموعة، ش: []ت، ف: أي دالة([]ت))
عام دالة لكل_متوازي_بعدد[ت](م: &مجموعة، ش: []ت، ن: مقاس، ف: أي دالة([]ت))
/// مجمّع خيوط بسرقة شغل — المكادس والطابور من المخصص المسمّى.
عام نوع مجمّع { … }
طبّق على مجمّع {
    عام دالة جديد(مخ: &أي مخصص، عدد: مقاس، خيارات: خيارات_خيط): ده والا مشكلة_خيط
    عام دالة ابعت_شغل(&ده، ف: أي دالة())                   // ف ياخد + ابعت
    عام دالة استنى_الكل(&ده)                              // WaitGroup
    عام دالة اقفل(ده)
}
```

`لكل_متوازي` over `[]ت` (chunks, not elements) keeps the year-one rule simple: each child owns a disjoint sub-slice; the outer world is read-only; reductions go through `ذرّي` or a `قفل`. Element-level parallel iterators (`par_iter` with adapters) can come once `لفّاف` adapters are stable.

### 10.2 Kernel and board mapping (P7)

```
// مكتبة/نواة.عين
عام نوع حالة_مقاطعات { … }                                // DAIF / PRIMASK / mstatus.MIE اللي كان
عام دالة امنع_المقاطعات(): حالة_مقاطعات
عام دالة ارجع_المقاطعات(ح: حالة_مقاطعات)
عام دالة قسم_حرج[ن](ف: أي دالة(): ن): ن                    // امنع، شغّل، ارجع — قابل للتداخل
عام نوع قفل_دوّار[ت] { حالة: ط٣٢، قيمة: ت }                // نفس أسامي قفل[ت]
طبّق[ت] على قفل_دوّار[ت] {
    عام دالة جديد(ق: ت): ده
    عام دالة امسك(&ده): ماسك_دوّار[ت]                     // بيمنع المقاطعات المحلية + ldaxr/stlxr + wfe
    عام دالة بـ[ن](&ده، ف: أي دالة(&ت): ن): ن
}
عام صفة قافل[ت] { دالة بـ[ن](&ده، ف: أي دالة(&ت): ن): ن }  // عشان الكود العام يشتغل على الاتنين
```

Per-target atomics strategy (§8/§9.2): the compiler knows the target; `@ذرّي_*` on `thumbv6m` single-core lowers to `قسم_حرج`; on RP2040 the library's `ذرّي` uses the SIO spinlock; everywhere else it is native. The choice is a build fact, never a per-call-site one.

### 10.3 What changes versus the spec's sketch (delta list)

| Spec today (`07-stdlib-core.md:222-235`) | Recommendation | Why |
|---|---|---|
| `خيوط.شغّل(ف)` — no allocator, no stack | `شغّل(مخ، خيارات، ف)` + `شغّل_على(&خ، مكدس، ف)` | §6; hidden stack/env allocation contradicts `04:305` |
| `خيوط.مجموعة(ف)` footnote | `مجموعة(مخ، ف: دالة(&مجموعة))` front door, with `وقّف`, first-error policy | §2.1, §2.7, §2.8 |
| manual join loop in sample | none; `مجموعة` joins | Go 1.25 `WaitGroup.Go`, Rust `scope` |
| `خيوط.قفل.جديد()` (no data) | `قفل[ت].جديد(ق)` owning + `بـ` closure form | Rust `Mutex<T>`, RTIC |
| `إشارة.استنى` (no guard) | `استنى(&ماسك)` + `استنى_لحد(شرط)` | spurious wakeups (MS CV docs, futex(2)) |
| `قناة.استلم(): ت` | `استلم(): ت؟` (closed), `على(مخزن)` caller buffer, `جرّب_*` | Go close semantics; kernels need caller buffers |
| no select | `اختار(حالات، مهلة)` ready-index | Go/crossbeam; no macros |
| no cancellation | `طلب_وقف` in `مجموعة` | C++20 `stop_token`, Swift, errgroup |
| 4 orderings | + `اكتساب_إطلاق` | C11/RISC-V/arm64 have a distinct row |
| "optional trailing ordering" | `_بترتيب` twins | no default args in the language |
| `ابعت`/`شارك` year two | structural markers year one; lifetimes year two | §5 |
| `@محلي_للخيط` unspecified | constant initialiser only; PE `.tls` / PT_TLS / TP-relative in kernels | §7 |
| nothing on parallelism | `عدد_المعالجات()`, `لكل_متوازي`, `مجمّع` | rayon, `available_parallelism` |
| `خيوط.شغّل … over CreateThread` | `نظام.مضيف` ten-primitive surface (§7.4) | Linux/macOS parity |

### 10.4 Implementation order (suggested, not a milestone plan)

1. **Intrinsics**: `@ذرّي_اقرا/اكتب/زوّد/بدّل_لو/بدّل` + `اكتساب_إطلاق`, over the existing arm64 encoders, `lock`-prefixed forms in `مترجم/خلفية/` for x64, `atomic_*_explicit` in `سي.عين`; corpus tests that diff the three backends. Kernel spinlock in `نواة/بداية.عين` as the first consumer.
2. **`نظام.مضيف` thread primitives** on Windows (`CreateThread`, `WaitForSingleObject`, `WaitOnAddress`, `WakeByAddress*`, `GetActiveProcessorCount`) and Linux (`clone`, `futex`, `sched_getaffinity`, `mprotect`, `exit` vs `exit_group`), plus TLS: PE `.tls` directory; PT_TLS + `_start` TCB setup; per-thread block copy; `tpidr_el0`/FS base.
3. **Library**: `ذرّي`, `قفل`, `إشارة`, `مرة_واحدة`, `كسول`, `خيط`/`شغّل_على`/`شغّل`, `مجموعة`, `قناة`, `اختار`, `طلب_وقف`, `عدد_المعالجات`, `لكل_متوازي`, `مجمّع`; `نواة.قفل_دوّار`/`قسم_حرج`.
4. **Checker rules**: structural `ابعت`/`شارك`; `مجموعة` capture rule (`&ثابت` or `شارك` by reference).
5. macOS binding when the Mac mini lands (pthreads/`__ulock` via libSystem).

---

## 11. Open questions for the design phase

1. **Naming to be read aloud** (owner's call): `مجموعة` vs `حضانة`/`عشّة` for the nursery; `اختار` for select; `طلب_وقف` vs `علامة_وقف`; `مجمّع` for a pool; `كسول[ت]` for LazyLock; `قسم_حرج` for a critical section; `سيب_الدور` for yield. Also whether `ذرّي` orderings are bare names (as `@حاجز(كامل)`) or values of a `ترتيب` union.
2. **`اختار` shape**: library ready-index (recommended now) vs. a `select`-like statement later; and whether `اختار` should accept `إشارة`/`خيط` waits (a general "wait for any of these").
3. **Where the `خيط` block lives for detached threads** — require a global/`صندوق`, or let `شغّل` (allocator form) return an owning handle that a `بعدين اقفل()` must release (leak = detached, documented).
4. **Thread exit path on Linux**: joiner-frees-stack (simple) vs. self-`munmap` in asm (Zig) — the former forbids detached threads from freeing their own stack; is that acceptable for year one?
5. **Windows TLS callbacks and DLL-less `.tls`**: emitting `IMAGE_TLS_DIRECTORY` in `ملف_تنفيذي.عين`, and whether the checker should reject non-constant `@محلي_للخيط` initialisers outright (recommended) or synthesise per-thread init in the spawn trampoline.
6. **Structural `ابعت`/`شارك` in year one**: does the team accept `على مسؤوليتي { طبّق ابعت على … }` as the escape hatch for pointer-holding types (Rust's `unsafe impl Send`)?
7. **Per-target atomics policy flag** (`--ذرّيات=` or `@هدف`): where it lives in `عين.حزمة`, and how the C backend witness reports the choice.
8. **Data-race gap statement**: the README wording from roadmap D-2 ("data races are not prevented — ahead of C++, behind Rust") should be updated to say what *is* prevented once markers + the `مجموعة` capture rule exist.
9. **`async`**: keep parked, but decide now that a future state-machine transform reuses `مجموعة`/`طلب_وقف`/`&أي منفّذ` vocabulary (Embassy / Zig `std.Io` / P2300 all argue for "executor is a parameter").
10. **x64 backend atomics**: the encoder has fences only (`مشفر_س٦٤.عين:831-835`); `lock xadd`/`lock cmpxchg`/`xchg` encodings are new work, and the C backend should switch from asm fence stubs (`سي.عين:1813-1825`) to `<stdatomic.h>` once intrinsics exist — decide whether the C route keeps working with C99-only compilers (C11 atomics are optional: `__STDC_NO_ATOMICS__`).

---

## 12. Sources

Language and library designs
- Rust: [std::thread](https://doc.rust-lang.org/std/thread/index.html) · [Builder](https://doc.rust-lang.org/std/thread/struct.Builder.html) · [available_parallelism](https://doc.rust-lang.org/std/thread/fn.available_parallelism.html) · [RFC 3151 scoped threads](https://rust-lang.github.io/rfcs/3151-scoped-threads.html) · [Rust 1.63](https://blog.rust-lang.org/2022/08/11/Rust-1.63.0/) · [rust#24292 JoinGuard unsound](https://github.com/rust-lang/rust/issues/24292) · [Avoiding the Leakpocalypse](https://rust.cologne/2022/08/24/avoiding-leakpocalypse.html) · [Nomicon Send/Sync](https://doc.rust-lang.org/nomicon/send-and-sync.html) · [Mutex](https://doc.rust-lang.org/std/sync/struct.Mutex.html) · [rust#149359 nonpoison default](https://github.com/rust-lang/rust/issues/149359) · [In defense of lock poisoning](https://sunshowers.io/posts/on-poisoning/) · [LazyLock](https://doc.rust-lang.org/std/sync/struct.LazyLock.html) · [thread_local!](https://doc.rust-lang.org/std/macro.thread_local.html) · [crossbeam select!](https://docs.rs/crossbeam-channel/latest/crossbeam_channel/macro.select.html) · [rayon](https://docs.rs/rayon/latest/rayon/) · [std thread/lifecycle.rs (source)](https://raw.githubusercontent.com/rust-lang/rust/master/library/std/src/thread/lifecycle.rs)
- C++: [[atomics.order]](https://eel.is/c++draft/atomics.order) · [[thread.jthread.class]](https://eel.is/c++draft/thread.jthread.class) · [stop_token](https://en.cppreference.com/cpp/thread/stop_token) · [[thread.barrier]](https://eel.is/c++draft/thread.barrier) · [P2300R10](https://www.open-std.org/jtc1/sc22/wg21/docs/papers/2024/p2300r10.html) · [P2079R10 parallel scheduler](https://www.open-std.org/jtc1/sc22/wg21/docs/papers/2025/p2079r10.html) · [cppreference execution](https://en.cppreference.com/cpp/execution) · [StreamHPC C++26](https://streamhpc.com/blog/2026-06-11/asynchronous-and-parallel-programming-in-c26) · [C/C++11 mappings to processors](https://www.cl.cam.ac.uk/~pes20/cpp/cpp0xmappings.html)
- C11: [glibc manual, ISO C Threads](https://sourceware.org/glibc/manual/latest/html_node/ISO-C-Threads.html)
- Zig: [Thread.zig](https://raw.githubusercontent.com/ziglang/zig/master/lib/std/Thread.zig) · [Mutex.zig](https://raw.githubusercontent.com/ziglang/zig/master/lib/std/Thread/Mutex.zig) · [Futex.zig](https://raw.githubusercontent.com/ziglang/zig/master/lib/std/Thread/Futex.zig) · [Pool.zig](https://github.com/ziglang/zig/blob/master/lib/std/Thread/Pool.zig) · [atomic.zig](https://raw.githubusercontent.com/ziglang/zig/master/lib/std/atomic.zig) · [0.14.0 release notes](https://ziglang.org/download/0.14.0/release-notes.html) · [Zig's New Async I/O (Kelley)](https://andrewkelley.me/post/zig-new-async-io-text-version.html) · [Loris Cro](https://kristoff.it/blog/zig-new-async-io/) · [Zig in 2026](https://blog.bokvi.com/blog/zig-in-2026/)
- Go: [spec](https://go.dev/ref/spec#Select_statements) · [sync.WaitGroup.Go](https://pkg.go.dev/sync#WaitGroup.Go) · [errgroup](https://pkg.go.dev/golang.org/x/sync/errgroup) · [Go 1.11 notes](https://go.dev/doc/go1.11) · [golang/go#49425](https://github.com/golang/go/issues/49425)
- Swift: [SE-0304](https://raw.githubusercontent.com/swiftlang/swift-evolution/main/proposals/0304-structured-concurrency.md) · [SE-0392](https://raw.githubusercontent.com/swiftlang/swift-evolution/main/proposals/0392-custom-actor-executors.md) · [Embedded Swift 6.4 blog](https://www.swift.org/blog/embedded-swift-improvements-coming-in-swift-6.4/) · [forums: Swift Embedded Concurrency](https://forums.swift.org/t/swift-embedded-concurrency/74515) · [forums: multicore Embedded Swift](https://forums.swift.org/t/exploring-multicore-concurrency-for-embedded-swift/87129)
- Java/Kotlin/Trio: [JEP 505](https://openjdk.org/jeps/505) · [JEP 525](https://openjdk.org/jeps/525) · [Kotlin coroutines basics](https://kotlinlang.org/docs/coroutines-basics.html) · [njs, Notes on structured concurrency](https://vorpus.org/blog/notes-on-structured-concurrency-or-go-statement-considered-harmful/)
- Odin/Hare/Austral/Vale/Hylo/Mojo: [core:thread](https://pkg.odin-lang.org/core/thread/) · [core:sync](https://pkg.odin-lang.org/core/sync/) · [DeVault, kernel hacking in Hare pt 2](https://drewdevault.com/blog/Kernel-hacking-with-Hare-part-2/) · [Hare's scope](https://harelang.org/blog/2022-05-02-what-is-hares-scope/) · [Austral interview](https://blog.lambdaclass.com/austral/) · [Vale seamless/fearless/structured](https://verdagon.dev/blog/seamless-fearless-structured-concurrency) · [Hylo concurrency tour](https://docs.hylo-lang.org/language-tour/concurrency) · [Mojo forum: green threads](https://forum.modular.com/t/green-threads-and-runtime/576) · [Mojo TaskGroup](https://docs.modular.com/mojo/std/runtime/asyncrt/TaskGroup/)
- Embedded: [embassy-executor](https://docs.embassy.dev/embassy-executor/git/cortex-m/index.html) · [Embassy book](https://embassy.dev/book/) · [RTIC](https://rtic.rs/2/book/en/) · [RTIC resources](https://rtic.rs/2/book/en/by-example/resources.html) · [FreeRTOS task.h](https://raw.githubusercontent.com/FreeRTOS/FreeRTOS-Kernel/main/include/task.h) · [FreeRTOS semphr.h](https://raw.githubusercontent.com/FreeRTOS/FreeRTOS-Kernel/main/include/semphr.h) · [Zephyr threads](https://docs.zephyrproject.org/latest/kernel/services/threads/index.html) · [Zephyr SMP](https://docs.zephyrproject.org/latest/kernel/services/smp/smp.html) · [CMSIS-RTOS2 threads](https://arm-software.github.io/CMSIS_6/latest/RTOS2/group__CMSIS__RTOS__ThreadMgmt.html) · [critical-section](https://docs.rs/critical-section/latest/critical_section/) · [portable-atomic](https://github.com/taiki-e/portable-atomic/blob/main/README.md) · [Embedded Rust book, concurrency](https://docs.rust-embedded.org/book/concurrency/) · [pico-sdk high-level (multicore, sync)](https://www.raspberrypi.com/documentation/pico-sdk/high_level.html) · [rp2040_hal::sio](https://docs.rs/rp2040-hal/latest/rp2040_hal/sio/index.html) · [SparkFun RP2350 vs RP2040](https://news.sparkfun.com/11692) · [element14 RP2350](https://community.element14.com/products/raspberry-pi/b/blog/posts/raspberry-pi-rp2350-dual-arm-cortex-m33-and-dual-risc-v-hazard3-chipset)

OS substrate and ISAs
- Windows: [CreateThread](https://learn.microsoft.com/en-us/windows/win32/api/processthreadsapi/nf-processthreadsapi-createthread) · [Thread Stack Size](https://learn.microsoft.com/en-us/windows/win32/procthread/thread-stack-size) · [ARM64 ABI conventions](https://learn.microsoft.com/en-us/cpp/build/arm64-windows-abi-conventions) · [Thread Local Storage](https://learn.microsoft.com/en-us/windows/win32/procthread/thread-local-storage) · [SRW locks](https://learn.microsoft.com/en-us/windows/win32/sync/slim-reader-writer--srw--locks) · [WaitOnAddress](https://learn.microsoft.com/en-us/windows/win32/api/synchapi/nf-synchapi-waitonaddress) · [Condition Variables](https://learn.microsoft.com/en-us/windows/win32/sync/condition-variables) · [Processor Groups](https://learn.microsoft.com/en-us/windows/win32/procthread/processor-groups)
- Linux: [clone(2)/clone3](https://man7.org/linux/man-pages/man2/clone.2.html) · [futex(2)](https://man7.org/linux/man-pages/man2/futex.2.html) · [arch_prctl(2)](https://man7.org/linux/man-pages/man2/arch_prctl.2.html) · [sched_getaffinity(2)](https://man7.org/linux/man-pages/man2/sched_getaffinity.2.html) · [exit_group(2)](https://man7.org/linux/man-pages/man2/exit_group.2.html) · [MaskRay, All about TLS](https://maskray.me/blog/2021-02-14-all-about-thread-local-storage) · [Drepper, ELF Handling for TLS](https://www.akkadia.org/drepper/tls.pdf) · [Android ELF TLS](https://android.googlesource.com/platform/bionic/+/HEAD/docs/elf-tls.md)
- macOS: [xnu syscalls.master](https://raw.githubusercontent.com/apple-oss-distributions/xnu/main/bsd/kern/syscalls.master) · Go 1.11 notes and #49425 above
- ISAs: [RISC-V ISA manual (2024-03), App. A.5 mappings](https://riscv-specs.timhutt.co.uk/spec/riscv-isa-release-aa5dce0-2024-03-20/unpriv-isa-asciidoc.html) · [Zaamo/Zalrsc](https://github.com/riscv/riscv-zaamo-zalrsc) · [Arm LSE learning path](https://learn.arm.com/learning-paths/servers-and-cloud-computing/lse/example/) · [Rust Atomics and Locks, ch. 7](https://mara.nl/atomics/hardware.html) · [Old New Thing, AArch64 atomics](https://devblogs.microsoft.com/oldnewthing/20220811-00/?p=106963)
