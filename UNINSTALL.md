# 停用、备份、升级和回退

1. 在宿主停用本次新增的 dieshi 条目并断开会话。只移除该条目，保留其余工具。若启用远程服务，停止对应进程，撤销专用令牌和代理路由，不动共用认证服务。关闭本地管理页及进程。
2. 完全停止读写后，在自己的受限目录备份整个数据目录。下例从 INSTALL.md 的 DB 路径出发。变量在新终端需重新设置。每次新建备份，检查结果应为 ok。

```sh
DB="$HOME/.local/share/dieshi/pilot-01"
umask 077
SAVE=$(mktemp -d "$HOME/dieshi-backup.XXXXXXXX") &&
  cp -Rp "$DB" "$SAVE/store" &&
  python3 -I -S -B -c 'import sqlite3,sys,pathlib; p=pathlib.Path(sys.argv[1]).as_uri(); print(sqlite3.connect(p+"?mode=ro",uri=True).execute("PRAGMA integrity_check").fetchone()[0])' "$SAVE/store/pilot.sqlite"
```

3. 记录源码版本和配置位置。升级时用另一目录放新源码，先运行 check。复制备份至全新目录，只在副本上用新版本 setup --existing 和 status，验证后切换条目。若提示版本不符则停止，不要直接迁移唯一副本。
4. 回退时关闭新进程，切回旧源码和对应旧库，再复核工具列表。新旧库的差异不会自动合并。恢复备份时使用原账号，将备份的 store 复制到一个不存在的目录，用 --existing 重新生成配置。检查权限与试验记录后再接回。
5. 卸载默认保留数据。确认无其他引用后可移走源码。只有测试者明确要求清除数据时再单独处理对应目录及备份。断开工具不会清除已交给前端或模型的资料。
