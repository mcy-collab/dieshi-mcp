#!/bin/zsh -f
set -eu
umask 077
here=$(cd -P -- "$(dirname -- "$0")" && pwd)
kind='@KIND@'
flags=()
if (( $# == 1 )) && [[ "$1" == "--no-browser" ]]; then
    flags=(--no-browser)
elif (( $# == 3 )) && [[ "$kind" == "personal" && "$1" == "--no-browser" && "$2" == "--draft" && -f "$3" && ! -L "$3" ]]; then
    flags=(--no-browser --draft "$3")
elif (( $# > 0 )); then
    print -u2 '请直接双击此入口，不需要附加参数。'
    exit 2
fi
runtime=''
for candidate in /Library/Frameworks/Python.framework/Versions/3.13/bin/python3 /usr/local/bin/python3 /opt/homebrew/bin/python3 "$HOME/.local/bin/python3.14" /usr/bin/python3; do
    if [[ -x "$candidate" ]] && "$candidate" -ISB -c 'import sys,sqlite3;raise SystemExit(sys.version_info<(3,11))' 2>/dev/null; then
        runtime="$candidate"
        break
    fi
done
if [[ -z "$runtime" ]]; then
    print -u2 '这台 Mac 需要带 SQLite 的 Python 3.11 或以上版本。原有记录没有变动。'
    exit 2
fi
storage="$HOME/Library/Application Support"
if [[ ! -d "$storage" ]]; then
    print -u2 '没有找到当前用户的应用支持目录。为避免切换到另一个库，启动已停止。'
    exit 2
fi
if [[ "$kind" == "personal" ]]; then
    folder="$storage/叠时-个人书页"

else
    folder="$storage/叠时-纸上试用室"
fi
print '请保留这个窗口。用完点击页面右上角结束，或回到这里按 Control+C。'
exec "$runtime" -ISB "$here/程序" "$kind" --home "$folder" "${flags[@]}"
