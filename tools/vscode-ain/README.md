# عين (Ain) — VS Code language support

A dependency-free VS Code extension: a language contribution, a TextMate grammar and
editor defaults for `.عين` / `.ain` files. There is no build step and no `node_modules` —
the three JSON files *are* the extension.

```
tools/vscode-ain/
├── package.json                  language + grammar contributions, configurationDefaults for [ain]
├── language-configuration.json   comments, brackets, auto-closing pairs, wordPattern
├── syntaxes/ain.tmLanguage.json  the grammar (scope source.ain)
└── README.md
```

## Install

`code --install-extension` only accepts a `.vsix` file, **not a folder**. Use one of:

**1. Copy or symlink into the extensions folder** (then restart VS Code, or run
`Developer: Reload Window`):

```powershell
# copy
Copy-Item -Recurse -Force `
  "$PWD\tools\vscode-ain" "$env:USERPROFILE\.vscode\extensions\ain-lang-0.1.0"

# or link, so edits to the grammar take effect on the next reload (needs Developer Mode
# or an elevated shell)
New-Item -ItemType SymbolicLink `
  -Path "$env:USERPROFILE\.vscode\extensions\ain-lang-0.1.0" `
  -Target "$PWD\tools\vscode-ain"
```

VS Code scans `~/.vscode/extensions` and reads each subfolder's `package.json`, so the
folder name is a convention rather than a requirement — `ain-lang-0.1.0` (or the
marketplace form `ain-lang.ain-lang-0.1.0`) keeps it recognizable next to the 25 extensions
already there. Uninstalling is `Remove-Item -Recurse` on that folder.

**2. Command palette:** `Developer: Install Extension from Location…` and pick
`tools/vscode-ain`. Same effect, no shell.

**3. Package a `.vsix`** (needs network the first time; Node 24 is present):

```powershell
npx --yes @vscode/vsce package --out ain-lang-0.1.0.vsix   # run inside tools/vscode-ain
code --install-extension .\ain-lang-0.1.0.vsix
```

Verify with `Developer: Inspect Editor Tokens and Scopes` on any `.عين` file: the status
bar should say **عين** and the scopes should read `source.ain`.

## What is highlighted

| Scope | Covers |
|---|---|
| `keyword.control` | `لو والا طول ما لحد ما لف لكل في اخرج كمّل شوف يبقى رجّع بعدين` |
| `keyword.declaration` | `خلي حط ثابت دالة نوع يا صفة طبّق على عام هات من باسم بره اتحاد` |
| `keyword.other` | `على مسؤوليتي ياخد ده أي زي و أو مش فيه` |
| `constant.language` | `صح غلط مفيش` |
| `support.type.primitive` | `ص٨ … ط٦٤ ع٣٢ ع٦٤ مقاس فرق بايت منطقي حرف نص فاضي` — both digit scripts (`ص٣٢` and `ص32`) |
| `constant.numeric` | Western and Arabic-Indic literals with `_`, `٫`, `0x`/`0b`/`0o`, exponents |
| `string.quoted.double` | `"…"`, `"""…"""`, `خام"…"`, `سي"…"`, `ب"…"`, with `constant.character.escape` and `{…}` as `meta.embedded.expression` |
| `string.quoted.single` | `'ح'` and `ب'a'` |
| `comment.line.double-slash` | `//`, plus `///` and `//!` as `.documentation` |
| `comment.block` | `/* … */`, nested |
| `entity.name.function` / `entity.name.type` | the name after `دالة` / after `نوع صفة اتحاد` / after the impl-target `على` / after `يا` |
| `meta.attribute` | `@اسم(…)` and every `@…` intrinsic |
| `keyword.operator` | the whole Part 2 §6 table, including `≤ ≥ ≠ +% -% *% +| -| *|` and `؟` |
| `variable.other` | everything else |

**Word boundaries.** TextMate's `\b` is defined over ASCII word characters and does *not*
work for Arabic: `\bلو\b` matches inside `لوحة`. Every keyword in this grammar is therefore
wrapped in `(?<![\p{L}\p{M}\p{N}_])…(?![\p{L}\p{M}\p{N}_])`. VS Code's Oniguruma supports
`\p{…}` and lookbehind, so this is exact — `لوحة`, `مفيش_فيه`, `من_بايتات`, `بعده` and
`جاي_من` are left alone, and `و` only highlights when it is whitespace-separated
(Part 2 §6), so `وبعدين` stays one identifier.

**Folded spellings.** The compiler normalizes before keyword lookup (Part 2 §2.1), so the
grammar accepts both the canonical and the folded spelling: `رجّع|رجع`, `كمّل|كمل`,
`طبّق|طبق`, `يبقى|يبقي`, `دالة|داله`, `صفة|صفه`, `بره|برا|برة`, `فيه|فية`, `أي|اي`,
`أو|او`, `والا|وإلا|ولا`, `مفيش|مافيش`, and all three folded spellings of `مسؤوليتي`.

