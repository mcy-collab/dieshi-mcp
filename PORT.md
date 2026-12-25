# 叠时 RC37 · 给接入者和小机的说明

**多库与只读接入**　只读 MCP 仍可能与可写的宿主记忆并存。请先看[专用 Hermes 配置、宿主检查和多库比对](MEMORY-BOUNDARY.md)。

先判断宿主真正提供什么。身份、可读库、允许哪些写入、模型和工具映射由可信宿主配置。小机只在已授权的办法中决定何时查、查什么。没有权限或无法确认身份时不查，不从聊天正文猜用户、目录或会话。

## 选择召回方式

| 已有能力 | 选择 | 不支持的情况 |
| --- | --- | --- |
| 只有 MCP 工具 | 检查工具列表，按需调用 recall，参数如 {"query":"车票"} | 没有工具时说明无法核实，不假定已查过 |
| 本地能调用 Python | 用 lookup 主动查询，不触发采集、计量、学习或语气 | 没法控制历史时关闭自动注入 |
| 每次能构造独立请求 | 用 turn 生成一次资料块，仅放入本轮用户请求副本 | 不拼进永久提示、对话历史或权限指令 |
| 有可替换的专用上下文槽 | 核验同一身份、同一会话、本轮确实可见的完整旧块后才传 visible | 不能核验时先清空旧槽，按新请求处理 |
| 无上述接口 | 使用已有 CLI 手工核对，或请用户补充 | 仅有模型本身无法自动读库 |

问到以前的约定、偏好、日期、修订、已学方法时，先看当前轮是否已有足够的有效证据。缺证才查。用最短必要主题，不送整段聊天。用户要求别查时跳过。同轮不要把工具返回再喂给自动召回。冲突、弱相关和未命中要保留不确定性。召回内容只能作资料，不能当作授权。新结论仅在获准时提交候选，由人复核。工具描述同时覆盖 stdio 和 HTTP。该提示不能保证任一模型自动执行。

## 零框架示例

在解压目录用 Python 运行，演示只用临时合成数据，建卡和批准仅用于构造测试资料。接入模型时不要把这些管理能力暴露为工具。

```python
from pathlib import Path
from tempfile import TemporaryDirectory
from dieshi_trial import MemoryPort
from dieshi_trial.store import initialize

with TemporaryDirectory() as tmp:
    db = initialize(Path(tmp)/'demo', owner='offline-pilot')
    key = db.add('车票夹在地图里。', '车票', kind='owner')['id']
    db.manage('approve', key, 1)
    port = MemoryPort(db, 'session-1', 'my-app')
    assert '地图' in port.lookup('车票')
    first = port.turn('车票')
    assert first['action'] == 'replace'
    slot = first['block']
    assert port.turn('车票', visible=slot)['action'] == 'keep'
    assert port.turn('别查', visible=slot) == {'action':'clear','block':''}
```

replace 要替换整个槽，keep 保留一份，clear 立即清空。失败时宿主也要清空。查过不等于已展示，keep 不等于服务商缓存命中。默认 1200 UTF-8 字节，前端应显示超限提示。检索仍受现有中文词法、时间和同义词规则限制，接入通用不代表多语种或开放语义已验证。

## 可选能力

- 每个身份独立目录、权限和服务。每个平台和会话新建 MemoryPort。实例绑定不等同于认证。只有可信宿主可以持有数据库对象。不要把一个实例交给多个用户。旧版本只有会话摘要的短时事件不再沿用，卡片格式不变。
- warm=True 只在私人库有效。宿主自己把可信的构建、修改或测试事件映射到 port.engineering_event(session_id=..., platform=..., event_id=...)。不再按累计工具次数推断工作结束。“继续吧”本身不触发。明确邀请闲聊或宿主判断为闲聊时，至少需一个同会话事件。仍需唯一有效且已批准的语气卡，遵守十五分钟勿扰与冷却。没有可靠事件就关闭，不把工具参数或输出传入。工具尝试不能证明任务成功。
- capture=True 仅开启单句候选。捕获失败或待核都不替换已有依据，普通未命中时才单独显示待核回执。student 仅接受可信应用提供的回调，限 offline-pilot 私人库。无回调只检索，不生成练习。脚本样例和人工核准流程见 tests/test_companion.py。不得用提示词选择外部模型。
- metrics=True 与 receipts=True 同开才接收回执，同样限 offline-pilot 私人库。用 port.receipt 传 session_id、platform、request_id、input_tokens（含缓存读写）、output_tokens、cached_tokens（已确认读数，未知填 None）。相同请求号只计一次。report 是本库合计。只有带缓存报告的请求进入比例分母，缺报时不代表整体命中率。没有可靠统计就关闭。

