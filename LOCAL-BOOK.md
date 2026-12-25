# 在另一个窗口里，仍然按你新确认的说法来

第一件事是打开原来的对话，接着聊你刚刚纠正过的人或事。叠时只提供当前依据，不让你重讲来龙去脉。这个目标已经在本机书页和受控接入中分层测试。普通聊天能否每轮都做到，要看每一个宿主。

## 先试什么

- 在 Mac 运行下文的 packaging/build.py 后，双击输出目录里的「01-打开纸上试用室.command」。以“阿禾”为例，点开启称呼插件并预览，确认，移除插件，换窗，再点试一轮。试用回复由规则产生。心潮模拟只留在本地，切换窗口关闭。
- 「02-打开本人书页.command」启动本人界面，先确认空库的位置。可以直接写一条主题和现在的说法。称呼插件只在明确选择后启用。在本地核对收起旧称呼、同主题修订、暂停、恢复和撤下。历史可见，暂停或撤下不会复用旧版。撤下保留审计记录，不提供物理擦除。
- 两个脚本在 Mac 上运行，使用 Python 3.11 及以上版本和标准库。仅在 3.13、3.14 测过。各自的文件在 ~/Library/Application Support/叠时-纸上试用室 和 ~/Library/Application Support/叠时-个人书页。两个目录使用不同身份。本人页必须明确创建，已有目录不重建。退出请点右上角，或在启动终端按 Control+C。仅关闭浏览器标签页会保留终端进程。
- 数据为本机 SQLite 明文。目录和库文件仅当前系统账户可读写。不要输入密钥，避免将页面连接、终端截图、配置和备份交给别人。同一账户中的其他进程仍需信任。权限异常时先核对原目录，不能靠打开空库绕过。
- 旧程序不理解新账页。它可以继续读自己的 RC15 表，不一定识别新增停用和纠正。请勿让另一版程序直连本人的库。这也是使用独立试用目录的原因。

## 从源码启动

以下命令在本源码根目录执行。可用其他新路径替换例子。数据路径应为本机绝对路径，父目录必须存在。不要使用正式库、其他人的目录或符号链接。

```sh
python3 -ISB . demo --home "$HOME/Library/Application Support/叠时-纸上试用室"
python3 -ISB . personal --home "$HOME/Library/Application Support/叠时-个人书页"
python3 -ISB . personal-readonly --home "$HOME/Library/Application Support/叠时-个人书页"
```

一次只启动需要的入口。前两条可以用 --no-browser 关闭自动打开页面。第三条只用于本机支持 stdio 的 MCP 客户端，正常情况下会在标准输入上等待初始化。本人页的“查看目录和只读接入方式”会生成本机配置供可信宿主使用。没有自动注册、全局服务、网络地址或自动安装。仅提供 status 和 recall，按题给 1200 字节内的资料块或清空信号。显示只读的工具清单无法约束其他宿主自己的记忆。日常连接必须另外实测宿主和模型行为。

备份请使用本人页“另存备份”。复制当前数据库后进行完整性检查，不覆盖任何已有目录。恢复示意如下。将两个占位路径替换为本机已核实的备份和一个尚不存在的新目录。核对新目录后再独立打开，不会自动重新绑定原会话。

```sh
python3 -ISB . personal --restore-from "/绝对路径/已验证的备份" --home "/绝对路径/未占用的恢复目录"
```

要移除本次接入，先在相应宿主停用插件、撤销会话许可，移除新增的个人 stdio 条目，关闭书页和测试进程。保留独立资料目录和备份。无需修改原服务或用旧快照覆盖在线数据。

## 哪部分独立了

| 层 | 当前职责 | 不可自行做的事 |
|---|---|---|
| dieshi_core | 数据布局、本人确认的修订链、触发索引、来源定位、主体与私有或工作范围、停用与撤回、预算、快照、热插拔许可 | 加载模型、发现第三方可执行代码、主动对外写入 |
| dieshi_plugins | 称呼草稿、六个旧能力的受限只读适配、换说法参考、心潮事件 | 从对话自领权限、覆盖原库、批准草稿 |
| dieshi_host | 本机本人页、示例页、只读 MCP、命令事件过滤、授权连接适配 | 把登录、同意、审批权交给模型 |
| dieshi_trial | 原 RC37 兼容实现、独立 Hermes 会话、教学与演练 | 不把原入口当作只运行新核心的证明 |

