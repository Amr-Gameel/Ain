#!/bin/sh
# بيركّب أحدث إصدار من عين على لينكس أو ماك:
#
#   curl -fsSL https://raw.githubusercontent.com/Amr-Gameel/Ain/main/install.sh | sh
#
# بيعرف النظام والمعالج، وبينزّل الأرشيف من صفحة الإصدارات، وبيفكّه في ‎~/.ain/ain-<نسخة>-<منصة>‎، وبيخلّي
# ‎~/.ain/current‎ يشاور عليه. المتغيرات: AIN_VERSION=v0.3.0 لنسخة معيّنة، وAIN_HOME لمكان غير ‎~/.ain‎.
set -eu

repo=Amr-Gameel/Ain
home=${AIN_HOME:-$HOME/.ain}

say() { printf '%s\n' "$*"; }
die() { printf 'عين: %s\n' "$*" >&2; exit 1; }

command -v curl >/dev/null 2>&1 || die "محتاج curl"
command -v tar >/dev/null 2>&1 || die "محتاج tar"

case $(uname -s) in
    Linux) os=linux ;;
    Darwin) os=macos ;;
    *) die "النظام ده مش مدعوم هنا: $(uname -s). على ويندوز استعمل install.ps1" ;;
esac
case $(uname -m) in
    x86_64 | amd64) arch=x64 ;;
    aarch64 | arm64) arch=arm64 ;;
    *) die "المعالج ده مش مدعوم: $(uname -m)" ;;
esac
# طرفية ماك شغّالة تحت Rosetta بتقول x86_64 على جهاز Apple Silicon: خد النسخة الأصلية.
if [ "$os" = macos ] && [ "$arch" = x64 ] && [ "$(sysctl -n hw.optional.arm64 2>/dev/null || echo 0)" = 1 ]; then
    arch=arm64
fi

tag=${AIN_VERSION:-}
if [ -z "$tag" ]; then
    tag=$(curl -fsSL "https://api.github.com/repos/$repo/releases/latest" |
        sed -n 's/.*"tag_name"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p' | head -n 1)
    [ -n "$tag" ] || die "مش لاقي آخر إصدار على GitHub"
fi
version=${tag#v}
name="ain-$version-$os-$arch"
url="https://github.com/$repo/releases/download/$tag/$name.tar.gz"

say "بنزّل عين $version ($os-$arch)…"
mkdir -p "$home"
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
curl -fL --progress-bar "$url" -o "$tmp/$name.tar.gz" || die "التنزيل وقع: $url"
tar xzf "$tmp/$name.tar.gz" -C "$tmp"
rm -rf "${home:?}/$name"
mv "$tmp/$name" "$home/$name"
rm -f "$home/current"
ln -s "$name" "$home/current"

"$home/current/عين" أهداف >/dev/null 2>&1 || die "المترجم اتنزّل بس مش بيشتغل على الجهاز ده"

say "عين $version اتركّبت في $home/$name"
case ":$PATH:" in
    *":$home/current:"*) say "جرّب: عين شغّل $home/current/examples/أهلا.عين" ;;
    *)
        say ""
        say "زوّد السطر ده على ‎~/.bashrc‎ أو ‎~/.zshrc‎ عشان تكتب «عين» من أي مكان:"
        say "  export PATH=\"$home/current:\$PATH\""
        say ""
        say "وبعدها جرّب: عين شغّل $home/current/examples/أهلا.عين"
        ;;
esac