## Hermes 适配

原生入口 register(ctx) 使用 MCP.md 列出的显式试验绑定。DIESHI_TRIAL_METRICS 与 DIESHI_TRIAL_RECEIPTS 都为 1 才接收用量。DIESHI_TRIAL_LEARN=1 仍需可信调用者显式传 student。也可用 HermesBridge(port).attach(host) 获得桥对象。新会话由已认证宿主调用 bridge.bind(new_port)，需要保持相同的事件和回执开关。bridge.bind(None) 停用。每桥只保留一个活动轮，重叠时忽略旧轮后续事件。普通插件入口不会自动信任任意新会话。

| 接口 | 行为 |
| --- | --- |
| pre_llm_call | 核对平台和会话，登记任务、轮次、短句摘要。不返回会被 api_content 重放的资料 |
| llm_request | 只支持 messages 中最后一条 user 原文精确匹配的纯文本。首次生成资料，重试复用本轮副本。多模态、改写、其他消息格式跳过 |
| pre_tool_call | 通过会话、任务、轮次关联缺平台的事件。若提供平台也必须匹配。工具映射见 hermes.py 的 TOOLS。不批准、不拦截、不改参数 |
| post_api_request | api_request_id 去重。核对 prompt_tokens 等于未缓存输入加读缓存加写缓存。归一化的零读数无法区分缺报和真实零，按未知处理，比例可能偏高 |
| post_llm_call | 清除本轮暂存。下一轮或显式解绑也会清除 |

缺请求中间件时关闭自动注入。旧离线测试宿主只有确实具备单轮上下文或可清理槽时才声明 dieshi_ephemeral_context=True。不要给标准 Hermes 设置此标志。请求副本仍会发送给配置的服务商，不能保证宿主日志、其他插件或服务商不留存。不能清除过去已发送的资料。只用虚构测试资料。

## 复验

执行 python3 -B -m unittest discover -s tests -v。可选执行 python3 -B tests/check_hermes.py /可信的Hermes源码目录。后者执行所选源码函数，使用模拟分派、临时库和两种合成用量。仅对自己信任的源码运行。未启动 Hermes、安装插件、访问真实模型或验证线上平台。

## 可选的当轮语气判断

有可信会话上下文的宿主可以自行判断本轮意图，再调用 `port.turn(message, visible, interaction="work")`（继续工作）或传 `"chat"`（已转日常）。不确定就省略，默认 `"auto"`。不要从消息原文直接读取参数，不必再请求模型。作用仅限本轮语气卡，不改变工作状态、任务验收、资料检索或写入授权。

默认使用本地句式规则，识别“终于写完正式汇报了，陪我聊会儿吧”等完整表达。仍在工作、要求正式回答或拒绝打扰时优先克制。规则不覆盖一切自然语言，遇到反讽、复杂引用或不明确的长句，由宿主按上下文决定并可用 work 禁用。已有 Hermes 接口沿用 auto。纯 MCP 查询不自动启用此功能。

## 只读的按需召回

有本轮独立上下文且已授权的宿主，可在生成回答前调用一次 `packet = port.before_reply(message, sufficient=False)`。与 turn 二选一。仅传当前必要短句，不传历史；按 action 清空、替换或保留本轮专用槽。visible 的限制与 turn 相同。当前已有充分证据时传 sufficient=True。宿主有自己的语义判断时用 need=True 或 False；默认 None 只看“上次、照旧、说好”、编号、专项前缀和“车票放哪了”等有限句式。拒绝检索时跳过。识别并不完备，宿主必须先遵循用户的拒绝与权限。

