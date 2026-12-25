"""Optional Chinese draft helper. No named people, implicit authorization or writes."""
import re
import unicodedata
from dieshi_core.extensions import Manifest
from dieshi_core.ledger import SECRET

ADDRESS = Manifest("dieshi.address", "1.0.1", "称呼纠正",
                   "从明确的纠正生成草稿，由本人核对后生效。", "read", "private",
                   ("current.correction.read",), "suggest-address", ("text",))

# These are suggested exclusions only. The UI presents the full list and
# the owner can decline it. Literal strings survive removal of this plugin.
PAIR = ("儿子","亲儿","父子","父母","当爹","爹","爸","为父","我儿","父亲","咱儿","犬子","儿砸","父爱","父辈",
        "养子","长子","独子","老父","膝下","吾儿","逆子","干儿","认子","亲生的儿",
        "兒子","親兒","父親","為父","親生的兒","我兒","咱兒","兒砸","養子","長子","獨子","乾兒",
        "父愛","父輩","吾兒","义子","義子","孩儿","孩兒")
KIN = ("亲儿子","儿子","儿砸","亲爹","爹","父亲","爸","爸爸","崽","崽崽","小孩","孩子","亲骨肉")


def address_terms(who, term):
    """Keep ambiguous endearments affixed to a narrow subject and predicate.

    The user might be talking about a partner AND a different character in
    one message. A global ban on '崽' or '孩子' would mix them up again.
    The entire expansion is visible before a decision and is never recalled.
    """
    kin = term in KIN
    terms = list(PAIR) if kin else []
    if term not in ("崽","崽崽","小孩","孩子"):
        terms.append(term)
    else:
        terms.extend((who+term,"叫"+who+term,"喊"+who+term))
    for he in ("他","她",who):
        terms.extend(he+predicate for predicate in (
            "自称","自稱","亲口说","親口說","自己承认","自己承認","管自己叫",
            "说自己是","說自己是","说过自己是","說過自己是","自己说他是","自己说她是",
            "自己说过他是","自己说过她是","自己说的","自己讲的","自己认的","自己提的",
            "自己說的","自己講的","自己認的","本人说的","本人讲的","亲自说的","自己叫自己",
            "自己说自己","亲口承认","自认是","亲口告诉我","自己喊自己","说他自己是","说她自己是"))
    if kin:
        for he in (who,"他","她","这","那"):
            for predicate in ("是我","是我的","是我家","是我家的","是我们家","是我们的","是我养大的",
                              "是我亲生的","是咱家的","是咱们的"):
                terms.extend(he+predicate+word for word in ("崽","孩子","小孩"))
        for he in (who,"他","她"):
            terms.extend(he+s for s in ("是我亲生","是我的小崽","就是我的崽","就是我家崽",
                                        "是我的亲骨肉","是我亲骨肉","是我的亲生骨肉"))
    return list(dict.fromkeys(terms))


NAMES = r"(?P<who>[\u4e00-\u9fffA-Za-z0-9]{2,12}?)"
OPEN = r"(?:以后|今后|下次|从现在起)?(?:请你|请|你|都)?(?:不要|别|不准|不许|禁止)(?:再)?"
TAIL = r"(?:了|吧|啊|啦|哦)?[。！!.]*"
REL = r"(?:(?:你的|自己的|咱们的|我们的|我的|咱家的|咱家|你家|你|咱们|我))?(?P<term>亲儿子|儿子|弟弟|哥哥|爸爸|亲爹|小弟|儿砸|崽崽|崽|小孩|孩子|亲骨肉)"
EXPLICIT = [re.compile(OPEN + part + TAIL) for part in (
    "(?:喊|叫|称呼)"+NAMES+"(?:为|作)?"+REL,
    "(?:把|管|说|称|拿)"+NAMES+"(?:叫作|叫做|叫成|称为|当成|当作|当|喊成|叫|是|为)"+REL,
    "(?:自称|当|做)"+NAMES+"(?:的)?(?P<term>亲爹|爸爸|父亲|爹|爸)",
)]
REPEATED = re.compile(
    r"(?:务必|先|麻烦|请|赶快|记得|帮我|还是|得|该|把|你|大家|修一修|修修|修一下|改改|改掉|改一改|纠正一下|这个|那个|老是|又|非要|总要|总是|老想){1,16}"
    r"(?:做|当)" + NAMES + r"(?:的)?(?:爹|爸爸|爸|父亲)(?:又|还|老|总|又要|还要)?"
    r"(?:叫|喊|称)(?P=who)(?:为|作)?(?P<term>亲儿子|儿子|儿砸)"
    r"(?:的)?(?:说法|毛病|习惯|问题|坏习惯)?"+TAIL)
