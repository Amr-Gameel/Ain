#!/usr/bin/env python3
"""نص صفحة الإصدار على GitHub: `python3 tools/release/notes.py <نسخة>`."""

import sys

VERSION = sys.argv[1]

print(f"""مترجم **عين** {VERSION} جاهز للتشغيل، من غير بايثون ولا مترجم سي ولا رابط. كل أرشيف فيه المترجم والمكتبة
القياسية جنبه، والأمثلة، و`اقراني.md` بيقول تشغّله إزاي على منصته.

| المنصة | الملف |
|---|---|
| لينكس x64 | `ain-{VERSION}-linux-x64.tar.gz` |
| لينكس arm64 | `ain-{VERSION}-linux-arm64.tar.gz` |
| ماك Apple Silicon | `ain-{VERSION}-macos-arm64.tar.gz` |
| ماك إنتل | `ain-{VERSION}-macos-x64.tar.gz` (من طريق سي، شوف `اقراني.md`) |
| ويندوز x64 | `ain-{VERSION}-windows-x64.zip` |
| ويندوز arm64 | `ain-{VERSION}-windows-arm64.zip` |

```
tar xzf ain-{VERSION}-linux-x64.tar.gz
cd ain-{VERSION}-linux-x64
./عين شغّل examples/أهلا.عين
```

على ماك، لو الأرشيف اتنزّل من المتصفح: `xattr -dr com.apple.quarantine .` جوه المجلد مرة واحدة. على ويندوز x64
اكتب `--هدف x64` (الافتراضي `arm64`).

كل صورة اتبنت من المصدر لوحده (المرحلة صفر ← المترجم بيبني نفسه لنقطة ثابتة ← كل المنصات)، واتجرّبت على
منصتها: «أهلا يا دنيا»، والمترجم بيبني نفسه هناك ويطلّع نفس البايتات اللي في الأرشيف. المجاميع في `SHA256SUMS`.

---

*English:* prebuilt Ain compiler for Linux, macOS and Windows on x64 and arm64. Unpack and run `./عين شغّل
examples/أهلا.عين` (`.\\عين.exe … --هدف x64` on Windows x64). Every binary is built from source alone and checked on
its own platform to rebuild itself byte for byte. The Intel Mac build goes through the C backend: programs build
to C there and `clang` links them.
""")