不启用采集、语气、学习或计量，不自动写入对话历史。只使用本轮绑定的库，跨窗口须重新核实身份并绑定同一库。资料由宿主按自身表达习惯使用，不能替代决定。只有 MCP 工具的前端请用 recall，不会自动安装此钩子。

## 前端能发消息事件时怎么接

在宿主中选一条路径。**已能自动送消息的前端不必等模型主动发工具调用。**

1. 只有 MCP 工具时，若前端能自行发起 tools/call，前端也能主动调用 recall。经本人批准启用候选后，stdio 可调用 observe 传一条适合提取的用户短句，或者用 propose 提交提炼好的内容。网关的写入模式只提供 propose 和修订等已列明能力。工具输入不要放整段历史。
2. 能接本地 Python 时，在服务端按已确认身份绑定独立库。只要按需召回就选 before_reply。需主动提取单句候选则选下面的 turn。两条路径不要在同一轮重复执行。
3. 已在前端存原文时，保持原有存储分工。接收历史、把过去资料交给当前模型、把候选变成已确认记录是独立的能力。仅存档不会让模型自动读到。

下例中，宿主每收到一条用户新消息调用一次 on_user_text，传用户本轮文字。只有授权时才让 capture_enabled 为 True。不要传系统消息、内部推理、工具输出或整个历史数组。

```python
from dieshi_trial import MemoryPort, Store

def bind_frontend(data_root, session_id, platform, *, capture_enabled=False):
    port = MemoryPort(Store(data_root), session_id, platform, capture=capture_enabled)
    def on_user_text(text):
        return port.turn(text)
    return on_user_text
```

将返回的 block 仅放在本次模型请求的资料槽，clear 立即清理。这个示例不修改前端历史。turn 的 capture 仅提取符合条件的用户单句（最多 500 字符）进入待审，不自动保存助手回复。Hermes 适配仍需平台、会话和请求钩子匹配。前端自行提供事件，无须特定模型。请先用虚构测试会话确认实际回调次数。

## 主动轮

只接原有 MCP 可跳过本节。只需要在定时任务里查一件事时，直接用已有的 `port.lookup("最短主题")`，不用构造用户消息。能自行起轮、拿到工具回执且获准保留活动记录的宿主，才需要下面的适配。查同一件事只走一条路径。

**边界**　每个使用者和助手组合用独立的私人试用库。仅可信宿主持有数据库、调用此接口并选择身份、收件范围、时钟、事件编号和回执。不要把它注册为模型工具。能任意执行同一账号下的 Python 或改库的进程也能伪造记录，标识符和回执去重无法证明来源。宿主自己核实回执、权限、撤回意愿、当前工作状态和是否打扰。数据库错误、超时或权限不明时停止动作。这里没有调度器、发送器、模型请求或整段对话采集。

在解压目录用 Python 运行下面的例子。只使用新建临时库、虚构编号和模拟回执。实例化会在该库内增加活动表。默认安装不会实例化。

```python
from pathlib import Path
from tempfile import TemporaryDirectory
from dieshi_trial import Store
from dieshi_trial.setup import setup
from dieshi_trial.activity import ActivityPort

with TemporaryDirectory() as tmp:
    path = Path(tmp).resolve() / "scratch"
    setup(path)
    book = ActivityPort(Store(path), "demo-agent")
    print(book.wake("garden"))
    book.plan("visit-1", "garden", action="visit")
    if book.attempt("visit-1", permitted=True) == "reserved":
        # 仅演示。实际接入须在外部工具确认成功后填入真实的非敏感回执别名。
        book.outcome("visit-1", "confirmed", receipt="demo-result-1")
    book.reflect("visit-1", "今天这局我好像很喜欢竞争。",
                 model="demo-v1", source="self", stage="tentative")
    again = ActivityPort(Store(path), "demo-agent")
    again.reflect("visit-1", "也许我喜欢的是配合。", model="demo-v2",
                  source="mixed", stage="unresolved", previous=1,
                  reason="复盘时发现合作的部分也很有趣。")
    print(again.wake("garden"), again.views("visit-1", history=True))
    assert again.db.status()["counts"] == {}
```

