"""Loopback-only owner console. Never enabled by the MCP or hook entry points."""
import json,secrets
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from . import _asset
from .logic import check
from .budget import deliver,totals,meter
from .bench import bench
from . import followup,nearby,paired,tutor,situations,context_demo,scenes,rehearsal,reading,courses,classroom,crosswalk

def act(db,p):
    check(type(p) is dict)
    op=p['op']
    result=None
    if op=='ask':
        check(p.get('visible') is None or isinstance(p['visible'],str))
        q=p['q']
        r=db.recall(q)
        packet=deliver(r,p['limit'],p.get('visible'))
        meter(db,packet)
        result=dict(answer=r,packet=packet)
        if tutor.empty(r):
            result['draft']=tutor.suggest(db,q)
            if not result['draft'] and len(q)<=96:result['near']=nearby.suggest(db,q)
    elif op in ('try-near','accept-near'):
        result=nearby.review(db,p['q'],p['draft'],p['good'],p['bad'],op=='accept-near')
    elif op in ('try-words','accept-words'):
        result=tutor.examine(db,p['draft'],p['q'],p['good'],p['bad'],op=='accept-words')
    elif op in ('try-pair','accept-pair'):
        result=paired.exercise(db,p['id'],p['rev'],p['lines'],p['words'] if op=='accept-pair' else None)
    elif op=='withdraw-pair':
        result=paired.withdraw(db,p['id'],p['rev'],p['pair_id'])
    elif op=='read-text':
        result=reading.ingest(db,p['text'],p['source'])
    elif op=='enroll':
        result=courses.enroll(db,p['items'])
    elif op=='attempt':
        result=courses.submit(db,p['id'],p['rev'],p['round'],p['answers'],p['note'],p['tags'],p['positive'],p['negative'])
    elif op=='anchor':
        result=db.add(p['note'],p['tags'],kind='owner',lane=p['lane'],who=p['who'],
                      origin=p['origin'],lenses=p.get('lenses',''),topic=p.get('topic','custom'),on_day=p.get('date',''))
    elif op!='list':
        k,rev=p['id'],p['rev']
        check(type(k) is type(rev) is int and 0<k<2**62 and 0<rev<2**62)
        if op in ('keep-link','drop-link'):
            result=followup.resolve(db,k,rev,p['dest'],p['dest_rev'],op=='keep-link')
        elif op=='scope-card':
            result=situations.bind(db,k,rev,p['horizon'],p['scene'],p['focus'],p['avoid'],p['happened'])
        elif op=='feedback':result=db.feedback(k,rev,p['ok'],p['observation'])
        elif op=='refocus':result=db.refocus(k,rev,p['lenses'])
        elif op=='history':result=db.revisions(k)
        elif op in ('rehearse','checked-release'):
            result=rehearsal.test(db,k,rev,p['good'],p['bad'],op=='checked-release')
        elif op=='assess':result=db.assess(k,rev,p['positive'],p['negative'])
        elif op=='paraphrase':result=db.paraphrase(k,rev,p['positive'],p['negative'])
        elif op=='lesson':
            result=db.add(p['note'],p['tags'],kind='lesson',parent=k,rev=rev,
                          positive=p['positive'],negative=p['negative'])
        else:
            check(op in ('approve','pause','resume','correct','evolve','remove'))
            result=db.manage(op,k,rev,p.get('note'),p.get('tags'))
    with db.tx() as c:
        summary={x['card']:dict(x) for x in c.execute('SELECT card,expires,attempt,exclusions,body AS pattern FROM shelf LEFT JOIN patterns ON source=card')}
        marks={x['card']:x['round_no'] for x in c.execute('SELECT card,round_no FROM marks')}
    review = followup.review_queue(db)
    return dict(result=result, repairs=review['ready'], paused_links=review['paused'],
                shelf=summary, marks=marks, cards=db.cards(), outcomes=db.outcomes(),
                metrics=totals(db), scope=db.scope)

def page(data):
    raw=json.dumps(dict(data,near15=nearby.demo(),duet=paired.demo(),gap13=tutor.demo(),context12=context_demo.demo(),scenes=scenes.demo(),retry10=rehearsal.demo(),dialog=reading.preview(),journeys=data.get('journeys') or crosswalk.run(),lesson=data.get('lesson') or classroom.demo()),ensure_ascii=True).replace('<',r'\u003c')
    return _asset('desk.html').decode().replace('__DATA__',raw)

def server(db,*,pocket=False):
    handler=act
    if pocket:
        from .pocket import dispatch
        check(db.scope=='private' and db.owner=='offline-pilot')
        handler=dispatch
    nonce=secrets.token_urlsafe(32)
    html=_asset('pocket.html') if pocket else page({'local':True,'demo':bench()}).encode()
    class Owner(BaseHTTPRequestHandler):
        def log_message(self,*a):pass
        def reply(self,status,data=b'',kind='application/json'):
            self.send_response(status)
            self.send_header('Content-Type',kind+'; charset=utf-8')
            self.send_header('Cache-Control','no-store')
            self.send_header('Referrer-Policy','no-referrer')
            self.send_header('Content-Security-Policy',"default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
            self.send_header('Content-Length',str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        def do_GET(self):
            if self.path!='/' or self.headers.get('Host')!=host:return self.reply(403)
            self.reply(200,html,'text/html')
        def do_POST(self):
            if (self.path!='/owner' or self.headers.get('Host')!=host or
               self.headers.get('Origin')!='http://'+host or
               self.headers.get('Content-Type')!='application/json' or
               self.headers.get('X-Desk')!=nonce):return self.reply(403)
            try:
                n=int(self.headers['Content-Length'])
                check(0<n<=65536)
                self.connection.settimeout(4)
                p=json.loads(self.rfile.read(n).decode())
                data=handler(db,p)
                self.reply(200,json.dumps(data).encode())
            except (ValueError,TypeError,KeyError,OverflowError) as e:
                msg=str(e) if type(e) is ValueError else '请核对输入'
                self.reply(400,json.dumps(dict(error=msg)).encode())
            except Exception:
                self.reply(503,b'{}')
    class Local(ThreadingHTTPServer):
        def get_request(self):
            sock,addr=super().get_request()
            sock.settimeout(5)
            return sock,addr
    http=Local(('127.0.0.1',0),Owner)
    host='127.0.0.1:'+str(http.server_port)
    return http,'http://'+host+'/#'+nonce

def serve_local(db,*,pocket=False):
    http,url=server(db,pocket=pocket)
    with http:
        print('同机私密试用链接，含临时管理凭据，请勿转发。Ctrl+C 关闭。',flush=True)
        print(url,flush=True)
        try:http.serve_forever()
        except KeyboardInterrupt:pass
