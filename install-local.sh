#!/bin/sh
# Run on the machine that will actually host the stdio process.
set -eu
umask 077
if [ "$#" -ne 1 ]; then
  echo '用法：sh install-local.sh /absolute/new-data-dir' >&2
  exit 2
fi
case "$1" in /*) ;; *) echo '数据目录需使用绝对路径' >&2; exit 2 ;; esac
if [ "$(id -u)" = 0 ]; then echo '请使用独立普通账号' >&2; exit 2; fi
if [ -e "$1" ] || [ -L "$1" ]; then echo '路径已存在，未覆盖。已有库请用 doctor --root 检查。' >&2; exit 2; fi
CDPATH='' cd -P "$(dirname "$0")"
python3 -I -S -B . check >&2
exec python3 -I -S -B . setup --root "$1"