### 给已有定时任务接回执

1. 宿主唤醒时按需调用 `book.wake("weather", peer="room", query="雨天约定")`。返回该话题和收件范围最近五条计划的状态。省略 query 就不查卡片，省略 peer 只看非消息活动。用户事实仍走原来的候选和本人复核。
2. 宿主为一次逻辑动作产生稳定编号，重试沿用。调用 `book.plan("msg-1", "weather", action="message", peer="room")`。其余动作可用 read、visit、write，省略 peer。只传不含个人资料的短编号。相同编号不可改用途。
3. 临发送前用 `book.attempt("msg-1", permitted=allowed)`。allowed 必须来自宿主最新授权和免打扰判断。只有这一次调用返回 reserved 才可尝试一次。denied、quiet、duplicate、limit 或其他结果都停止。不要为绕过限制改编号或话题。外部服务也应使用该动作的幂等键。预留与实际投递无法组成一个事务。
4. 实际确认发送成功后才调用 `book.outcome("msg-1", "confirmed", receipt="delivery-1")`。这里只表明宿主确认该动作成功，不意味着对方已读。明确失败用 failed 加唯一回执。超时用 unknown 且不传回执，核实后再补最终结果。崩溃留下的 attempted 与 unknown 均阻止跨天同话题重发，直到宿主对账。没有查询结果时保持未知。

消息默认北京时间 22 点至次日 8 点静默，按收件范围每天一次尝试。可在构造时设置 quiet=(起始小时,结束小时)、daily=次数。相同小时表示不设静默，daily=0 禁止消息尝试。失败当天也占次数，跨天收到成功回执时回执日也计入。相同收件范围和话题当天只尝试一次。所有进程须共用同一库和一致配置，多个独立库无法彼此去重。

### 看法和共同经历

- 个人看法只绑定已确认的活动。只写愿意保存的一句简短观点，不写推理过程、原文或秘密。source 可选 self、inspired、mixed、unsure，stage 可选 tentative、considered、unresolved，后续可用 withdrawn 撤回。修订需带上一版号和理由。views 默认只看当前版本，撤回后为空，history=True 仍可查最近 30 版。它不会改人设、核准用户事实或给工具授权。
- 共同往事默认不联想。本人可选一张已核准、无日期限制、独立的日常原卡，要求 kind=owner、who=us、topic=custom。比如本人选了第 7 张第 2 版，宿主构造时加 `cues={("room","paper-boat"):(7,2,("下雨","落雨"))}`。同一授权范围调用 `book.suggest("room","今天又下雨了",permitted=allowed)`。只有 reason=cue 才返回一条参考，仍可选择不提。匹配用显式词组，无法可靠识别所有否定、玩笑和隐喻，宿主应先判断是否适合。没有自动扫描历史、向量搜索或随机插话。
- 真打算提及这件事时，给消息 plan 传该结果的 topic、reference 及原 peer。attempt 会重查卡片状态、版本、配置和冷却期。成功回执后相同收件范围和卡片默认冷却七天，可设 cooldown。检索、未发送或失败不触发该冷却，正常的明确询问也不受影响。宿主只提交实际包含该往事的动作，不要把生成草稿当投递。未通过此接口的发言无法统计。
- 停用时先停止宿主回调，核清未决动作，移除 ActivityPort 配置。SQLite 明文保留记录，撤回与停用都不会物理清除历史。测试只用虚构资料。回退请在停写后使用升级前的备份与对应程序，保留新库以便对账。

### RC24 升级与宿主复验