在全新目录里只复制 dieshi_core 就可以建库、确认、查询、换窗、重开和恢复。核心只依赖标准库。为了与旧格式共处，表结构仍保留旧能力的列。原 RC37 的完整教学、出题、跨学科组合、旧网页和主动活动仍在兼容层。用打包脚本生成的两个本机页面只带运行所需的模块。完整源码见当前分支。所有插件都移除后，直接填写和读取本人已经确认的资料仍能工作。

- 插件目录见 dieshi_host/catalog.json。9 个内置候选均为 private，defaultEnabled 为 false。列出、安装、按版本与完整权限启用、执行是四个独立动作。内置清单不启用第三方仓库。
- 只允许宿主提供预先审核过的函数。目录只是说明资料。安装、替换、移除或撤销改变授权代次。窗口令牌绑定会话和版本，返回前复验。关闭窗口不把许可传给新窗口。插件运行在同一 Python 进程中，不适合执行不受信任的代码。撤销无法逆转已经发送的外部操作。
- 原文、摘要和推测必须分别保存。模型建议只能作为推测，不能通过本人批准接口转正。本人从可信界面另外确认的版本包含来源摘要值，可选会话和消息定位。历史页面只向本人返回这些定位。能定位不代表逐字核实，对摘要不得标为当事人原话。
- 本轮先按权限、明确拒绝、作品与转述、资料状态、来源冲突、触发词、长度等条件筛选。只投递当前版本。窗口要应用 clear 或 replace，不能把资料块写回下一轮历史。发出答案前按同一张请求凭据和版本复查。紧接着的代词追问只有一次否决检查，不能用前一轮凭据重新取出人物说明。
- 称呼检查是中文规则和停用词匹配。可能漏掉新隐喻，也可能挡住同一句里谈到另一个人的亲属。仅接只读 MCP 的客户端不会自动拦截模型以后的输出。接入方需要调用 Window.finish 或使用有出站检查的专用入口。主体与事实不明时先核对，不能用旧摘要补出他人原话。
- 称呼插件 1.0.1 将易混淆的昵称和自称归因展开为有限的词句。例如，虚构人物的关系纠正可挡住“他是我的崽”，同一段里的“小海豚是我的崽”仍可通过。个人页先展示范围和词句数量，展开可逐组核对。取消不写入。确认后只存核对过的词句，换窗、重启和移除插件后仍生效，检索时不把停用词发给模型。升级不补写已核准的旧记录。需要扩大检查范围时应重新预览和核准。
- 本人直接核对的私人停用清单最多 320 项，每项最多 40 字。普通表单仍限 48 项。触发词上限仍为 16 项。核心按字面匹配，没有加载外部规则或插件程序。核对时仍需留意多个人同句、否定陈述和罕见表达。
- 仅在本库已核准正反例、无其他证据且明确启用时使用换说法扩展。结果只作参考。代码不下载权重，离线 BGE 验证使用 Qdrant/bge-small-zh-v1.5 的 46fbe35fd4374a00fee7de77dfddaeb6dd6a2c59 快照。校验值见 dieshi_plugins/bge.py。向量推理依赖单独提供的 onnxruntime、tokenizers、numpy 与已核实权重。系统中文向量辅助程序见 dieshi_plugins/zh_sentence.swift。两个启动脚本都不会自动使用它们。

## 示例事件链路

本候选只含虚构的目标名、工具名和事件短句。接入方使用自己的受控替身演练。这里没有提供真实写入配置。本人书页的只读接入不依赖它。

