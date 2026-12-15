#!/usr/bin/env python3
"""بيحزّم صور المترجم اللي build.sh (وmac-x64.sh) طلّعوها: أرشيف لكل منصة، وملف SHA256SUMS.

كل أرشيف فيه مجلد واحد ``ain-<نسخة>-<منصة>/``:

    عين (أو عين.exe)   المترجم
    مكتبة/             المكتبة القياسية — المترجم بيلاقيها جنبه لوحده
    مترجم/أهداف/       واصفات اللوحات والأهداف («--لوحة»، وبتتدوّر جنب المكتبة)
    examples/          أمثلة
    README.md          README المستودع
    اقراني.md          إزاي تشغّله على المنصة دي

لينكس وماك ‎.tar.gz‎ (عشان صلاحية التشغيل)، وويندوز ‎.zip‎ (الأسامي UTF-8 بعلامتها).

    python3 tools/release/package.py --نسخة 0.3.0 [--ناتج build/release] [--منصة linux-x64 …]
"""

from __future__ import annotations

import argparse
import hashlib
import os
import re
import shutil
import sys
import tarfile
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

PLATFORMS = {
    # المنصة: (اسم المترجم، الهدف اللي بيتكتب في «اقراني»)
    "linux-x64": ("عين", "لينكس-x64"),
    "linux-arm64": ("عين", "لينكس-arm64"),
    "macos-arm64": ("عين", "ماك-arm64"),
    "macos-x64": ("عين", None),
    "windows-x64": ("عين.exe", "x64"),
    "windows-arm64": ("عين.exe", "arm64"),
}

COMMON = """# عين {version} — {platform}

المترجم جاهز من غير تثبيت: فكّ الأرشيف في أي مكان، والمترجم بيلاقي `مكتبة/` جنبه لوحده.
حط المجلد ده على `PATH` لو عايز تكتب `عين` من أي حتة.

```
{run}
```

اكتب `{exe} مساعدة` تشوف كل الأوامر، و`{exe} أهداف` تشوف كل الأهداف اللي يقدر يبني لها (المترجم ده
بيبني لأي هدف فيهم من أي منصة). الكتاب والمرجع في `docs/` في المستودع: https://github.com/Amr-Gameel/Ain

*English:* unpack anywhere and run `{exe}` from this folder (it finds `مكتبة/` next to itself). The commands are
Arabic: `ابني` build, `شغّل` run, `اختبر` test, `افحص` check, `مساعدة` help.
"""

RUN = {
    "linux": "./عين شغّل examples/أهلا.عين\n./عين ابني examples/أهلا.عين --ناتج أهلا",
    "macos-arm64": "./عين شغّل examples/أهلا.عين\n./عين ابني examples/أهلا.عين --ناتج أهلا",
    "windows": ".\\عين.exe شغّل examples\\أهلا.عين --هدف {target}\n"
               ".\\عين.exe ابني examples\\أهلا.عين --هدف {target} --ناتج أهلا.exe",
    "macos-x64": "./عين ابني examples/أهلا.عين --هدف سي-ماك-x64.هدف --ناتج أهلا.c\n./اربط-ماك-x64.sh أهلا.c أهلا && ./أهلا",
}

NOTES = {
    "macos-arm64": """
**ماك:** الأرشيف لو اتنزّل من المتصفح، ماك بيعلّم عليه («quarantine») ومش هيشغّله لإنه مش موقّع من مطوّر
معروف عند آبل. شيل العلامة مرة واحدة:

```
xattr -dr com.apple.quarantine .
```
(*English:* clear the quarantine flag once with the command above; `curl` downloads don't get it.)
""",
    "macos-x64": """
**ماك إنتل:** المترجم ده مبني من طريق سي، ومفيش لسه كاتب صور ماك x64 أصلي. فالبرامج على الجهاز ده بتطلع ملف
سي (`--هدف سي-ماك-x64.هدف`، الملف جنب المترجم)، و`اربط-ماك-x64.sh` بيربطه بـ`clang` بتاع Xcode Command Line Tools
(ما تربطوش بـ`clang` لوحده: السكربت بيبدّل أسامي `$INODE64` اللي ماك إنتل محتاجها للملفات والمجلدات)؛ و`شغّل` و`اختبر`
مش هيشتغلوا هنا من غير `--هدف`. البناء لأي هدف تاني (لينكس، ويندوز، ماك arm64، اللوحات…) شغّال عادي.

الأرشيف لو اتنزّل من المتصفح شيل علامة ماك مرة واحدة: `xattr -dr com.apple.quarantine .`

(*English:* Intel Macs have no native Mach-O x64 writer yet: programs build to C with
`--هدف سي-ماك-x64.هدف` and `./اربط-ماك-x64.sh` links them with `clang`. Cross-building to every other target works as usual.)
""",
    "windows": """
**ويندوز:** الهدف الافتراضي `arm64` على أي جهاز ويندوز (عشان المترجمين يطلّعوا نفس البايتات)، فعلى {machine}
اكتب `--هدف {target}`. ولو الطرفية بتطلّع العربي علامات استفهام، شغّل `chcp 65001` الأول أو استعمل Windows Terminal.

(*English:* the default target on Windows is `arm64`; pass `--هدف {target}` on this machine.)
""",
}