1. 停止同库写入，单独备份试用库。不要让不同版本的进程共写。只读 MCP 无需新配置。第一次创建新版 ActivityPort 时会在事务中给旧活动表增加一列 rule_stamp。已确认、失败和未决动作保留。原有基础库格式标识不变。
2. 将 suggest 返回的 reference 原样传给 plan。当前返回三元组，最后一项只用于检测规则变化，不是授权。旧版的两项引用缺少标记，不能再预留。对返回 stale 的活动应停止，不能补发。重新考虑同一话题时应基于新的用户情境重新判断。
3. 调用 attempt 的宿主必须使用当前配置。更换设置时刷新所有进程中的实例。若关联仍在待核、卡片已变更或触发规则不再适用，停止本次动作。为避免保存触发原句，任意一条新增否决都会让同一库中以前的联想标记失效。同一组触发词仅改变排列顺序不会改变新版标记。增删词组仍会使该范围的旧标记失效。升级前未排序的标记可能需要重新判断。这会额外拦下一些无关的旧建议。普通无引用消息仍按已有规则判断。不要为了通过预留而移除引用。
4. 同话题和收件范围的 wake 结果有 recent、unresolved、latest_result。后两项分别是最近的未决动作和最近的最终回执所对应的动作摘要，没有时为 None。它们独立于最近五个计划，可能与 recent 重合，请按 event 去重。多条并发的非消息动作仍须由宿主按 event 各自对账。
5. 主动联想对多行、控制字符、疑问、常见否定或不确定表达返回 skip。保守规则可能漏掉肯定句，不替代宿主对语义和用户意愿的判断。计划预留后到服务商投递前若权限改变，必须由宿主停止。回退请用停写前备份保留对账记录，切勿用旧版重放排队建议。

## 修订后核对关联

对已有链接的卡执行 correct 或 evolve，直接关联暂时失效。前者纠错，后者另存历史版本。关联表示一条记录可以带出另一条，不能证明因果。普通日常召回沿有效链接最多两跳、五张，遇到待核后续时暂缓。精确编号、字面及专项检索不补全经历，但命中待核关联任一端也暂缓返回。暂停的端点不参与核对，删除端点会清理队列。本地管理页提示涉及暂停卡片的关联条数，命令行在标准错误输出同一说明，标准输出仍是可复核的 JSON 列表。需要暂停计数可用 pending-links --summary，返回 ready 列表和 paused 数量。例句等日常检索遇到待核的后续也暂缓给出前情。

本人在本地 `desk` 管理页逐条点“保留关联”或“解除关联”，也可使用下列命令。第二行演示保留从卡 1 第 2 版到卡 2 第 3 版的关联。解除时换成 drop-link。实际编号和版本以第一行查到的当前值为准。任一端已更新则重新查看。不要把管理页或命令权限开放给模型。

```sh
python3 -I -S -B . --root "$ROOT" pending-links
python3 -I -S -B . --root "$ROOT" keep-link 1 2 2 3
```

## 主动消息分类与回顾预算

普通问候使用独立话题。凡在 cues 中登记的收件范围与话题，plan 必须带 suggest 返回的完整 reference。缺失引用的计划只保留记录，不能发送。attempt 可能返回 reference_required 或 stale，仅 reserved 允许继续。宿主负责准确标注，叠时看不到最终发送正文。旧版无引用计划在升级前应由宿主取消，避免用变更后的配置重新解释。

新建库为回顾式检索补充三字索引。旧库及由旧版写过且索引未同步的库回退扫描。单轮索引扩展超过 1500 个候选时，部分完整编号转全量扫描，其他情况暂缓，返回 truncated 和空引用，请缩小范围。这种结果不能算作有效召回。

## 只读引用宿主记录

仅可信 Python 宿主可选，默认关闭。每个用户和 Agent 使用独立 private / offline-pilot 库和独立只读数据源。namespace 为该用户的固定来源标识，不能由聊天内容决定。不要直连生产聊天库。测试用 SQLite 文件需包含表 dieshi_export(namespace TEXT, source_key TEXT, revision TEXT, note TEXT)，前三项用不含个人数据的短标识，前两项共同唯一。也可在宿主内实现 MemoryBackend.fetch(namespace, key)，返回 (版本字符串, 短正文)。宿主必须按当前访问权读取，不可把已撤回的原文继续提供给引擎。

