"""Conservative evidence checks. Only explicit, single-event templates can pass."""
import re
from .logic import WHEN

DAWN = r'(?:破晓|拂晓|天刚亮)'
DARK = r'(?:天没亮|天还没亮)'
ROAD = r'(?:在路上|路上|途中|开车时)'
DATE = r'(?:昨天|今天|前天|明天|后天|[0-9]{4}-[0-9]{2}-[0-9]{2})'
SONG = re.compile(
    rf'(?P<period>{DAWN}|{DARK})?(?:时|的时候)?(?P<place>{ROAD})?'
    r'(?:我)?(?:播放了|放了|放给你听了)《(?P<value>[^《》？?。]{1,60})》。?')
RESET = re.compile(
    r'额度(?:已于|实际于|于)(?P<value>(?:[01]?[0-9]|2[0-3])[:：][0-5][0-9])'
    r'(?:完成重置|重置成功|执行了重置)。?')
ASK_TITLE = re.compile(
    rf'{DATE}?(?:{DAWN}|{DARK})?(?:时|的时候)?{ROAD}?'
    r'(?:我)?(?:播放|放给你听|放)(?:了|的)?(?:那首歌?|歌曲|曲子|音乐|歌)?'
    r'(?:叫什么(?:名字)?|是哪首(?:歌)?|的歌名是什么)[?？]?')
ASK_TIME = re.compile(
    rf'{DATE}的?额度(?:实际|到底)?(?:是)?(?:几点|什么时候|何时)(?:执行|完成)?重置(?:的|了)?[?？]?')

COUNT = re.compile(r'那首歌(?:共|累计)?播放了?(?P<value>0|[1-9][0-9]{0,8})次。?')
ASK_COUNT = re.compile(rf'{DATE}?那首歌(?:共|累计)?播放了?(?:多少次|几次)[?？]?')

def intent(q):
    if re.search('额度|重置',q) and re.search('几点|何时|什么时候|时刻|时间',q):
        if not re.search('计划|安排|预定|预计',q) or '实际' in q:
            return 'reset_time'
    if re.search('歌|音乐|曲子|播放|放的那首|放给你听|旋律|听的那一段',q):
        if re.search('多少次|几次|几遍|多少遍',q):
            return 'play_count'
        if re.search('叫什么|曲名|歌名|哪首|听的那一段|放的那首',q):
            return 'song_title'

def qualify(q,out,direct_count):
    mode=intent(q)
    if not mode:
        if out['state']=='hit':
            out['decision']='reference_only'
        return out
    out.update(intent=mode, decision='abstain')
    facts=out['facts']
    if not facts:
        out['hint']='没有对应记录，不能据此确定答案。'
        return out
    # Linked cards and searchable tags are never proof of a shared event.
    proof=facts[0]
    note=proof['note']
    missing=[]
    if direct_count!=1 or proof['kind']=='lesson':
        missing.append('唯一直接事件记录')
    if WHEN.search(q) and (not out['event_day'] or proof['on_day']!=out['event_day']):
        missing.append('对应日期')
    if mode=='song_title':
        m=SONG.fullmatch(note)
        if not m:missing.append('明确播放事件及曲名')
        if '开车时' in q and (not m or m['place']!='开车时'):
            missing.append('开车场景')
        if (not ASK_TITLE.fullmatch(q) or ('我' in q and '我' not in note.split('《')[0])
                or ('给你听' in q and '给你听' not in note.split('《')[0])):
            missing.append('问句限定条件')
        # A title may itself contain a time or place.
        for pattern,key,label in ((DAWN,'period','破晓'),(DARK,'period','天未亮'),(ROAD,'place','路上')):
            if re.search(pattern,q) and not (m and re.fullmatch(pattern,m[key] or '')):
                missing.append(label)
    elif mode=='reset_time':
        m=RESET.fullmatch(note)
        if not m:missing.append('实际执行时刻')
        if not ASK_TIME.fullmatch(q) or not proof["on_day"]:missing.append('明确的重置日期与问法')
    else:
        m=COUNT.fullmatch(note)
        if not m or not ASK_COUNT.fullmatch(q):
            missing.append('经核实的播放次数')
        if not WHEN.search(q) and proof['on_day']:
            missing.append('累计统计范围')
    if missing:
        out.update(state='weak', missing=missing, facts=[],
                   hint='仅有相关线索，无法确认。请核对'+'、'.join(missing)+'。')
    else:
        value=m['value']+('次' if mode=='play_count' else '')
        out.update(decision='supported',answer=value,facts=[proof])
    return out
