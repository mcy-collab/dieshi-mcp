"""Per-turn hints only. Never infer completion of an external action."""
import re
from .logic import STRICT

_TASK = r'(?:正式汇报|验收报告|汇报|报告|代码|测试|工作|任务)'
_DONE = rf'(?:我)?(?:终于|已经)?(?:写完{_TASK}?|做完{_TASK}?|{_TASK}(?:写完|做完|结束|完成)|收工)了?'
_CHAT = r'(?:请)?(?:陪我|我们|咱们)?(?:聊会儿?|聊一会儿?|聊聊天|聊聊|聊点别的|说说话|说说别的)(?:吧|呀|啦|好吗)?[。！!？?~～]*'
_RETURN = re.compile(rf'{_DONE}[，,。！!]+{_CHAT}')
_HOLD = re.compile(
    r'别.{0,6}(?:聊|陪|哄)|(?:不想|不用|不必|不要|拒绝).{0,6}(?:聊|陪|哄)|'
    r'还没|尚未|如果|假如|等我|等到|一旦|要是|[“”「」『』‘’"<>]|'
    r'(?:继续|接着|先|正在|再)(?:帮我)?(?:排查|检查|复核|核对|调试|分析|写|做|改|跑|测|查|审|修|编译|部署|执行|工作|验收)|'
    r'写代码|跑测试|修复问题|提交代码|继续任务|不要打扰|别打扰|安静')

def threshold(text, interaction):
    """None suppresses tone, 1 needs a local event, 5 is the legacy fallback."""
    if interaction not in ('auto','chat'):
        return None
    s = re.sub(r'[ \t]+','',text.strip())
    if _HOLD.search(s):
        return None
    if _RETURN.fullmatch(s):
        return 1
    if STRICT.search(s):
        return None
    if interaction == 'chat' or re.fullmatch(_CHAT,s):
        return 1
    # An unrecognized mixed invitation is not a reliable transition.
    if re.search(r'陪我聊|聊会儿?|聊一会儿?|聊聊天|聊点别的',s):
        return None
    return 5