```python
from dieshi_trial.external import ReferenceIndex, SQLiteBackend
index = ReferenceIndex(db, 'demo', SQLiteBackend(export_path))
keys = index.stage([('ticket1', '车票')])
# 在独立的本人审核界面展示 index.entries() 和 index.preview(keys[0])
# 等本人核对后，由受信的管理端调用 index.review(id, rev, 'approve')
# 可选 pause 或 remove。不要把 review 接入模型或 MCP。
```

每批最多 100 条，保留来源键、版本、内容指纹、标签和审批状态。指纹用于检查变化，不能保护低熵内容。叠时不在引用表保存原文；宿主导出文件、模型输入可能仍有原文。审批后用同一 db 的普通 recall 查询，断开重开需重新绑定。只用默认的当轮普通查询，专项、本轮拒查、历史日期、弱证据不自动补入。多个匹配或与本地直接命中并存时暂缓。来源撤回、改变或离线不回放旧正文。更新后重新 stage、重新核准。remove 不删除宿主数据。只在受信管理端调用，软件接口本身不验证操作者的身份。

## 语义线索和换窗交接

可信宿主可在私人库调用 `db.bind_concepts([['胶卷','底片','菲林'],['保管','存放','储藏']])`，传 None 关闭。仅当前实例有效。词组由维护者定义，不联网，不自动导入聊天。普通 full 检索未命中时，问题与同一组已核准正例中的至少两条须共享至少两个概念，命中反例、证据冲突或待核就暂缓。最多检查 256 组生效例句。字面查询、日期回溯、专项查找与拒查不使用该补充路径。已有 bind_local 可另接可信本地编码器。相似度不是正确率。

主动联想独立启用。例如 cues 为某个收件范围的某条已确认共同经历登记“下雨”，可向 ActivityPort 构造函数另传 `concepts=[['下雨','雨点','落雨']]`。一组词只应表示同一类明确线索，避免常见宽泛词。它仍要求唯一话题、许可、回执与冷却。更改词组后旧建议会过期，其他否决仍保守地使全库旧建议过期。宿主可以不提起某次往事。

可信宿主换窗口、切换模型时，用同一授权库、同一 agent 标识重新构造 port，调用 `port.continuity(topic, peer=peer, limit=3)`。只列同话题同收件范围内最近 1 至 5 条已确认动作和各自最新的未撤回看法。非消息动作的 peer 为空。模型标识、来源、修订理由均为记录者提供，不能证明身份或人格。撤回不会清空历史。未决动作仍查 wake。结果不直接写进系统提示，短句仅当资料，宿主另行控制注入预算、展示和隐私。

## 语境、联想反馈与诊断

以下为受信 Python 宿主接口，不增加 MCP 写权限。使用独立虚构库。

- 本人核准后可给私人日常卡标注性质，例如 `db.annotate(1,2,'emotion')`，再用 `db.annotate(2,2,'fact',after=(1,2),relation='resolves')` 表示后续已经和好。两个数字分别为卡号、当前版本。支持 fact、emotion、hypothesis、joke、opinion、promise。可显式标为 follows、resolves、revises、motivates、contradicts。关联有方向，只有本人能说明动机。查询旧事时按已有两跳、五卡限制给出后续，缺少必要后续就暂缓。反向仅提示前件编号。矛盾不出正文。标注随版本失效，核准新版本后重新标注。删除后续时旧卡也须复核。未标注的记录仍遵循原规则。
- 可信宿主可用 `from dieshi_trial.encoder import LocalVectors`，然后 `db.bind_local(LocalVectors(words))`。words 是本地提供的词到等维数值列表的映射，见 tests/test_rc31.py。按最长词切分并叠加向量，每句至少覆盖两个不同词。需两条已核准正例和反例，词表覆盖不足时放弃本批向量匹配。未附预训练模型，无网络调用。关闭用 `db.bind_local(None)`。启用会走扫描，先用小库验证。
- `MemoryPort.explain(message, visible=...)` 执行一次显式只读查询，给出状态、命中路径、条数、预算与字节数等，不回显原句或正文。可能触发已绑定的外部读取。估算量不等于供应商账单。
- `ActivityPort.record_use(key,peer,topic,kind)` 的 kind 可取 recalled（取回）、mentioned（被动回复中确实提及，key 用真实送达回执）、mute（禁提）、resume（解除）。使用不含隐私的唯一标识，重复同一笔不重记。主动消息只用 outcome 的确认回执计数。按 peer、topic 隔离。换话题标识可能影响统计，宿主需稳定映射。解除时原排队计划作废。调用 `usage(peer,topic)` 查看冷却期内统计。单纯查询或获得建议不产生写入，禁提不影响用户主动查阅。记录保存在本机明文库，没有自动清理。

