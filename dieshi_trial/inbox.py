"""Local owner review. Suggestions are not decisions. No MCP entry point."""
import json
from collections import defaultdict
from .logic import check, norm, tag_keys
from .store import today


def keys(row):
    yield ('note', norm(row['note']))
    yield from tag_keys(row['tags'])


def inspect(c):
    pending = list(c.execute("SELECT * FROM cards WHERE status='pending' ORDER BY id"))
    if not pending:
        return []
    index = defaultdict(list)
    for row in pending:
        for key in keys(row):
            index[key].append(row['id'])
    for row in c.execute("SELECT id,note,tags FROM cards WHERE status IN ('active','paused')"):
        for key in keys(row):
            if key in index:
                index[key].append(row['id'])
    now = today()
    output = []
    for row in pending:
        flags = []
        related = set()
        for key in keys(row):
            others = set(index[key]) - {row['id']}
            if others:
                related.update(others)
                flags.append('疑似重复' if key[0]=='note' else '同标签，核对是否冲突')
        if row['on_day']:
            flags.append('指定日期已过' if row['on_day'] < now else '指定日期')
        if (row['kind'] not in ('proposal','auto') or row['lane']!='daily'
                or row['parent'] is not None or row['topic']=='tone'):
            flags.append('专项复核')
        output.append(dict(id=row['id'],rev=row['rev'],note=row['note'],tags=row['tags'],
                           kind=row['kind'],topic=row['topic'],on_day=row['on_day'],
                           flags=sorted(set(flags)),compare=sorted(related),batch=not flags))
    return sorted(output,key=lambda x:(not x['batch'],x['tags'],x['id']))


def queue(db):
    with db.tx() as c:
        return inspect(c)


def approve(db, selected):
    check(1 <= len(selected) <= 20 and len({r['id'] for r in selected})==len(selected))
    with db.tx(True) as c:
        current = {r['id']:r for r in inspect(c)}
        for r in selected:
            check(r.get('batch') is True and current.get(r['id'])==r,
                  '候选已变化或须单独复核，整批未批准')
        return [db._manage(c,'approve',r['id'],r['rev']) for r in selected]


def interactive(db):
    import sys
    check(sys.stdin.isatty() and sys.stdout.isatty(), '请在本人控制的交互终端复核')
    rows = queue(db)
    show = lambda r: print(json.dumps(r,ensure_ascii=False))
    for r in rows:
        show(r)
    allowed = {str(r['id']):r for r in rows if r['batch']}
    if not allowed:
        return []
    ids = input('只选 batch=true 的编号，空格分隔，最多20条，回车退出 > ').split()
    if not ids:
        return []
    check(len(ids)<=20 and len(set(ids))==len(ids) and all(i in allowed for i in ids))
    chosen = [allowed[i] for i in ids]
    for r in chosen:
        show(r)
    if input(f'核对以上 {len(ids)} 条，输入“确认批准”才生效 > ') != '确认批准':
        return []
    return approve(db,chosen)
