#!/usr/bin/env python3
"""بيجرّب أرشيف إصدار على منصته: بيفكّه في مجلد مؤقت ويتأكد من حاجتين.

1. «أهلا يا دنيا»: المترجم من الأرشيف بيبني ويشغّل `examples/أهلا.عين` بالمكتبة اللي جنبه، من غير
   `--مكتبة` (ماك إنتل: سي و`clang`).
2. نقطة الثبات: المترجم من الأرشيف بيبني نفسه من مصدر المستودع على المنصة دي، والناتج لازم يبقى نفس
   الملف اللي في الأرشيف بالبايت (اتبنى على لينكس arm64؛ البناء مش بيفرق مع المضيف).

    python3 tools/release/smoke.py <أرشيف> <منصة>
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
LIB0 = os.path.join(ROOT, "bootstrap", "مكتبة٠")
ENTRY = os.path.join(ROOT, "مترجم", "عين.عين")

# المنصة: (الهدف، التراكب)
SELF = {
    "linux-x64": ("لينكس-x64", "تراكب_لينكس"),
    "linux-arm64": ("لينكس-arm64", "تراكب_لينكس"),
    "macos-arm64": ("ماك-arm64", "تراكب_ماك"),
    "windows-x64": ("x64", None),
    "windows-arm64": ("arm64", None),
}


def run(argv: "list[str]", cwd: str | None = None) -> str:
    print("$", " ".join(argv), flush=True)
    done = subprocess.run(argv, cwd=cwd, capture_output=True, timeout=1800)
    out = done.stdout.decode("utf-8", "replace") + done.stderr.decode("utf-8", "replace")
    print(out[-4000:], flush=True)
    if done.returncode != 0:
        sys.exit("وقع (%d): %s" % (done.returncode, " ".join(argv)))
    return out


def unpack(path: str, into: str) -> str:
    if path.endswith(".zip"):
        with zipfile.ZipFile(path) as z:
            z.extractall(into)
    else:
        with tarfile.open(path) as t:
            t.extractall(into, filter="tar")
    (top,) = os.listdir(into)
    return os.path.join(into, top)


def main() -> None:
    archive, platform = os.path.abspath(sys.argv[1]), sys.argv[2]
    work = tempfile.mkdtemp(prefix="ain-smoke-")
    top = unpack(archive, os.path.join(work, "pkg"))
    exe = os.path.join(top, "عين.exe" if platform.startswith("windows") else "عين")
    if not os.access(exe, os.X_OK):
        sys.exit("المترجم مش قابل للتشغيل: " + exe)

    # ١. أهلا يا دنيا، بالمكتبة اللي جنب المترجم.
    hello = os.path.join("examples", "أهلا.عين")
    if platform == "macos-x64":
        c = os.path.join(work, "أهلا.c")
        run([exe, "ابني", hello, "--هدف", "سي-ماك-x64.هدف", "--ناتج", c], cwd=top)
        prog = os.path.join(work, "أهلا")
        run(["bash", os.path.join(top, "اربط-ماك-x64.sh"), c, prog])
        out = run([prog])
    else:
        target = ["--هدف", SELF[platform][0]] if platform.startswith("windows") else []
        out = run([exe, "شغّل", hello, *target], cwd=top)
    if "أهلا يا دنيا" not in out:
        sys.exit("«أهلا يا دنيا» ما طلعتش")

    # ٢. نقطة الثبات (ماك إنتل اتعملت في mac-x64.sh من طريق سي).
    if platform in SELF:
        target, overlay = SELF[platform]
        again_dir = os.path.join(work, "تاني")
        os.makedirs(again_dir)
        again = os.path.join(again_dir, os.path.basename(exe))
        flags = ["--من_غير_مخزن", "--مكتبة", LIB0, "--هدف", target]
        if overlay:
            flags += ["--تراكب", os.path.join(ROOT, "bootstrap", overlay)]
        run([exe, "ابني", ENTRY, *flags, "--ناتج", again], cwd=ROOT)
        with open(exe, "rb") as a, open(again, "rb") as b:
            if a.read() != b.read():
                sys.exit("المترجم بنى نفسه بايتات مختلفة على %s" % platform)
        print("نقطة الثبات على %s" % platform)

    shutil.rmtree(work, ignore_errors=True)
    print("تمام: %s" % os.path.basename(archive))


if __name__ == "__main__":
    main()