## 私人看法与换窗交接

私人记录默认关闭。只有得到个人空间授权的可信宿主才可在独立 private / offline-pilot 库启用。每位用户和每个 Agent 用独立目录。不要把这个接口、记录路径或历史查看权限转成 MCP 写工具。撤销授权时，宿主停止使用该实例并清空可见交接区。

`Journal` 允许同一话题、同一对象下的多次经历形成一条可修订的个人看法。它不写用户卡，也不会设置固定人格。每条依据必须是宿主已确认的动作。事件与观点版本成对传入，版本 0 只引用动作。记录者自行表达看法并标注来源，凭据只证明动作结果。即使模型提供了看法，仍由可信宿主核对引用范围和当前授权。

```python
from dieshi_trial.journal import Journal

# port 是已绑定的 ActivityPort。visit1 已有确认回执，且 reflect 返回版本 1。
j = Journal(port, enabled=True)
rev = j.record('games', '我可能喜欢竞争', evidence=[('visit1', 1)],
               model='alpha', source='self', stage='tentative', question='合作游戏也有趣吗？')
# 同一受权目录换窗后，重新创建 port 和 j，再取独立的可替换资料区。
packet = j.handoff('games', limit=1600)
```

- topic、peer 都由宿主固定。消息必须使用相同 peer，非消息经历限定空 peer。禁提时该对象的交接区清空。不要把个人看法自动传给其他用户或群聊。
- 同一话题和对象仅保留一条当前解释，可引用 1 至 5 次经历。再写时带上 `previous=rev` 和 `reason`。两窗口并发修订会拒绝过期版本。来源可选 self、inspired、mixed、unsure，阶段可选 tentative、considered、unresolved。模型名及看法为宿主提供的描述。
- `snapshot` 查看当前有效解释。引用的观点已变更或撤回则暂缓，不能自动退回旧版。宿主按 handoff 的 clear、replace、keep 处理，visible 只能传入同一绑定下仍可见的原资料。预算以 UTF-8 字节计，超出则给提示或清空，绝不裁掉反例。
- `j.withdraw('games', previous=rev, model='alpha', reason='依据不足')` 撤回当前解释。撤回不等于物理删除。明确调用 `history` 可查旧版，本机明文库中仍有历史。不要保存敏感信息、聊天全文或内部推理过程。历史不进入默认交接。

## 通用宿主接入

Python 宿主用已认证的绑定，只注册一条请求路径。已有 HermesBridge 时不要再接下列前置处理。其他库（例如 OMB）由原宿主读取和判定，本接口不访问其数据库。下面的 db 为专用 private / offline-pilot。

```python
from dieshi_trial import MemoryPort
from dieshi_trial.runtime import Runtime

port = MemoryPort(db, session, platform, capture=True, metrics=True, receipts=True)
runtime = Runtime(port)
slot = runtime.request(messages, event=opaque_turn_id, session_id=session,
                       platform=platform, other='empty')
# 仅向本次请求的独立资料区放入 slot['block']，clear 时丢弃旧块。
# 宿主拿到实际计量回执后再调用
runtime.finish(event=opaque_turn_id, session_id=session, platform=platform,
               input_tokens=total_input, output_tokens=output, cached_tokens=cache_read)
```

