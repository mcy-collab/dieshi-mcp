"""Conservative topic and requested-attribute checks for single daily references.

Presence is necessary, never sufficient for an answer. These are vetoes only.
No lookup / execution / identity / approval can be initiated here.
"""
import re
import unicodedata

_PLACE = re.compile(r"[一-鿿]{1,6}(?:室|厅|房|馆|站|店|院|园|场|校|楼(?!上|下|梯|道|层|顶|底)|坊|中心)")
_RULES = [
    (re.compile(ask),re.compile(basis,re.I)) for ask,basis in [
        (r"多少钱|什么价|多少元|买成多少|售价|定价|价格|花了多少|价钱|卖多少|几块钱",
         r"免费|赠送|[¥￥$€£]\s*\d|[0-9零一二三四五六七八九十两百千万]+(?:[.,]\d+)?\s*(?:元|块钱|块$|美元|欧元|日元|英镑|人民币|RMB|CNY|USD)"),
        (r"什么型号|哪个型号|型号(?:是|叫|多少|呢|来着)|什么规格|哪种型号|机型是|款号|产品编号",
         r"型号|机型|款号|规格|产品编号|[A-Za-z][A-Za-z0-9_ -]{0,15}[0-9]"),
        (r"什么牌|哪个牌|哪个品牌|哪家出品|品牌是|牌子是",
         r"品牌|出品|牌子|[一-鿿]{2,6}牌|[a-z]{3,}"),
        (r"谁(?:给我|来|帮忙|帮我|负责)?(?:修|装|换|拆|维护)|维修的人|找谁修|谁来修|谁帮忙修|哪里修的",
         r"(?:修好|修的|维修|换了|装的|拆的|拆开|修理|负责|师傅|售后|检修|修过|安装)"),
        (r"多少次|几次|多少回|总共几回",
         r"[0-9零一二三四五六七八九十两百千万]+(?:次|回)|从来没|从未|没有过"),
        (r"几点|什么时刻|什么时间开放|何时开放|营业时间",
         r"[0-9一二三四五六七八九十两](?:点|时|[：:])|上午|清晨|中午|下午|傍晚|晚上|全天|全天候"),
    ]]


def missing_attribute(q,note):
    q,note=(re.sub(r"\s+","",unicodedata.normalize("NFKC",s)) for s in (q,note))
    for ask,evidence in _RULES:
        if ask.search(q) and not evidence.search(note):
            return True
    return False


def incompatible(q,note):
    if missing_attribute(q,note):
        return True
    q,note=(re.sub(r"\s+","",unicodedata.normalize("NFKC",s)) for s in (q,note))
    places={s[-2:] for s in _PLACE.findall(q)}
    other={s[-2:] for s in _PLACE.findall(note)}
    return bool(places and other and places.isdisjoint(other))
