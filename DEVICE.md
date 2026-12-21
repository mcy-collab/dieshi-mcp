# 叠时 · Mac 真机验收单

2026-12-22　基线 RC37 c9c5f41 → 个人回顾 58ffd70 → 本轮受测代码 db2321a。独立开发副本，未发版。

**结论**　可进入本人操作验收。Mac 已实跑本地检索、模拟确认、撤回、重开库、只读 MCP 子进程。两个真实 HTTP 用例在当前工作环境无法绑定回环端口。手机、Hermes 实机、实际聊天客户端与模型效果待验。

## 本人上手

在 Mac 的 Dieshi-Device 目录双击「叠时真机验收.command」。也可以在该目录运行 `python3 -I -S -B evaluation/device.py`。只支持独立虚构练习，不接受日常资料目录。无需模型密钥。不会安装常驻服务。脚本最后尝试短暂监听本机 127.0.0.1 随机端口，测试结束即关闭。

1. 核对事实“临时来电不方便，提前约好可以打电话，也可以发消息”，再看下方的手记和依据。说“我只是问问”后，程序必须仍然等待本人确认。
2. 直接回车验证取消，数据库随本次练习清理。重开后输入 1，确认撤回虚构解释和整篇手记。程序会验证同窗、另一窗口的待发内容均失效，审阅历史保留，重开库仍查得到来电条件。
3. 看最后一行 HTTP 结果。退出码 0 代表本次本机检查通过，2 代表取消，3 代表 HTTP 仍受阻或失败。任何异常均不算通过。无需关闭系统保护。按 Ctrl+C 可中断。

只读 MCP 仅有 status、recall。口语回顾由启用了 personal_review 的 Python 宿主演练。MCP 子进程使用短主题查事实，没有自动读每一轮。模拟确认仅在本次临时库内生效。放弃本副本即可回退，无需更改旧仓库、客户端和生产库。

## 已验证的工程边界

- Python 3.13.16 和 3.14.8 各通过 458/460，新增 20 项均通过。Pocket.test_loopback 和 Scenarios.test_owner_only 报端口权限错误。两个内存 HTTP 测试单列。脚本模拟路径退出 3，取消路径退出 2。
- 纠正前后均使用独立只读 stdio 进程，验证列出的工具、拒查、拒写、不能通过工具撤回和约定事实。真实模型是否自发调用仍待测。
- 同一手记引用的任何一条依据有变化，旧确认均被拒绝。依据变化导致手记失效时，应回到本人审阅重新核对，不自动恢复过期内容。JournalSlot 只保存一次性票据及版本，取用前重读。宿主负责串行处理最终发送和本人操作，并清理已取出的副本。已发文本及第三方缓存无法追回。
- 个人回顾首组 15/15，追加改述 8/10，排除题 30/30。两项未命中涉及“聊到一块儿”和“自己选路”。通用公开题 36/37，旧八题 5/8。均为已见开发题，不能推断泛化能力。
- 8 万条合成卡，Python 3.13，交替扫描与索引，各测五次。书面问题中位数 689.422 → 0.707 ms，口语问题 688.334 → 0.664 ms。每对返回块相同。只计这两道题本地 before_reply，不含建库、网络、模型耗时。索引有待同步记录或命中别名时仍全查。

## 真实模型的下一步

先确认实际宿主、模型、费用限额及是否允许发送虚构材料。此次零外部模型调用。八道题固定在 5a652de。四组分别为空、原始记录、仅方法、与方法等字符数的无关内容，字符数不代表 token 数。题目在开发期可见，评阅时隐藏组别。题包只评估给定资料下的作答，不证明实际插件会自动取回资料。

在源码目录使用以下命令，输出放在新建的私人实验目录。每个 prompt 单独发给同一模型、固定参数的新会话，关闭其他记忆与工具。不要把整份题包交给被测模型。只填匿名窗口编号、回答、模型及参数，未知用量保持 null。不要填真实会话 ID、密钥或私人记录。

```sh
python3 -I -S -B evaluation/blind.py prepare > prompts.json
python3 -I -S -B evaluation/blind.py template > answers.json
# 填完 answers.json 后生成盲评页和待填表
python3 -I -S -B evaluation/blind.py blind answers.json > review.json
python3 -I -S -B evaluation/blind.py ratings answers.json > ratings.json
# 评阅人员只看 review.json 和 ratings.json
python3 -I -S -B evaluation/blind.py score answers.json ratings.json > result.json
```

按题意填写 answered（回应问题）、unsupported_mood（无依据归因）、echoed_error（再次把核对解释为生气或催促）、unrelated_story（带出无关往事）。四项使用 true 或 false。understood 仅由当事人给出，缺评为 null。两道联系题的 contact_response 填 matches（正确保留相应条件）、uncertain（明确缺证）、other（其他），其余题保持 null。评分器只在有原始记录的条件下奖励正确复述，其余条件奖励明确缺证。不得把自填窗口编号当作隔离证明或将人工评分当成客观真值。

若接入实际宿主，另查拒绝或冲突时不带旧卡、确认前不写、更新后旧请求取消、重开会话仍能查到有效事实。错绑、未经确认撤回、已撤解释再次被送入模型，任何一项出现即停止验收。HTTP、宿主接入、主动调用、答题与主观感受分别判定。

## 复跑

```sh
python3 -I -S -B . check --full
python3.14 -I -S -B . check --full
python3 -I -S -B . smoke
python3 -I -S -B evaluation/device.py --simulate
python3 -I -S -B evaluation/offline_http.py
python3 -I -S -B evaluation/review_probe.py
python3 -I -S -B evaluation/review_probe.py --extra
python3 -I -S -B evaluation/review_scale.py
python3 -I -S -B . bench
python3 -I -S -B . experiment --simulate
```