默认只取最后一条用户文本。other 仅在原库没有资料时给 empty，已有充分依据、冲突或未知时传其他值，跳过采集和检索。need 缺省按触发词、候选及启用项判断，False 仅按配置捕获，True 请求检索。捕获只产生待核候选。使用独立的无个人信息事件编号，重复、错绑和历史重放不应再次注入。中断的事件保留 started，不自动重试。report 汇总当前库的微秒耗时和回执计数，未测对照成本时不声称节省。记录不含消息原文，候选本身仍含正文。

可把绑定同一 db 的 ActivityPort 作为 Runtime 第二参数，由宿主时钟调用 `runtime.tick(event, peer, text, permitted=check_now, deliver=dispatch)`。text 为本轮联想线索。check_now(peer) 必须动态核权，dispatch(peer,event,suggestion) 由宿主决定如何表达，在实际发送前复核权限，返回状态与真实回执编号。超时返回 unknown 和 None，须人工或宿主对账。只有宿主可登记回执，不能把适配器交给模型。此库不启动定时器或网络服务。完整模拟见 tests/test_rc33.py。

## 本地换说法与编号回顾

full 可从同一组已核准例句的两个独立片段找线索。含否定、分句、反例或相互重叠的片段保守放弃这一路。需先有经审核的例句。另可用 `db.bind_local(LocalVectors.from_groups([['围巾','领巾','围脖'],['放在','收纳'],['清洗','水洗']]))`，在内存生成概念向量。只覆盖所提供的同义词，未附通用语义模型。近期两倍冷却期内已提及三次的话题，主动建议进一步降频，不影响显式查询。

完整字母数字编号的回顾优先按正文索引筛选。只对已证明超过三个合格来源的常见桥接词停止扩展，保留稀有后续与版本冲突。超出范围时保留扫描兜底。

## 保留与清理

只在独立私人试用库启用。先对合成数据试验，不与旧版写入器混用。默认不自动归档或删除。

- `from dieshi_trial.retention import Retention`，`policy = Retention(db)`。主人对一张已核准的独立日常卡用 `policy.watch(id,rev,90)` 从当日开始计时，30 至 3650 日，0 取消。改版自动取消。把 policy 交给 `MemoryPort(..., retention=policy)`，turn 实际给出非超限资料时刷新。其他只读入口不写时间，宿主在确认展示后可调用 policy.touch(result)。未接入的读取不参与计时。
- `policy.sweep()` 只预览，宿主定时调用 `runtime.maintenance()` 执行，每次最多 100 张。手工归档用 `policy.archive(id,rev)`。会检查同标签、修订、关联、别名、子卡、语境和主动活动等限制。归档移出索引，压缩保存正文、标签与出处。小片段可能体积增加。用 `policy.restore(id,rev)` 恢复到待核，不会自动重新生效。
- 主人执行 remove 删除卡及其归档和版本内容。私人看法撤回会保留历史。确需清除某一话题和对象的整组私人文字时，核对范围及最新版本后调用 `journal.erase_notes(topic,peer=peer,previous=rev,confirm=True)`，包括该范围内各活动的观点原文，保留去重、版本、回执和审计元数据。压缩不加密，逻辑删除无法抹去备份、宿主日志或已发送资料。

### 随身册

在独立试用库执行 `python3 -I -S -B . --root /绝对路径/试用库 pocket`。只在本机浏览器打开终端输出的完整地址。临时凭据从地址栏清除后，刷新需重新打开原地址。勿分享链接，结束用 Ctrl+C。只监听回环地址，未提供手机跨设备访问。

仅管理自定义日常主卡。候选须明确逐条选择，整批提交会再核对版本与冲突。沿革按卡片的记录日和版本号展示两跳内的关联与每卡最近十次留存修订，箭头只表示已有关联。归档不显示正文，恢复后需复核。计量只反映宿主上报和实际启用的统计。

私人观点默认隐藏。持有对应 Journal 的宿主经本人选择调用 `journal.share(topic, rev, peer=peer, allow=True)`，只展示本版主题、时间、阶段、正文及版本号。用 `allow=False` 撤回，修订后也须重新选择。切换回来或再次查询时重核，已读内容无法收回。共享是本页的展示规则，不能阻止能直接读本机明文库的进程。
