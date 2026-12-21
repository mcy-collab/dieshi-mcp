# 叠时 · 个人回顾与误判撤回

基于 RC37 的本地开发分支，未发版。未改库格式、默认 MCP 工具或正式配置。实验只使用虚构卡片，未向模型发送内容。

## 可信宿主如何启用

默认关闭。在已验证身份、已绑定私人库、允许当轮使用个人资料且能清空资料槽的宿主中，构造 `MemoryPort(db, session, platform, personal_review=True)`。工作库拒绝开启。入口二选一。

- 只读路径用 `port.before_reply(message)`。已有依据传 `sufficient=True`，当轮停用传 `need=False`。
- 已有离线试验库的宿主用 `Runtime(port).request(messages, event=event_id, session_id=session, platform=platform)`。绑定和事件编号来自宿主。按返回值替换或清空当轮资料槽，勿写回聊天历史。已有资料充分或冲突时用 `other='sufficient'` 或 `other='conflict'`。Runtime 仍按原行为登记路由和耗时。

要求整句明确指向本人的理解，包括部分口语、逆序和被动表达。对检测到的双主题，日期、转述、创作、附加条件和不明确的请求会导致放弃，即使传入 need=True。未识别为双主题的输入仍走原规则。自动入口复用原问题、获准标签、版本和预算，不构造替代问题。命中仅供参考。此开关不改变手动 lookup、原生 Store.recall、MCP 或诊断入口的语义。要完全停用查询，应由宿主跳过请求并清空旧槽。

## 本人确认后如何撤回错误解释

事实卡和小机解释要分开维护。仅当可信宿主已向本人展示并核对了当前手记及其直接引用的某条看法，才可调用以下本地 Python 方法。

```python
packet = journal.retract_interpretation(
    topic, peer=peer, event=event_id, view_rev=displayed_view_revision,
    journal_rev=displayed_journal_revision, confirm=True,
)
```

本人确认须由宿主取得。不能从“我只是问问”等对话推断授权，不能让模型自行设置确认。该方法未暴露给 MCP 或网页。版本、范围或引用不匹配时事务失败，应刷新并重新核对。事务成功后，原解释和引用它的整篇手记各新增一个撤回版本，其他独立看法、活动回执和个人卡保持原状。若一篇手记同时引用多个看法，需另写并重新核准共享范围才能再次展示新手记。

宿主应立即清空本篇手记槽和相关派生缓存，取消尚未发送的旧请求。重开库重新获取资料。接口无法收回已发送的文本，亦不处理其他系统的副本。历史可在私人审阅中查阅。撤回不等于删除或自动学习。关闭 personal_review 仅恢复旧入口策略，不会恢复已撤回的解释。

## 复测

在源码根目录运行。需要 Python 3.13 或 3.14 复现本次环境。新题保存在 evaluation 下。脚本记录实际 recall 调用次数、最终资料槽的编号、版本和字节数。没有调用 recall 不等于没有读写运行时元数据。

```sh
python3 -I -S -B . check --full
python3 -I -S -B . smoke
python3 -I -S -B . bench
python3 -I -S -B evaluation/review_probe.py
python3 -I -S -B evaluation/review_probe.py --extra
python3 -I -S -B evaluation/offline_http.py
```

最后一项在内存中传递 HTTP 请求字节，替代监听器的构造。不能据此认定真实端口可用。真实模型是否在新对话中停止猜测情绪，仍需独立会话试验、匿名评分和明确的成本范围。
