#!/usr/bin/env bash
# بيربط ملف سي طلّعه عين بـ«--هدف سي-ماك-x64.هدف» على ماك إنتل:  ./اربط-ماك-x64.sh برنامج.c برنامج [خيارات clang…]
#
# على ماك إنتل (بس) `libSystem` لسه فيها النسخ القديمة بـ`ino_t` ٣٢ بت تحت الأسامي العادية، والجديدة اسمها
# `$INODE64` (ترويسات آبل بتبدّلها لوحدها، وملف عين مالوش ترويسات). من غير التبديل ده `fstat` بيملا `struct stat`
# بالتخطيط القديم (الحجم في مكان تاني) و`readdir` بيرجّع `d_name` على إزاحة ٨ مش ٢١. على arm64 مفيش غير نسخة واحدة.
set -euo pipefail
[ $# -ge 2 ] || { echo "الاستعمال: $0 برنامج.c برنامج [خيارات clang…]" >&2; exit 2; }
src=$1 exe=$2
shift 2
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
sed -E 's/^([a-z0-9_]+ \*?(fstat|fstatat|lstat|stat|opendir|fdopendir|readdir)\([^)]*\));$/\1 __asm__("_\2$INODE64");/' \
    "$src" > "$tmp/x64.c"
clang -O2 -w -fno-sanitize=undefined -mmacosx-version-min=11.0 "$@" "$tmp/x64.c" -o "$exe"
