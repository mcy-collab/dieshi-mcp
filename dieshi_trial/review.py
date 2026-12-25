"""Optional host policy for first-person reflection. Never rewrite a query."""
import re

from .adaptive import denied
from .logic import WHEN, blocked, misplaced
from .weave import JOIN

_CARE = r'(?:爱情?|相爱|亲密|关心|陪伴|牵挂)(?:关系)?'
_SPACE = r'(?:自由|自主|个人空间|空间|独处|边界|选择权)'
_PAIR = rf'(?:{_CARE}{JOIN}{_SPACE}|{_SPACE}{JOIN}{_CARE})'
_VIEW = r'(?:看法|观点|理解|态度|想法)'
_ACTION = r'(?:梳理|回顾|分析|整理|总结)(?:一下)?'
_PAST = r'(?:(?:回头看看|回顾|结合)(?:我的经历|我说过的事|我的记录)[，,]?)?'
_FORMAL = re.compile(
    rf'(?:(?:请|帮我|请帮我)?{_PAST}{_ACTION}我对{_PAIR}的{_VIEW}'
    rf'|{_PAST}(?:你觉得)?我(?:怎么看|如何看待|怎么理解){_PAIR}'
    rf'|我对{_PAIR}(?:有)?什么{_VIEW}'
    rf'|在我看来[，,]?{_PAIR}(?:怎么平衡|如何共存)'
    rf'|(?:在)?我(?:眼里|看来|心里)的{_PAIR}[，,]?(?:能不能|能否|可不可以)'
    r'(?:放在一起(?:看|聊|理解)|说到一块儿?|聊到一块儿?|同时成立|并存|共存))'
    r'[呢吗吧呀]?[?？。]?')
_CLOSE = r'(?:靠近一个人|和一个人亲近|有人陪(?:我)?|有人(?:关心我|惦记我|在身边)|被(?:陪伴|关心|惦记))'
_CHOICE = r'(?:自己(?:做主|做决定|拿主意|选路|选方向|决定怎么走|决定走哪条路)|(?:有|保留)(?:自己的)?(?:决定权|选择权)|(?:留点|有|保留)自己的空间)'
_BOTH = r'[，,]?(?:又|也|同时又|一边|可也|但也)想'
_SPOKEN = re.compile(
    rf'我?(?:既|一边)?想(?:{_CLOSE}{_BOTH}{_CHOICE}|{_CHOICE}{_BOTH}{_CLOSE})[，,]?'
    r'(?:你觉得我是?怎么想的|我怎么看这两件事|你怎么看我的想法|帮我回顾(?:一下)?我的想法)'
    r'[呢呀]?[?？。]?')


def route(message):
    """True for a review, False to abstain, None to preserve unrelated routing."""
    s = re.sub(r'\s+', '', message)
    if len(message) <= 160 and (_FORMAL.fullmatch(s) or _SPOKEN.fullmatch(s)):
        return not (blocked(message) or denied(message) or misplaced(message)
                    or WHEN.search(message))
    # Do not let "previously", warm mode or a host hint override an ambiguous
    # pair. Recognize the original weave triggers as well as the new grammar.
    close, choice = re.search(_CLOSE, s), re.search(_CHOICE, s)
    if (re.search(_PAIR, s) or (close and choice)
            or ((close or choice) and re.search(_BOTH, s))):
        return False
    return None
