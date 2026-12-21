#!/bin/zsh
set -u
cd -- "${0:A:h}" || exit 1
for py in /Library/Frameworks/Python.framework/Versions/{3.13,3.14}/bin/python3 /usr/local/bin/python3 /opt/homebrew/bin/python3 python3; do
  if "$py" -I -S -B -c 'import sqlite3,sys;sys.exit(not ((3,11)<=sys.version_info[:2]<=(3,14)))' 2>/dev/null; then
    "$py" -I -S -B evaluation/device.py
    rc=$?
    if [[ $rc != 0 && $rc != 2 && $rc != 3 ]]; then
      echo '验收异常中止，不能判定通过。'
    fi
    if [[ -t 0 ]]; then read -r '?按回车关闭。'; fi
    exit $rc
  fi
done
echo '需要 Python 3.11–3.14 和 sqlite3，未自动安装。'
exit 1
