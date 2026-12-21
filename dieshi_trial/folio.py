"""Owner-only pilot. In-memory preview exports only the deterministic fixtures."""
from pathlib import Path
from tempfile import TemporaryDirectory
from . import _asset
import json,secrets,sys
from . import changes,lenses,classroom,courses
from .logic import check
from .companion import Companion
from .gateway import read_body,response
from .store import initialize,Store,today
from .budget import totals

def sample(root):
    db=initialize(root,owner='offline-pilot')
    changes.enable(db)
    lenses.demo(db)
    k=db.add('回家的时候，我们轮流挑一首唱片，听完一面才开灯。','唱片,开灯',kind='owner',
             origin='黑胶手记 · 冬',who='us',lenses='语言,关系,日常')['id']
    db.manage('approve',k,1)
    changes.request(db,k,2,'回家的时候，我们轮流挑一首唱片。有时只听一首，就开灯了。','唱片,开灯')
    db.add('准备做陶杯时，我会先在杯底画一轮弯月。','陶杯,弯月')
    key=courses.enroll(db,classroom.samples()[:1])[0]['id']
    db.manage('approve',key,1)
    bot=Companion(db,'pilot','cli',student=classroom.student)
    bot.turn('怎样让红线跨屏继续画？')
    block=bot.turn('唱片')['block']
    bot.turn('唱片',block)
    bot.receipt(**bot.binding,request_id='sample-one',input_tokens=1024,output_tokens=64,cached_tokens=256)
    return db

def state(db):
    with db.tx() as c:
        tickets=[dict(r) for r in c.execute('SELECT * FROM requests ORDER BY ticket')]
        verified=[r[0] for r in c.execute('SELECT id FROM cards JOIN assessed ON id=card AND cards.rev=assessed.rev WHERE passed=1')]
        versions=[dict(r) for r in c.execute('SELECT * FROM versions ORDER BY rev DESC')]
        progress=[dict(r) for r in c.execute('SELECT card,attempt,expires FROM shelf')]
    report=totals(db)
    return dict(today=today(),cards=db.cards(),tickets=tickets,verified=verified,versions=versions,progress=progress,
                usage=report,cache=[report['cache_reported_input'],report['host_usage']['cached']])

def owner(db,p):
    check(db.owner=='offline-pilot' and db.scope=='private')
    op=p['op']
    r=None
    if op=='review':r=changes.review(db,p['ticket'],p['accept'])
    elif op=='ask':r=db.recall(p['q'])
    elif op=='add':r=db.add(p['note'],p['tags'],kind='owner',origin='本机手记',who='self',lenses=p['lenses'])
    elif op!='list':
        k,v=p['id'],p['rev']
        check(type(k) is type(v) is int)
        if op=='assess':r=db.assess(k,v,p['good'],p['bad'])
        elif op=='request':r=changes.request(db,k,v,p['note'],p['tags'])
        else:
            check(op in ('approve','pause','resume','discard'))
            if op=='discard':
                with db.tx() as c:check(db.get(c,k,v)['status']=='pending')
                op='remove'
            r=db.manage(op,k,v)
    return dict(**state(db),result=r)

def render(preview=False):
    data=None
    if preview:
        with TemporaryDirectory() as t:
            db=sample(Path(t)/'sample')
            data=state(db)
            # Synthetic preview is a dated issue, independent of generation time.
            data['today']='2026-12-20'
            for card in data['cards']:
                card.pop('created',None)
                card['seen']=data['today']
    return _asset('folio.html').decode().replace('__PREVIEW__',json.dumps(data,ensure_ascii=True).replace('<',r'\u003c'))

class OwnerApp:
    def __init__(self,db,host):
        check(db.owner=='offline-pilot' and db.scope=='private')
        self.db,self.host,self.key=db,host,secrets.token_urlsafe(32)
        self.html=render().encode()
    def __call__(self,e,start):
        reply=lambda n,d=None:response(start,n,d)
        if e.get('HTTP_HOST')!=self.host or e.get('QUERY_STRING'):return reply(403)
        if e['REQUEST_METHOD']=='GET' and e['PATH_INFO']=='/':
            return response(start,200,self.html,[('Referrer-Policy','no-referrer'),
             ('Content-Security-Policy',"default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")],'text/html; charset=utf-8')
        if (e['REQUEST_METHOD']!='POST' or e['PATH_INFO']!='/owner'
            or e.get('HTTP_ORIGIN')!='http://'+self.host
            or not secrets.compare_digest(e.get('HTTP_X_DESK','').encode(),self.key.encode())):return reply(403)
        try:return reply(200,owner(self.db,read_body(e)))
        except (ValueError,TypeError,KeyError,OverflowError):return reply(400,{'error':'操作未完成，请刷新并核对版本、输入及复测结果。'})
        except Exception:return reply(503,{'error':'暂时无法读取，请重新加载。'})

def main():
    from wsgiref.simple_server import make_server,WSGIRequestHandler
    import argparse
    parser=argparse.ArgumentParser()
    parser.add_argument('mode',choices=['preview','open','init','exercise'])
    parser.add_argument('path',nargs='?')
    a=parser.parse_args()
    if a.mode!='exercise' and not a.path:parser.error('请标明单独的演练路径')
    if a.mode=='preview':
        with open(a.path,'x',encoding='utf8') as f:f.write(render(True))
        return
    if a.mode=='init':
        sample(a.path)
        return
    if a.mode=='exercise':
        with TemporaryDirectory() as t:
            db=sample(Path(t)/'demo')
            show(db,make_server,WSGIRequestHandler)
    else:show(Store(a.path),make_server,WSGIRequestHandler)

def show(db,make_server,handler):
    class Silent(handler):
        def log_message(self,*args):pass
    with make_server('127.0.0.1',0,None,handler_class=Silent) as http:
        app=OwnerApp(db,'127.0.0.1:'+str(http.server_port))
        http.set_app(app)
        print('本机临时管理地址，请勿转发，Ctrl+C 关闭。\nhttp://'+app.host+'/#'+app.key,flush=True)
        try:http.serve_forever()
        except KeyboardInterrupt:pass
if __name__=='__main__':main()
