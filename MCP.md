# 接入与召回

**多库与只读接入**　只读 MCP 仍可能与可写的宿主记忆并存。请先看[专用 Hermes 配置、宿主检查和多库比对](MEMORY-BOUNDARY.md)。

## A · 宿主能执行命令

按 [INSTALL.md](INSTALL.md) 输出配置，在运行 Python 的主机上通过标准输入输出交换逐行 JSON-RPC。用 initialize 协商版本，然后发送 notifications/initialized 和 tools/list。正常宿主自动完成这些动作。单条请求含换行最多 65536 字节。

| 模式 | 可发现的工具 |
| --- | --- |
| stdio 默认 | status、recall |
| stdio 加 --candidates，私人库 | 另有 observe、propose、paraphrase、lesson |
| HTTPS 只读 | recall |
| HTTPS 读取及提案 | recall、propose、request_revision |

以当前连接返回的工具名和参数为准，前端可能添加前缀。recall 可传 `{"query":"风铃编号"}`。核对历史用原话的北京时间日期，例如 `{"query":"昨天的约定","ref":"2030-04-03"}`。先判断证据是否足够，缺证才查。weak、partial、related 和 miss 不可作为已确认的直接答案。以返回资料为线索，核对日期、来源与冲突。

启用候选后可用 propose 提交 `{"note":"风铃编号为七号。","tags":"风铃编号"}`。新候选应是 pending，需在本地复核。审批不通过 MCP 提供。不要给模型任意系统命令权限作为审批途径。

## B · 仅能填写远程 URL

这是高级选项。只提供 WSGI 应用工厂，未内置域名、证书、令牌签发或托管服务。需要运营者已有的 HTTPS 网关和支持令牌内省的 OAuth 服务。只有一个 API Key、只有传统 SSE 或不能配置认证时，请改用 A 或停在本地演练。不要复用其他应用的令牌。

1. 运行 setup 新建独立空库。使用每实例一个普通系统账号、一个库和一个授权主体。
2. 从服务管理器注入以下环境变量。示例域名请换成自己的，敏感值只在密钥管理器里配置，不要提交到仓库。

| 变量 | 示例或要求 |
| --- | --- |
| DIESHI_PRIVATE_PILOT | setup 的数据目录，使用解析后的规范绝对路径 |
| DIESHI_RESOURCE | https://memory.example/mcp |
| DIESHI_ISSUER | https://auth.example |
| DIESHI_INTROSPECTION | https://auth.example/introspect ，必须与签发方同主机及端口 |
| DIESHI_INTROSPECTION_BASIC | 内省服务分配的 Basic 凭据编码部分，不能放进前端 |
| DIESHI_SUBJECT | 令牌 sub 需要精确匹配的单一主体 |
| DIESHI_ORIGINS | 可选，空格分隔的可信 HTTPS Origin，无末尾斜杠 |

3. 在受控的 WSGI 环境加载 `dieshi_trial.gateway:create_app()`。若已安装 Gunicorn 且本机有可信的 TLS 反代，在仓库根目录可用下列启动示例。仅允许该反代访问后端，反代先丢弃客户端伪造的转发头，再传真实 Host、Authorization 和 HTTPS 协议。不得记录令牌及请求体。

```sh
gunicorn --bind 127.0.0.1:8765 --forwarded-allow-ips=127.0.0.1 'dieshi_trial.gateway:create_app()'
```

4. 只代理 /mcp 及 /.well-known/oauth-protected-resource 和 /.well-known/oauth-protected-resource/mcp。不得代理本地管理端、数据库和源码目录。用无凭据请求验证拒绝访问，再用指定主体令牌验收。身份结果须含 active=true、iss、sub、aud、未过期的整数 exp、空格分隔的 scope。只读授权为 memory:read，允许提案再加 memory:propose。内省不可用时拒绝访问。
5. 客户端选择 Streamable HTTP，填写资源 URL，POST application/json，Accept 同时包含 application/json 和 text/event-stream。只返回 JSON，不推送 SSE。协商 2025-03-26、2025-06-18 或 2025-11-25。401 检查令牌或内省，403 检查来源、主机和授权，406 检查 Accept。授权 GET /mcp 返回 405，不能用地址栏访问代替握手。

## C · 宿主自带 Python 钩子

见 [PORT.md](PORT.md)。每轮只选一条路径。只有单轮消息副本可控时才开启自动注入。原生试验绑定使用 DIESHI_TRIAL_HOME、DIESHI_TRIAL_SESSION 和 DIESHI_TRIAL_PLATFORM，默认平台 cli。WARM、CAPTURE、LEARN、METRICS、RECEIPTS 都要冠以 DIESHI_TRIAL_ 前缀，默认不启用，分别控制交流提示、采集、学习、计量及用量回执。学习还要可信宿主提供回调。普通 MCP 无需这些环境变量。切勿把永久历史当成本轮资料槽。

## 日常查询

默认 `recall({"query":"上次的风铃放哪里了"})`。专项可加可选字段，例如 `{"area":"事件","query":"昨天 曲目 最早"}`。area 可选资料、作品、事件、文档、方法、书架、练习、交叉、关联。旧前缀仍有效，二者选其一。事件格式为日期、标签和可选最早／最晚／时刻，交叉用“语言+关系”等组合。没有开放的新审批工具。stdio status 的 release 是程序版本，db_format 是磁盘格式，旧字段 version 保留原格式含义。HTTPS 不额外暴露 status。

本地 stdio 候选模式遇到已生效或暂停的重复记录时只返回 {"status":"unchanged"}。它只表示未新增，不能据此声称已记住、已获批或已加入队列。远程网关沿用自己的响应格式。
