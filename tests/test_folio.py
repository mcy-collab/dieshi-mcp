import unittest,tempfile,json
from io import BytesIO
from pathlib import Path
from dieshi_trial.folio import OwnerApp,sample,owner,render
from dieshi_trial import changes

class Folio(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.db=sample(Path(t.name)/'demo')
        self.app=OwnerApp(self.db,'127.0.0.1:4500')
    def send(self,p,**opts):
        raw=json.dumps(p).encode()
        e={'wsgi.input':BytesIO(raw),'HTTP_HOST':self.app.host,'HTTP_X_DESK':self.app.key,
           'HTTP_ORIGIN':'http://'+self.app.host,'REQUEST_METHOD':'POST','PATH_INFO':'/owner',
           'CONTENT_LENGTH':str(len(raw)),'CONTENT_TYPE':'application/json'}
        e.update(opts)
        codes=[]
        value=b''.join(self.app(e,lambda s,h:codes.append(int(s[:3]))))
        return codes[0],value
    def test_local_only(self):
        p=dict(op='list')
        for kw in [{'HTTP_HOST':'example.com'},{'HTTP_ORIGIN':'https://example.com'},{'HTTP_X_DESK':''}]:
            self.assertEqual(self.send(p,**kw)[0],403)
        self.assertEqual(self.send(p)[0],200)
        self.assertEqual(self.send(dict(op='drop'))[0],400)
        code,html=self.send(p,PATH_INFO='/',REQUEST_METHOD='GET')
        self.assertEqual(code,200)
        self.assertNotIn(self.app.key.encode(),html)
        self.assertNotIn('黑胶手记'.encode(),html)
    def test_revision(self):
        r=json.loads(self.send(dict(op='list'))[1])
        t=r['tickets'][0]
        self.assertEqual(self.send(dict(op='review',accept='false',ticket=t['ticket']))[0],400)
        self.assertEqual(self.send(dict(op='review',accept=True,ticket=t['ticket']))[0],200)
        self.assertIn(t['note'],str(self.db.recall('唱片')))
        self.assertTrue(self.db.revisions(t['card']))
        self.assertFalse(json.loads(self.send(dict(op='list'))[1])['tickets'])
    def test_new(self):
        r=owner(self.db,dict(op='add',note='蓝花开了',tags='蓝花',lenses='语言,日常'))
        k=r['result']['id']
        self.assertNotIn('蓝花',str(self.db.recall('蓝花')))
        owner(self.db,dict(op='approve',id=k,rev=1))
        self.assertIn('蓝花',str(self.db.recall('查交叉：语言+日常')))
        self.assertEqual(self.send(dict(op='discard',id=k,rev=2))[0],400)
    def test_lesson(self):
        lesson=next(x for x in self.db.cards() if x['kind']=='lesson')
        p=dict(id=lesson['id'],rev=1)
        self.assertEqual(self.send(dict(p,op='approve'))[0],400)
        self.assertEqual(owner(self.db,dict(p,op='assess',good='两边接缝坐标怎么换算',bad='修改纯色背景'))['verified'],[p['id']])
        owner(self.db,dict(p,op='approve'))
        self.assertIn(lesson['note'],str(self.db.recall('怎样让红线跨屏继续画？')))
    def test_preview_isolated(self):
        self.db.add('这是另一本手记','另册')
        self.assertNotIn('这是另一本手记',render(True))
        self.assertNotIn('__PREVIEW__',render(True))