1. 只有已经核对主体、会话和真实人类事件的本机宿主才能使用 dieshi_host/official.py。按会话绑定专用队列。宿主自己提供同意状态和已授权的 MCP 连接。不要从用户输入读取 URL、目标、权限、凭据或转发文本。
2. 宿主可在自己的事件回调中调用 Official.event，也可在获准的持有期内使用 dieshi_host/relay.py 的 local_receiver 和 dieshi_host/work_hook.py。命令只将筛选后的事件名、会话号、轮次号和停止标记送到短期本机套接字。完整提示仅用于本机检查拒绝记录，不读 transcript，不输出上下文。接收方再检查独立的 verified_human_event。无可靠的人类事件凭据时拒绝。
3. UserPromptSubmit 和同轮 Stop 缺一不可。中断、非本人、回放、重复完成、工具子轮和已失效授权不新增写入。落盘只有散列去重号、状态、租约、时间和回执元数据。载荷为固定短句和去重号。写之前先读状态，收到回执后读回核对。没有确认证据时不报告成功。拿到回执后的重试只读。未确认结果仅用原号，过期或多次失败转人工核对。宿主重连后才调用 recover，没有轮询定时器。
4. dieshi_host/mcp_heartwave.py 连接宿主已经验证的异步 SDK 会话。事件处理在独立线程，保留原会话、原服务，不收密钥，只接受指定两项调用。tests/check_heartwave_sdk.py 使用独立替身进程复验这条路径。没有把测试授权接到生产账号。
5. 个人本机入口没有安装常驻钩子。云端能否触发由工作区和宿主决定，不能把本机命令当成云端订阅。参阅 [Work 事件入口](https://learn.chatgpt.com/docs/hooks)、[MCP 事件方向](https://developers.openai.com/plugins/build/mcp-events) 和 [自定义 MCP 连接](https://help.openai.com/en/articles/12584461-connecting-custom-mcp-servers-in-chatgpt)。

## 复验

```sh
python3 -ISB . smoke
python3 -ISB . check --full
python3 -ISB . bench
python3 -ISB evaluation/review_probe.py
python3 -ISB evaluation/review_probe.py --extra
python3 -ISB evaluation/address_conversation.py
python3 -ISB evaluation/scale_local.py
python3 -ISB packaging/build.py "/绝对路径/不存在的新打包目录"
```

以下各命令需要另备对应的 SDK、离线资产或原宿主源码。使用兼容的解释器。完整测试在临时库上监听本机回环和 Unix 套接字。仅运行这些测试不会向真实心潮发送事件。

```sh
python3 -ISB . check --full --hermes "$HERMES_SOURCE" "$SDK_SITE_PACKAGES"
python3 -ISB tests/check_personal_sdk.py "$SDK_SITE_PACKAGES"
python3 -ISB tests/check_heartwave_sdk.py "$SDK_SITE_PACKAGES"
"$BGE_PYTHON" -IB evaluation/optional_semantics.py --bge "$ASSETS" evaluation/extra_recall.json
"$BGE_PYTHON" -IB evaluation/new_topics.py "$ASSETS"
"$BGE_PYTHON" -IB evaluation/frozen_check.py "$ASSETS"
```

evaluation/address_conversation.py 的 40 个虚构问答通过本人页后端重放。可选参数为另一个已核实的叠时源码根目录或试用包中的程序目录。只对临时库做一次虚构确认，重启、移除插件后再核对回复，退出时清理临时库。这里不连接模型，也不使用真实草稿。

evaluation/scale_local.py 的对账与存储负载是两组不同的纯合成试验。dieshi_core/import_review.py 只对来源映射和摘要做预审，不提交导入。不能以此证明真实旧档、权限、原文或生产迁移已核对。

## 检查交付页面

在 Mac 上安装过 Playwright 的 Node 环境中，可用下列脚本复核刚从本源码构建的包。参数依次是可信构建目录与空证据目录。浏览器默认为本机 Chrome，可用 CHROME_BIN 指定路径。测试设置临时 HOME，使用虚构材料，结束后只清理自己的临时测试目录。测试脚本和浏览器依赖不是用户打开书页的前置条件。

```sh
node evaluation/trial_browser.cjs "$BUNDLE" "$PROOF"
node evaluation/book_browser.cjs "$BUNDLE" "$PROOF"
```