**`على` is contextual.** It is highlighted as a keyword in exactly the two places the
language treats it as one: `على مسؤوليتي` (the `UNSAFE` token) and `طبّق [صفة] على نوع`
(where it is followed by the target type). Everywhere else it is left as an identifier, so
the name `علي` — and `على` used as a name — is not painted as a keyword.

Known grammar limitations, all consequences of TextMate being regular:

- user-defined type names in annotations (`ش: شكل`) are `variable.other`, not
  `entity.name.type`; only declaration sites are recognized;
- a format specification `{تعبير:مواصفة}` is recognized only when the `:` is the last one
  before the closing `}` — the spec's depth-zero rule cannot be expressed here, so
  `{ف(اسم: ٣)}` correctly gets no specification but a nested cast might;
- prefix `*` (dereference) and `&` (address-of) share the scopes of the binary `*` and `&`.

The grammar is a second, informal definition of the lexer and will drift from
`bootstrap/ain/tokens.py`. The roadmap's mitigation (M3) is to generate the keyword
alternations from that same table and fail a test when they disagree.

## Editor defaults

`contributes.configurationDefaults` sets, for `[ain]` files only:

```jsonc
"editor.fontFamily": "Dubai, 'Noto Sans Arabic', 'Kawkab Mono', Consolas, monospace",
"editor.fontSize": 16,
"editor.renderControlCharacters": true,       // Trojan Source defence, in the editor
"editor.unicodeHighlight.invisibleCharacters": true,
"editor.unicodeHighlight.ambiguousCharacters": false,  // else every Arabic letter is flagged
"editor.unicodeHighlight.nonBasicASCII": false,        // else the whole file is flagged
"editor.wordSeparators": "…،؛؟«»≠≤≥",         // Arabic punctuation ends a word
"editor.autoClosingBrackets": "languageDefined"
```

Measured on this machine: **Dubai** (4 weights) is installed and covers Arabic; **Cascadia
Mono/Code have no Arabic glyphs at all**, so they are only a fallback for the Latin runs.
Kawkab Mono and Noto Sans Arabic are not installed and are not in `winget`; installing
either by hand improves the result (Kawkab Mono is a true Arabic monospace on DejaVu Sans
Mono metrics) but is never a build dependency.

`ambiguousCharacters` and `nonBasicASCII` are deliberately **off** where the roadmap draft
had them on: with them on, VS Code flags every Arabic letter and every Arabic-Indic digit
in the file, which drowns the signal. `invisibleCharacters` and `renderControlCharacters`
stay on — those are the two that actually catch a bidi override or a stray `U+200F`, and
they complement the lexer's outright rejection of `U+202A–U+202E`, `U+2066–U+2069` and
`U+061C`.

The repo also ships `.vscode/settings.json` with `files.associations`, `files.encoding`,
`files.eol` and the same `[ain]` block, so the association works even before the extension
is installed. If VS Code marks one of the `editor.unicodeHighlight.*` keys as not
overridable per-language in a future release, move that key out of the `[ain]` block to the
top level; nothing else depends on it.

## RTL honesty

VS Code has **no per-file or per-editor RTL paragraph direction**. It renders each line
with the Unicode Bidirectional Algorithm using the *base direction of the first strong
character on that line*:

- a line starting with an Arabic keyword (`دالة`, `خلي`, `لو`, `//` followed by Arabic…)
  is laid out right-to-left and reads correctly;
- a line starting with a Latin identifier, a digit, `@`, `0x…` or a `"` string
  (`@تخطيط(سي)` is fine — `@` is neutral and `تخطيط` is the first strong character, but
  `0xFF & س` is not) starts LTR, and the Arabic run inside it is placed to the *left* of
  the Latin one. The characters are in the right logical order and the file is byte-correct
  — it just looks mirrored.

The fix is one `U+200F RIGHT-TO-LEFT MARK` at the start of such a line. The lexer treats
RLM outside literals as whitespace (Part 2 §1), and the formatter `عين نضّف` (M3) will
insert it automatically before any Latin-leading line and strip stray bidi marks
elsewhere. Until then, either let a line start with an Arabic token, or type the RLM
yourself (in VS Code: `Ctrl+Shift+P` → *Insert Unicode Character*, or paste it).

This is the project's largest unsolved usability item — see the roadmap's Risk R-1 and O-4.
Everything else here is a workaround around it, not a solution.

## Try it

```
examples/أهلا.عين      hello world (Part 5 §1)
examples/جولة.عين      a tour: every construct of عين-٠ that the grammar colours
```