def manifest_version() -> str:
    with open(os.path.join(ROOT, "مترجم", "عين.حزمة"), encoding="utf-8") as handle:
        found = re.search(r'^نسخة\s*=\s*"([^"]+)"', handle.read(), re.M)
    if not found:
        sys.exit("مفيش «نسخة» في مترجم/عين.حزمة")
    return found.group(1)


def readme(version: str, platform: str) -> str:
    exe, target = PLATFORMS[platform]
    family = platform.split("-")[0]
    if family == "windows":
        run = RUN["windows"].format(target=target)
        note = NOTES["windows"].format(target=target, machine="x64" if target == "x64" else "arm64 (ده الافتراضي أصلا)")
        exe_cmd = ".\\" + exe
    else:
        run = RUN.get(platform) or RUN[family]
        note = NOTES.get(platform, "")
        exe_cmd = "./" + exe
    return COMMON.format(version=version, platform=platform, run=run, exe=exe_cmd) + note


def ignore(_directory: str, names: "list[str]") -> "list[str]":
    return [n for n in names if n in ("__pycache__", ".DS_Store") or n.endswith((".pyc", ".exe", ".o"))]


def stage(version: str, platform: str, binaries: str, staging: str) -> str:
    exe, _ = PLATFORMS[platform]
    source = os.path.join(binaries, platform, exe)
    if not os.path.isfile(source):
        sys.exit("مفيش %s — ابني الأول بـtools/release/build.sh" % source)
    name = "ain-%s-%s" % (version, platform)
    top = os.path.join(staging, name)
    shutil.rmtree(top, ignore_errors=True)
    os.makedirs(top)
    shutil.copy2(source, os.path.join(top, exe))
    os.chmod(os.path.join(top, exe), 0o755)
    shutil.copytree(os.path.join(ROOT, "مكتبة"), os.path.join(top, "مكتبة"), ignore=ignore)
    shutil.copytree(os.path.join(ROOT, "مترجم", "أهداف"), os.path.join(top, "مترجم", "أهداف"), ignore=ignore)
    shutil.copytree(os.path.join(ROOT, "examples"), os.path.join(top, "examples"), ignore=ignore)
    shutil.copy2(os.path.join(ROOT, "README.md"), os.path.join(top, "README.md"))
    if platform == "macos-x64":
        for helper in ("سي-ماك-x64.هدف", "اربط-ماك-x64.sh"):
            shutil.copy2(os.path.join(ROOT, "tools", "release", helper), os.path.join(top, helper))
        os.chmod(os.path.join(top, "اربط-ماك-x64.sh"), 0o755)
    with open(os.path.join(top, "اقراني.md"), "w", encoding="utf-8", newline="\n") as handle:
        handle.write(readme(version, platform))
    return top


def files_under(top: str) -> "list[str]":
    found = []
    for directory, dirs, names in os.walk(top):
        dirs.sort()
        for n in sorted(names):
            found.append(os.path.join(directory, n))
    return found


def archive(top: str, platform: str, dist: str) -> str:
    base = os.path.basename(top)
    parent = os.path.dirname(top)
    if platform.startswith("windows"):
        path = os.path.join(dist, base + ".zip")
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
            for f in files_under(top):
                z.write(f, os.path.relpath(f, parent))  # zipfile بيحط علامة UTF-8 للأسامي العربي لوحده
    else:
        path = os.path.join(dist, base + ".tar.gz")

        def clean(info: tarfile.TarInfo) -> tarfile.TarInfo:
            info.uid = info.gid = 0
            info.uname = info.gname = ""
            return info

        with tarfile.open(path, "w:gz", format=tarfile.PAX_FORMAT) as t:
            t.add(top, arcname=base, filter=clean)
    return path


def checksums(dist: str) -> None:
    lines = []
    for n in sorted(os.listdir(dist)):
        if n.endswith((".zip", ".tar.gz")):
            with open(os.path.join(dist, n), "rb") as handle:
                lines.append("%s  %s\n" % (hashlib.sha256(handle.read()).hexdigest(), n))
    with open(os.path.join(dist, "SHA256SUMS"), "w", encoding="utf-8", newline="\n") as handle:
        handle.writelines(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--نسخة", dest="version", default=None, help="الافتراضي «نسخة» في مترجم/عين.حزمة")
    parser.add_argument("--ناتج", dest="out", default=os.path.join(ROOT, "build", "release"))
    parser.add_argument("--منصة", dest="platforms", action="append", choices=sorted(PLATFORMS))
    parser.add_argument("--مجاميع", dest="sums_only", action="store_true", help="SHA256SUMS للأرشيفات اللي في dist بس")
    args = parser.parse_args()

    dist = os.path.join(args.out, "dist")
    os.makedirs(dist, exist_ok=True)
    if args.sums_only:
        checksums(dist)
        return
    version = args.version or manifest_version()
    if version != manifest_version():
        sys.exit("النسخة %s مش زي «نسخة» في مترجم/عين.حزمة (%s)" % (version, manifest_version()))
    staging = os.path.join(args.out, "staging")
    for platform in args.platforms or [p for p in PLATFORMS if p != "macos-x64"]:
        top = stage(version, platform, os.path.join(args.out, "bin"), staging)
        print(archive(top, platform, dist))
    checksums(dist)


if __name__ == "__main__":
    main()
