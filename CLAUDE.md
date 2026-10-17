# Ain — notes for Claude

Ain is the Arabic-keyword compiler (`مترجم/`, stage 1, self-hosting) with its library (`مكتبة/`) and the frozen
stage-0 bootstrap (`bootstrap/`). Comments in Ain code are Egyptian Arabic (`docs/سياسة-اللغة.md`). Before any
commit that touches `مترجم/` or `مكتبة/`, run the gate (`bootstrap/tests/gate/README.md`) from a separate plain clone,
because it reads live source.

## Packages: ghait (غيط)

Ghait is the package manager, version store and package server for Ain (it replaces git for packages). It is
written in Ain, by a separate project at `/Volumes/SSD4TB/Dev/Ghait` (its `README.md` is the full reference, in
Egyptian Arabic). Ain's own packaging uses it: a manifest line `مطلوب <name> = "<constraint>"` is a ghait package.

### How Ain and ghait fit together

- **Manifest** (`عين.حزمة`, one file read by both tools):
  ```
  اسم = "روبوت"                       # «الاسم» also works; the compiler accepts both (غ-٤)
  نسخة = "0.4.0"                      # ghait refuses to publish a version that differs from this
  مخزن = "غيط://10.0.0.5:7070"         # default server for «مطلوب» lines
  مطلوب جبر = "^1.2"                  # ghait package (constraints: ^ ~ = > >= < <= * , or "~0.3 من غيط://host:port")
  اعتمادية حساس = "مسار ../حساسات"     # path dependency, unchanged
  اعتمادية قديمة = "git https://…#v1"  # legacy git dependency, still works, prefer ghait
  ```
- **Where packages live:** ghait downloads every selected package, transitive ones included, flat into
  `<package root>/.غيط-حزم/<name>/` and pins them in `غيط.قفل` (commit the lock, ignore `.غيط-حزم/`).
- **The compiler reads `.غيط-حزم` by itself** (`مترجم/حزم.عين`, `ضيف_مطلوب`): `عين ابني/شغّل/اختبر/افحص` work in a
  ghait project without going through ghait. A `مطلوب` package that is not downloaded is one error that says to
  run `غيط نزّل`. `--اعتمادية name=dir` and `عين_اعتماديات` still override any folder.
- **`عين نزّل [dir]`** runs `غيط --في <root> نزّل` when the manifest (or any package under it) has `مطلوب`, then
  fetches path/git dependencies as before; a ghait-only project gets no `عين.قفل`.
  **`عين زوّد name [constraint]`** runs `غيط زوّد` and then `غيط نزّل`; `عين زوّد name "مسار …"`/`"git …"` keep
  the old behaviour.
- **Finding ghait:** `عين_غيط=<path>` in the environment, else `غيط` on `PATH`. Ghait finds the compiler through
  `غيط_عين`/`GHAIT_AIN`, else `غيط مترجم <path>` (saved in `~/.غيط/إعدادات`), else `عين` on `PATH`.

### Build and install ghait

```
cd /Volumes/SSD4TB/Dev/Ghait
env -u LANG -u LC_ALL <ain> ابني غيط.عين --مكتبة /Volumes/SSD4TB/Dev/Ain/مكتبة --جذر . --ناتج ناتج/غيط
```
`ناتج/غيط` is the built binary (Mach-O arm64 on this Mac). It is not on `PATH`; either point `عين_غيط` at it or
copy it to a `PATH` folder. Its tests: `عين اختبر اختبارات/<file>.عين --مكتبة … --جذر .` per file, and
`عين شغّل اختبارات/شامل.عين --مكتبة … --جذر . -- <غيط> <عين> <مكتبة>` (spins up a real server; last run 62/0).

### Everyday commands

```
غيط مفتاح جديد | غيط مفتاح          # ed25519 signing key in ~/.غيط (never commit مفتاح.سر)
غيط ابدأ ; غيط أنا "اسم" ; غيط سجّل "رسالة"   # repo, author, snapshot (no staging area)
غيط حالة | تاريخ | فرق | فرع | اطلع <ref>
غيط انشر 1.2.0                       # signed release of the current snapshot; must equal «نسخة»
غيط بعيد أصل غيط://host:7070/<repo> ; غيط ارفع | اسحب | انسخ <url>
غيط زوّد جبر [قيد] ; غيط نزّل ; غيط حدّث   # add, fetch (honours غيط.قفل), re-resolve
غيط ابني|شغّل|اختبر|افحص …           # runs the compiler with --اعتمادية for each package
غيط خدّم [dir] --منفذ 7070 --عنوان 0.0.0.0   # server (default dir ~/.غيط/خادم, localhost only)
غيط --في <dir> …  ;  غيط --بيت <dir> …       # run in another folder / another home (or غيط_البيت, GHAIT_HOME)
```

### Gotchas

- **Never touch the real `~/.غيط`** in tests: it holds the user's signing key, and the user's own server serves
  `~/.غيط/خادم` on `127.0.0.1:7070` (the حروف/عرض/منصة packages from `/Volumes/SSD4TB/Dev/حزم`). Use `--بيت <tmp>`
  or `HOME=<tmp>` and a throwaway `غيط خدّم <tmp> --منفذ <another port>` (`bootstrap/tests/test_packages.py` uses a stand-in script
  via `عين_غيط` and needs no ghait at all).
- Trust on first use: `غيط.قفل` remembers each publisher's key, and a different key is refused until that line is
  deleted by hand. Published versions are immutable; there is no yank.
- Ghait 0.1 limits: no merge (diverged branches refuse to push/pull), IPv4 or `localhost` only (no DNS), one
  connection at a time on the server, no compression, file modes and symlinks are not kept.
- Ghait's requests to Ain live in `/Volumes/SSD4TB/Dev/Ghait/ملاحظات-لعين.md` (غ-١ … غ-٥). Answer them by
  appending a «رد عين» section there; Ghait is not a git repository, so nothing is committed on that side.

## Running Linux x64 binaries on this Mac

There is no Rosetta and the SSH test hosts are often unreachable. OrbStack is installed and runs static Linux
images with no download: put the binary in a folder with `FROM scratch / COPY prog /prog / ENTRYPOINT ["/prog"]`,
then `docker build -q --platform linux/amd64 -t ain-probe ctx && docker run --rm --platform linux/amd64 ain-probe`.