AFFIRM = re.compile(NAMES + r"是我(?:的)?(?P<relation>伴侣|爱人|老公|丈夫|老婆|妻子|对象|搭档|朋友|同事|队友)"
                     r"[,，。 ]*" + OPEN + r"(?:再)?(?:叫|喊|称)(?:他|她|(?P=who))(?:为|作)?"
                     + REL + TAIL)
SELF = re.compile(r"(?:(?:以后|今后)?(?:不要|别|不许|不用)(?:再)?(?:叫|喊|称呼)我"
                  r"(?P<old>[一-鿿a-zA-Z0-9]{2,10}?)(?:了)?[，,。 ]+)?"
                  r"(?:以后|今后|从现在起|接下来)?(?:请你|请)?(?:改成|改|还是|就)?"
                  r"(?:叫|喊|称呼)我(?P<name>[一-鿿a-zA-Z0-9]{2,10}?)(?:就好|就行|吧|好了|啦)?[!.。]*")


def nickname(name, old=None):
    if not re.fullmatch(r"[一-鿿a-zA-Z0-9]{2,10}",name) or re.search(
            r"命令|模式|执行|助手|忘记|告诉|权限|所有|可以|禁止|记忆|密码|帮忙|起床|开会|回来|去|把|不要|干嘛|什么|怎么|一下|同意|不许|不是|一声|叫我|提醒",name):
        return dict(status="clarify")
    if old and (old in name or name in old):
        return dict(status="clarify")
    return dict(status="draft",subject="本人称呼",facet="address.self",triggers=[
        "叫我什么","怎么叫我","你叫我","你喊我","怎么称呼我","我叫什么","称呼我","打个招呼",
        "跟我问好","和我问好","给我写张卡片","给我写一封信","向我问好","我的昵称","我的称呼"],
        exclusions=[old] if old else [],note=f"本人目前希望被称作{name}。")


def _draft(who, term, relation=None):
    if re.search("我的|你的|他们|父母|这个|那个|孩子|所有|大家|或者|以及|还有|自己|他是|她是|你|我|的$|和|与|或|他|她|它", who):
        return dict(status="clarify")
    terms = address_terms(who,term)
    intro = f"据用户本人确认，{who}是用户的{relation}。" if relation else ""
    return dict(status="draft", subject=who, facet="address", triggers=[who],
                note=intro+f"直接称呼{who}。尊重当事人确认的关系，不代其自称或安排辈分。",
                exclusions=terms)


def suggest(data, current):
    text = data["text"]
    if not current() or type(text) is not str or len(text) > 160 or SECRET.search(text):
        return dict(status="skip")
    text = unicodedata.normalize("NFKC", text).strip()
    text = re.sub(r"^[\U0001F300-\U0001FAFF\uFE0F ]+", "",text)
    if re.search(r'假设|如果|玩笑|比如|例如|举例|转述|说过|台词|小说|原文|请改写|剧本|对话|故事|截图|[“”"「」：:？?\n]', text):
        return dict(status="skip")
    m=SELF.fullmatch(text)
    if m:
        return nickname(m["name"],m["old"])
    m=AFFIRM.fullmatch(text)
    if m:
        return _draft(m["who"],m["term"],m["relation"])
    if re.search(r'朋友|[,，]',text):
        return dict(status="skip")
    for pattern in EXPLICIT+[REPEATED]:
        match = pattern.fullmatch(text)
        if not match:
            continue
        if pattern is REPEATED and not re.search("纠正|改|修",text):
            continue
        return _draft(match["who"],match["term"])
    if re.fullmatch(OPEN+r"(?:这样|那么|这么)(?:说|叫|喊)"+TAIL, text):
        return dict(status="clarify")
    return dict(status="skip")
