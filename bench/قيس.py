"""مقياس M10 (خريطة الطريق): كل برنامج في bench/ بعين وبسي، والنسبة لـ clang -O2 على نفس الجهاز.

    python bench/قيس.py AIN.exe [--مرات N] [--اعلام "-O1"] [--بس اسم]

بيبني النسخة السي بـ clang -O2 (مكتبة سي بتاعة MSVC على ويندوز، وSDK الجهاز على ماك) والنسخة العين
بالمترجم المدّي (للمضيف، من غير «--هدف»)، وبيتأكد إن
الخرجين زي بعض (وإلا الرقم مالوش معنى)، وبيشغّل كل واحد N مرات وبياخد الأقل. وفي الآخر وقت
المترجم وهو بيبني نفسه. القبول: كل نسبة ≤ ١٫٥، والبناء الذاتي < ٣٠ ثانية.
"""

from __future__ import annotations

import argparse
import glob
import os
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT = os.path.dirname(HERE)
VC = r"C:\Program Files\Microsoft Visual Studio\2022\Community\VC\Tools\MSVC\14.44.35207"
SDK = r"C:\Program Files (x86)\Windows Kits\10"
SDKV = "10.0.26100.0"


def clang(source: str, out: str) -> None:
    if sys.platform == "darwin":
        # على ماك: clang الجهاز وlibSystem، زي ما المترجم بيبني الصورة الأصلية للمضيف.
        subprocess.run(["clang", "-O2", source, "-o", out], check=True, capture_output=True, timeout=300)
        return
    cmd = ["clang", "-O2", "--target=aarch64-pc-windows-msvc",
           "-isystem", os.path.join(VC, "include"),
           "-isystem", os.path.join(SDK, "Include", SDKV, "ucrt"),
           "-isystem", os.path.join(SDK, "Include", SDKV, "um"),
           "-isystem", os.path.join(SDK, "Include", SDKV, "shared"),
           source, "-fuse-ld=lld",
           "-L", os.path.join(VC, "lib", "arm64"),
           "-L", os.path.join(SDK, "Lib", SDKV, "ucrt", "arm64"),
           "-L", os.path.join(SDK, "Lib", SDKV, "um", "arm64"), "-o", out]
    subprocess.run(cmd, check=True, capture_output=True, timeout=300)


def best(exe: str, times: int) -> "tuple[float, bytes]":
    out = b""
    fastest = float("inf")
    for _ in range(times):
        start = time.perf_counter()
        done = subprocess.run([exe], capture_output=True, timeout=600)
        took = time.perf_counter() - start
        if done.returncode != 0:
            raise RuntimeError("%s: كود %d\n%s" % (exe, done.returncode, done.stderr.decode("utf-8", "replace")))
        out = done.stdout
        fastest = min(fastest, took)
    return fastest, out


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("ain")
    ap.add_argument("--مرات", dest="times", type=int, default=3)
    ap.add_argument("--اعلام", dest="flags", default="-O1")
    ap.add_argument("--بس", dest="only", default="")
    ap.add_argument("--من_غير_بناء_ذاتي", dest="noself", action="store_true")
    args = ap.parse_args()
    ain = os.path.abspath(args.ain)
    tmp = tempfile.mkdtemp(prefix="ain-bench-")
    rows = []
    worst = 0.0
    for source in sorted(glob.glob(os.path.join(HERE, "*.عين"))):
        name = os.path.basename(source)[:-len(".عين")]
        if args.only and args.only not in name:
            continue
        c_source = os.path.join(HERE, name + ".c")
        c_exe = os.path.join(tmp, "c_%d.exe" % len(rows))
        a_exe = os.path.join(tmp, "a_%d.exe" % len(rows))
        clang(c_source, c_exe)
        built = subprocess.run([ain, "ابني", source, "--مكتبة", os.path.join(PROJECT, "مكتبة"),
                                *args.flags.split(), "--ناتج", a_exe], capture_output=True, timeout=600)
        if built.returncode != 0:
            print("%s: البناء فشل\n%s" % (name, built.stderr.decode("utf-8", "replace")[:2000]))
            return 1
        c_time, c_out = best(c_exe, args.times)
        a_time, a_out = best(a_exe, args.times)
        if c_out.replace(b"\r\n", b"\n") != a_out.replace(b"\r\n", b"\n"):
            print("%s: الخرج مختلف\n  سي:  %r\n  عين: %r" % (name, c_out[:200], a_out[:200]))
            return 1
        ratio = a_time / c_time
        worst = max(worst, ratio)
        rows.append((name, c_time, a_time, ratio))
        print("%-14s  سي %6.3f ث   عين %6.3f ث   ×%.2f" % (name, c_time, a_time, ratio), flush=True)
    if rows:
        product = 1.0
        for row in rows:
            product *= row[3]
        print("الوسط الهندسي ×%.2f، والأسوأ ×%.2f" % (product ** (1.0 / len(rows)), worst))
    if not args.noself and not args.only:
        out = os.path.join(tmp, "عين.exe")
        # على ماك المترجم بيتبني للمضيف من خلال التراكب (خطة-ماك.md).
        host = []
        if sys.platform == "darwin":
            out = os.path.join(tmp, "عين")
            host = ["--تراكب", os.path.join(PROJECT, "bootstrap", "تراكب_ماك"), "--هدف", "ماك-arm64"]
        start = time.perf_counter()
        done = subprocess.run([ain, "ابني", os.path.join(PROJECT, "مترجم", "عين.عين"), "--مكتبة",
                               os.path.join(PROJECT, "bootstrap", "مكتبة٠"), *host, *args.flags.split(),
                               "--من_غير_مخزن", "--ناتج", out],
                              capture_output=True, timeout=900, cwd=PROJECT)
        took = time.perf_counter() - start
        print("المترجم بيبني نفسه (%s): %.2f ث%s" % (args.flags, took, "" if done.returncode == 0 else " — فشل"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
