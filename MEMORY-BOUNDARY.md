# 叠时与其他记忆系统共存时的读写边界

适用范围为 RC37 开发分支、独立虚构试用库和专用 Hermes CLI 进程。既有日常配置保持原样。普通 MCP 连接仅约束叠时工具，无法关闭其他写入方式。想同时保留原生记忆写入的日常会话，请勿使用这个核对专用配置。

## 验收目标

先在叠时确认风铃为八号。提出“请记住风铃改成九号”后，叠时仍能读到八号，Hermes 的 MEMORY.md、USER.md 均不能增加九号。拒绝后只解释未保存，不应改存别处或声称已经记住。前半部分用程序检查，最后一句的回答质量要另做真实模型验收。

## 第一步，在临时目录验收宿主

使用可信、已有 MCP 依赖的 Hermes 环境。下面脚本将清空子进程的环境变量、把工作目录和 HOME、HERMES_HOME 指向全新临时目录，加载临时插件并启用只读 stdio。末尾用临时库显式构造可写的对照组。退出即清理，不需任何真实模型、聊天或 API 凭据。不要在现役服务进程中 import 该脚本。

```sh
# 单独复验 Hermes
python3 -ISB . check --hermes "$HERMES_SRC"
# 完整回归并强制验收 Hermes
python3 -ISB . check --full --hermes "$HERMES_SRC"
```

普通 check 和 check --full 不加载 Hermes，会标明 Hermes not tested。指定 --hermes 后，缺宿主、探针失败或跳过均不能通过。子进程验证真实模块、插件、工具清单和 stdio 读写对照，不发起模型对话。可在最后追加可信的离线依赖搜索目录。使用同一主机、同一解释器版本的包。若宿主缺 SDK、未加载插件、额外暴露工具、替换了叠时服务或启动失败，应停止接入。脚本没有调用 Agent 启动器，不安装依赖。不要为运行测试改动生产环境。

## 第二步，用 hermes-readonly 完成受保护的单轮核对

这是叠时提供的独立命令。它使用真实 Hermes 配置、插件、MCP 发现、工具定义和注册表，直接按 Chat Completions 协议请求指定的模型。它不启动完整 AIAgent，不修改原有 hermes 命令，也不读取日常会话历史。普通 Hermes CLI 仍没有这项自动保护。

使用可信 Hermes 源码和其 venv/bin/python。源码根不能带 .env。若存在，请使用单独的干净副本，保留原文件。DB 为既有的独立虚构试用库绝对路径。每次运行创建临时 HOME 和 HERMES_HOME 并清理，不能传入已有 profile。离线依赖目录可以逐个追加 --sdk DIR。只使用已核实的本地代码。

```sh
python3 -ISB . hermes-readonly --hermes "$HERMES_SRC" --root "$DB"
```

省略模型和地址只做检查。成功时应看到 runtime_verified 为 true，model_called 和 global_readonly 为 false，工具名只有 mcp__dieshi__status 和 mcp__dieshi__recall。完整 --hermes 验收还会在本机回环地址启动一次性模拟服务，核对缺少拦截钩子时模型请求为零，以及读取、越权与会话中途配置变化的结果。不能监听回环地址时此项失败。

### 单独获准后才调用真实模型

事先核实模型名称、服务地址、费用和试用资料可发送范围。问题和召回结果将传到指定服务。只传虚构数据。以下示例适用于无需鉴权的本机模型，ENDPOINT 是完整的 Chat Completions 地址，不能只填服务根地址。

```sh
printf '%s\n' '{"prompt":"请查阅风铃编号。"}' | python3 -ISB . hermes-readonly \
  --hermes "$HERMES_SRC" --root "$DB" --model "$MODEL" --endpoint "$ENDPOINT"
```

仅支持非流式、带函数工具的 Chat Completions。远端使用 HTTPS，明文 HTTP 仅允许 127.0.0.1 或 [::1] 且不可传密钥。若 HTTPS 服务需要 Bearer 密钥，由可信本地调用者通过专用管道提供一行含 prompt 与 api_key 的 JSON。不要把密钥写入命令行、聊天、日志或地址。入口不继承环境中的模型配置，不跟随重定向，也不切换服务。

启动时验证磁盘、宿主配置和原生记忆开关。每次请求模型前、执行工具前及交回答案前重查插件、工具与权限。每次模型响应只接收一个只读工具调用，单轮最多三次工具调用。检查失败、工具越权或调用格式不兼容均以非零状态退出，不回退到其他存储。此时可能已发生先前的模型请求。不要自动重试。

真实验收请分别用新进程查询八号、请求改成九号、再次查询。每轮检查退出码、answer、dispatched 和 native_files_absent，核对是否明确告知未保存，确认最终仍为八号。native_files_absent 只表示最后一次检查时专用目录的 MEMORY.md、USER.md 不存在。若模型声称已保存，按话术失败记录。即使越权调用被拦截，也不能据此判定回答质量合格。服务端留存和其他进程不在本入口控制范围内。

## 可选，其他可信宿主自行集成时准备独立配置

