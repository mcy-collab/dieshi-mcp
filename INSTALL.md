# 安装 · 每位测试者一个目录

内测使用普通 Linux 或 macOS 账号，在自己的电脑或 VPS 上进行。建议 CPython 3.11–3.13，带 sqlite3。本地 stdio 不需要 pip、Docker、域名或模型密钥。首次先用解压后的源码目录，不直接运行压缩包。源码放在固定位置，数据放在源码目录外。

## 从空目录开始

用 Git 克隆维护者给出的仓库，或解压收到的内测 ZIP。进入含 README.md 和 __main__.py 的目录，检查版本与源码。Git 用户可用 git rev-parse HEAD 记录版本。

```sh
python3 -I -S -B -c 'import sys,sqlite3; print(sys.version,sqlite3.sqlite_version)'
python3 -I -S -B . check
```

看到 OK 后再继续。已经在相同版本相同环境通过自检的可直接进行下一步。

```sh
DB="$HOME/.local/share/dieshi/pilot-01"
python3 -I -S -B . setup --root "$DB"
python3 -I -S -B . --root "$DB" status
```

setup 仅新建目录及 pilot.sqlite，向标准输出打印 JSON。首次应看到 counts 为空。目录已存在时不会覆盖。不要使用旧演示命令 init --fixture 或 folio init 初始化测试者的库。数据库内部的 offline-pilot 是功能标识，用户隔离依赖各自的目录、系统账号和宿主绑定。不同用户不共用同一进程或凭据。

## 接到宿主

只合并输出中 mcpServers 下的 dieshi 一项。若宿主用其他结构，按其配置格式原样保留 command 和 args 数组，勿把整条命令填进 command。源码移动后需重新生成配置。重启或刷新该连接，然后用 [TEST.md](TEST.md) 验收。

重新显示只读配置用第一条。仅在明确允许提交候选后改用第二条，二选一。

```sh
python3 -I -S -B . setup --root "$DB" --existing
python3 -I -S -B . setup --root "$DB" --existing --candidates
```

该命令不编辑前端，不会创建公网地址。若客户端只接受 URL 请参阅 [MCP.md](MCP.md)。本地管理端由测试者操作，候选逐条复核，回车跳过、q 退出。

```sh
python3 -I -S -B . --root "$DB" review
```

需要查看修订提案时，在可信主机的本地图形环境运行 `python3 -B -m dieshi_trial.folio open "$DB"`。它只监听回环地址，用完按 Ctrl+C。请勿转发管理链接或将其用作 MCP 地址。无本机浏览器时保持远端只读，直到具备人工复核条件。

## 常见问题

- 目录已存在时先查清归属。确认是本版本创建的空白试用库或已用试用库，才用 --existing。路径必须是绝对路径，不能指向源码内、符号链接或上级跳转。
- 权限错误时核对启动服务的系统用户。POSIX 数据目录应为 0700，库文件为 0600。不要将权限放宽到所有人。
- 看到 1.0.0-rc15 是兼容的旧库格式标识。发布内容以 Git 提交和 RC19 文档为准。
