#!/bin/sh
# Run on the host that launches stdio. Keep stdout exclusively for MCP JSON.
set -eu
umask 077
existing=no
if [ "${1-}" = --existing ]; then existing=yes; shift; fi
if [ "$#" -ne 1 ]; then
  echo '用法：sh install-local.sh [--existing] /absolute/data-dir' >&2
  exit 2
fi
case "$1" in /*) ;; *) echo '请提供数据目录的绝对路径，例如 "$HOME/dieshi-private-trial"' >&2; exit 2 ;; esac
if [ "$(id -u)" = 0 ]; then
  echo '请切换到实际运行小机的普通账号，不要使用 sudo 或 root 安装。' >&2
  exit 2
fi
if [ -L "$1" ]; then echo '请指定实际目录，不用软链接。' >&2; exit 2; fi
if [ "$existing" = yes ]; then
  if [ ! -f "$1/pilot.sqlite" ]; then echo '没有找到已有库 pilot.sqlite，未创建新库。请核对目录。' >&2; exit 2; fi
elif [ -e "$1" ]; then
  echo '路径已存在，未覆盖。选一个不存在的目录；确认是自己的叠时试用库后，可用 --existing 复用。' >&2
  exit 2
fi
CDPATH='' cd -P "$(dirname "$0")"
python=''
for candidate in python3 python3.14 python3.13 python3.12 python3.11; do
  if command -v "$candidate" >/dev/null 2>&1 &&
     "$candidate" -I -S -B -c 'import sys,sqlite3; sys.exit(0 if sys.version_info >= (3,11) else 1)' >/dev/null 2>&1; then
    python=$candidate
    break
  fi
done
if [ -z "$python" ]; then
  echo '未找到带 sqlite3 的 Python 3.11 或更高版本。请在运行小机的账号下检查 PATH，推荐 3.11–3.14。未写入数据目录。' >&2
  exit 2
fi
echo "使用 $(command -v "$python")；自检只用临时数据。" >&2
"$python" -I -S -B . check >&2
if [ "$existing" = yes ]; then
  exec "$python" -I -S -B . setup --root "$1" --existing
fi
exec "$python" -I -S -B . setup --root "$1"