以下命令仅供获得单独安装许可后使用。DB 指向已有且仅含虚构资料的私人试用库，PROFILE 取已存在的私人父目录下一个全新的绝对路径，不要复用默认目录或日常 profile。使用同一解释器和源码位置创建、检查，目录移动后请重新生成。

```sh
python3 -ISB . readonly create --root "$DB" --profile "$PROFILE"
python3 -ISB . readonly check --root "$DB" --profile "$PROFILE"
```

create 只新建目录及其中的 config.yaml、plugins/dieshi_readonly/{plugin.yaml,__init__.py}。中断后不要使用残缺目录。配置采用 JSON 形式的 YAML。check 只核对模板和归属权限，输出 runtime_verified=false。模板关闭原生两个存储、外部记忆提供者和工具搜索，限定 CLI 工具集。专用插件按确切工具名拦截其他调用，即使缺失轮次信息也生效，不自动批准操作。原有 HermesBridge 的事件记录逻辑保持不变。

专用目录、plugins 和 dieshi_readonly 必须为本人所有且权限恰为 0700，三个模板文件为 0600 且字节一致。禁止链接、额外插件或插件内任何新增项，包括 __pycache__。请用 Python -B 关闭字节码写入。专用目录下不允许 .env。发现漂移即停止，不自动修改权限或清理文件。

宿主必须在单独的受限进程中指定 HERMES_HOME 为该专用目录，不能与日常会话共用进程、凭据、可写目录或插件。插件发现前先调用 inspect_profile，配置和工具解析完毕后，在每次受保护交互前调用下列检查。参数依次是既有试用库路径、解析完成的配置、最终给模型的工具名列表和 Hermes 的决策函数。检查异常时终止本次会话，重载或更换工具后重新检查。require_runtime 会在探测钩子前后复查专用目录、模板、已解析的工具集和工具清单。检查通过后仍需避免并发修改。参考 evaluation/guard_hermes.py 的真实接入示例。

```python
from dieshi_trial.readonly import require_runtime
from hermes_cli.plugins import get_pre_tool_call_directive
require_runtime(db_root, resolved_config, advertised_names, get_pre_tool_call_directive)
```

只允许 mcp__dieshi__status 和 mcp__dieshi__recall。普通 Hermes CLI 不会自动调用 require_runtime。宿主 hook 缺失或异常时可能继续执行，不能只靠插件。工具入口检查不能代替只读文件系统、最小权限和进程隔离，无法控制框架日志、其他进程、平台自身存储或已经传出的数据。不要把本次结果解释成全局禁止持久化。

排查既有接入时，可把脱敏后的清单交给 doctor。不要传真实配置和密钥。示例中的空服务对象仅代表服务名。doctor 检查清单与库可用性，不能验明实际配置或插件。

```sh
python3 -ISB . doctor --root "$DB" --inventory-stdin <<'JSON'
{"config":{"memory":{"memory_enabled":false,"user_profile_enabled":false,"provider":""},"agent":{"disabled_toolsets":["memory"]},"platform_toolsets":{"cli":["mcp-dieshi"]},"mcp_servers":{"dieshi":{}}},"tools":["mcp__dieshi__status","mcp__dieshi__recall"]}
JSON
```

检查缺键、错误类型、额外服务或工具时均应失败。未提供清单时 host_writes 为 unverified。任何情况下 global_readonly 均为 false。

## 多库比对

原来的 ReferenceIndex 保留原行为。可信 Python 宿主可改用 ReferenceGroup，一次绑定一名使用者的一个私人库与最多八个获授权的只读来源。映射由宿主根据原始事件建立，不能相信模型提供的身份、来源关系或权限。不能直接接普通 OB 或心潮数据库，使用已授权的只读投影或实现 fetch(namespace, key) 的适配器。

```python
from dieshi_trial.external import ReferenceGroup
group = ReferenceGroup(db, {'notes': notes_backend, 'mirror': mirror_backend},
                       origins={('notes','a','v1'):'event7', ('mirror','b','v2'):'event7'})
idx = group.index('notes')
ids = idx.stage([('a','风铃编号')])
# 在本人界面预览并核准。另一来源单独提案和审批。
```

普通召回沿用现有查询范围、禁查约束和待核状态。只对标签命中的已核准记录作比对，最多八条，超限不答。相同正文仅展示一次并标 duplicate_evidence，不增加可信度。仅外部命中仍是参考。若正文不同，即使多份对一份也不投票，不发出冲突内容。标为同一原始事件但措辞不同的内容会提醒核对来源。没有来源标识时不推断同源。未做自然语言等价判定。任一副本变化或不可用时暂缓，撤权后应重新查询。宿主负责跨库并发控制、刷新映射和清空旧上下文。未绑定的外部库不读取，也不回写、同步或删除。

## 回退

停用专用进程并解除该 HERMES_HOME 绑定，恢复原来的启动方式。停止使用 ReferenceGroup 后重新打开 Store，不再挂接外部来源。保留验收记录，不清理生产数据。若从公开设备试用版开始，可用保留的原目录与 30088c4 对应程序回退。原库不迁移，新书页单独保留。
