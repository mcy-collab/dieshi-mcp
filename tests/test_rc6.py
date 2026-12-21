"""Private, synthetic RC6 acceptance scenarios. No model or live history needed."""
import os,unittest,tempfile,threading
from http.client import HTTPConnection
from pathlib import Path
from unittest.mock import patch
from dieshi_trial.store import initialize,Store
from dieshi_trial import register
from dieshi_trial.budget import deliver,meter,usage,totals,HOLD
from dieshi_trial.desk import server,act,page
from dieshi_trial.bench import bench,ids
from dieshi_trial.practice import prepare
from train import build

class Scenarios(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.db=initialize(self.root/'private')
        self.work=initialize(self.root/'work','work')
        self.ask=self.db.recall
        self.change=self.db.manage
    def add(self,note='窗帘用杏色',tags='窗帘',lane='daily',**kw):
        k=self.db.add(note,tags,kind='owner',lane=lane,origin='样本一',**kw)['id']
        self.change('approve',k,1)
        return k

    def test_build(self):
        self.assertEqual(build(),(Path(__file__).resolve().parents[1]/'dieshi_trial/centroids.json').read_text(encoding='utf8'))
    def test_replay(self):
        d=bench()
        scores=[[sum(a[m]==a['want'] for a in group) for m in ['classic','lexical','full']] for group in d['batches'].values()]
        self.assertEqual(scores,[[0,3,6],[13,13,15],[12,12,15]])
        self.assertEqual([x['found'] for x in d['revision']],[False,True,False,True,False])
        self.assertEqual([x['action'] for x in d['turns']],['replace','keep','keep','replace','replace','replace','clear','replace'])
    def test_denial(self):
        for k in prepare(self.db):self.change('approve',k,1)
        for t in ['我不想让别人替我定去哪，别翻记录','不想让你查记忆','关闭记忆','我不希望你提行程','别再检索了']:
            self.assertEqual(self.ask(t)['state'],'skip')
        self.assertEqual(self.ask('不想让别人替我定去哪')['decision'],'reference_only')
        self.assertEqual(self.work.recall('不想让别人替我定去哪')['state'],'skip')
    def test_domains(self):
        self.add('窗帘用蓝色','窗帘','story',who='us')
        self.add('窗帘用灰色','窗帘','archive')
        self.add('窗帘用青色','窗帘','study')
        self.assertFalse(ids(self.ask('窗帘')))
        self.assertEqual(ids(self.ask('查作品：窗帘')),[1])
        self.assertEqual(ids(self.ask('查资料：窗帘')),[3])
        self.assertFalse(ids(self.ask('如何看我的窗帘')))
    def test_source(self):
        self.add(who='self')
        c=self.ask('窗帘')['facts'][0]
        self.assertEqual((c['origin'],c['who']),('样本一','self'))
    def test_owner_rev(self):
        k=self.add()
        self.change('evolve',k,2,'窗帘用紫色')
        self.change('correct',k,3,'窗帘用红色')
        self.assertEqual([x['note'] for x in self.db.revisions(k)],['窗帘用杏色'])
        self.assertNotIn('杏色',str(self.ask('窗帘')))
        self.assertNotIn('紫色',str(self.ask('窗帘')))
        with self.assertRaises(ValueError):self.change('evolve',k,2,'窗帘用白色')
        self.change('remove',k,4)
        self.assertFalse(Store(self.db.home).revisions(k))
    def test_work(self):
        for p in (dict(lane='story'),dict(lane='archive'),dict(who='self'),dict(topic='tone')):
            with self.assertRaises(ValueError):self.work.add('手工制品','手工',origin='示例',kind='owner',**p)
        self.work.add('折页须对齐','折页',origin='敏感出处名',kind='owner',lane='study')
        self.work.manage('approve',1,1)
        s=str(self.work.recall('查资料：折页'))
        self.assertIn('对齐',s)
        self.assertNotIn('敏感出处名',s)

    def lesson(self):
        k=self.add('先对齐折页，再切边。','折页','study')
        return self.db.add('先调齐纸张后裁边。','裁边',kind='lesson',parent=k,rev=2,positive='如何裁边',negative='装订方式')['id']
    def test_study_gate(self):
        k=self.lesson()
        def locked():
            with self.assertRaises(ValueError):self.change('approve',k,1)
        locked()
        with self.assertRaises(ValueError):self.db.assess(k,1,'如何裁边','装订方式')
        self.assertFalse(self.db.assess(k,1,'印刷方法','裁边注意事项')['passed'])
        locked()
        self.assertTrue(self.db.assess(k,1,'裁边注意事项','印刷方法')['passed'])
        self.assertFalse(ids(self.ask('如何裁边')))
        self.change('approve',k,1)
        r=self.ask('如何裁边')
        self.assertEqual((r['route'],ids(r),r['facts']),('local_study',[1,2],[]))
        self.assertEqual(r['references'][1]['source_id'],1)
        self.change('correct',1,2,'先试一个样本。')
        self.assertFalse(ids(self.ask('如何裁边')))
        self.assertEqual(self.db.cards()[1]['status'],'stale')
    def test_forget_lesson(self):
        k=self.lesson()
        self.db.assess(k,1,'裁边注意事项','印刷方法')
        self.change('remove',1,2)
        with self.db.tx() as c:self.assertEqual(c.execute('SELECT count(*) FROM assessed').fetchone()[0],0)
        self.assertFalse(self.db.cards())
    def test_story_not_lesson(self):
        self.add('窗帘用蓝色','窗帘','story')
        with self.assertRaises(ValueError):
            self.db.add('先调齐纸张后裁边。','裁边',kind='lesson',parent=1,rev=2,positive='如何裁边',negative='装订方式')
    def test_timeline(self):
        for stamp in ('22:39 放了第二首','05:41 放了第一首','05:41 放了另一首'):
            self.add(stamp,'曲目','event',on_day='2032-02-29')
        def ask(t):return self.ask('查事件：昨天 曲目'+t,'2032-03-01')
        self.assertEqual(ids(ask('')),[2,3,1])
        self.assertFalse(ask('')['facts'])
        self.assertEqual(ask(' 最早')['decision'],'abstain')
        self.assertEqual(ids(ask(' 最晚')),[1])
        self.change('pause',3,2)
        self.assertEqual(ids(ask(' 05:41')),[2])
        self.assertFalse(ids(self.ask('昨天曲目','2032-03-01')))
        self.assertFalse(ids(self.ask('查事件：今天 曲目','2032-03-01')))
    def test_invalid_event(self):
        for stamp in ('24:00 放歌','15:76 放歌','未知'):
            with self.assertRaises(ValueError):self.add(stamp,'曲目','event',on_day='2031-02-15')
        with self.assertRaises(ValueError):self.add('10:15 放歌','曲目','event')
        self.assertEqual(self.ask('查事件：2031-02-29 曲目')['decision'],'abstain')
    def vector_case(self):
        k=self.add('我会收集旅行留下的纸票。','旅行票根')
        r=self.db.paraphrase(k,2,'远行剩下的纸片|坐火车的凭证','宾馆发票')
        self.change('approve',r['id'],1)
        return '以前那些小小的纪念物呢？'
    def test_encoder(self):
        q=self.vector_case()
        self.assertFalse(ids(self.ask(q)))
        self.db.bind_local(lambda t:[[1,0],[1,0],[1,0],[0,1]])
        c=self.ask(q)['references'][0]
        self.assertEqual((c['via'],c['id']),('encoder',1))
        self.change('evolve',1,2,'我收集照片。')
        self.assertFalse(ids(self.ask(q)))
        with self.assertRaises(ValueError):self.work.bind_local(lambda t:[])
    def test_encoder_failure(self):
        q=self.vector_case()
        for v in ([[1,0]]*4,[[0,0]]*4,[[float('nan'),0]]*4,[[1,0]]*3,[[0,1]]*3+[[1,0,0]]):
            self.db.bind_local(lambda t:v)
            self.assertFalse(ids(self.ask(q)))
        self.db.bind_local(lambda t:1/0)
        self.assertFalse(ids(self.ask(q)))
    def test_no_encoder_on_restricted(self):
        self.vector_case()
        calls=[]
        self.db.bind_local(calls.append)
        for q in ['昨天几点？','不要调用记忆','那首歌播放多少次？','查资料：纸张','正式汇报']:
            self.ask(q)
        self.assertFalse(calls)

    def test_limit(self):
        self.add()
        r=self.ask('窗帘')
        p=deliver(r)
        self.assertEqual(deliver(r,p['units'])['block'],p['block'])
        tiny=deliver(r,p['units']-1)
        self.assertEqual(tiny['append'],HOLD)
        self.assertTrue(tiny['limited'])
        self.assertFalse(deliver(r,0)['block'])
        self.assertEqual(deliver(r,1000,counter=len)['units'],len(p['block']))
        with self.assertRaises(ValueError):deliver(r,1000,counter=lambda t:0)
    def test_meter(self):
        self.add()
        r=self.ask('窗帘')
        p=deliver(r)
        meter(self.db,p)
        meter(self.db,deliver(r,visible=p['block']))
        t=totals(self.db)
        self.assertEqual(t['memory']['kept'],1)
        self.assertEqual(t['memory']['added_chars'],p['block_chars'])
        self.assertEqual(t['memory']['block_chars'],2*p['block_chars'])
        self.assertIsNone(t['token_savings'])
        self.assertIsNone(t['host_usage']['inputs'])
    def test_receipt(self):
        self.assertTrue(usage(self.db,'test1',100,20)['added'])
        self.assertFalse(usage(self.db,'test1',100,20)['added'])
        with self.assertRaises(ValueError):usage(self.db,'test1',110,20)
        with self.assertRaises(ValueError):usage(self.db,'test2',100,20,101)
        usage(self.db,'test2',100,30,0)
        self.assertEqual(totals(self.db)['host_usage'],dict(requests=2,inputs=200,outputs=50,cached=0,cache_reports=1))
    def test_stale(self):
        self.add()
        last=deliver(self.ask('窗帘'))['block']
        self.change('correct',1,2,'窗帘用紫色')
        self.assertIn('紫色',deliver(self.ask('窗帘'),visible=last)['append'])
        self.assertEqual(deliver(self.ask('别查窗帘'),visible=last)['action'],'clear')
    def test_hook(self):
        self.add()
        class Host:
            dieshi_ephemeral_context=True
            def register_hook(self,k,f):setattr(self,k,f)
        h=Host()
        home=str(self.db.home)
        with patch.dict(os.environ,dict(DIESHI_TRIAL_HOME=home,DIESHI_TRIAL_SESSION='x',DIESHI_TRIAL_METRICS='1'),clear=True):
            register(h)
        slot=dict(home=home,platform='cli',session='x')
        def ask(t='窗帘'):
            return h.pre_llm_call(session_id='x',platform='cli',user_message=t,dieshi_slot=slot)
        self.assertIn('杏色',ask()['context'])
        self.assertIn('杏色',ask()['context'])
        slot.update(visible=True)
        self.assertIsNone(ask())
        self.assertEqual(slot['action'],'keep')
        self.assertFalse(slot['visible'])
        slot.update(visible=True)
        self.change('correct',1,2,'窗帘用紫色')
        self.assertIn('紫色',ask()['context'])
        self.assertIsNone(ask('别查'))
        self.assertEqual(slot['action'],'clear')
        self.assertEqual(totals(self.db)['memory']['kept'],1)
        ask()
        self.assertIsNone(ask(None))
        self.assertEqual(slot['block'],'')
        slot.update(session='other',visible=True)
        ask()
        self.assertEqual(slot['block'],'')
    def test_tone(self):
        self.add('工程间歇可以活泼些','语气',topic='tone')
        for i in range(5):self.db.event('x',str(i))
        self.assertIn('tone',self.ask('陪我聊聊吧',session='x',warm=True))
        self.change('correct',1,2,'工程间歇可以简短一点','活泼')
        self.assertFalse(ids(self.ask('活泼')))
        self.assertNotIn('tone',self.ask('正式汇报',session='x',warm=True))
        self.change('pause',1,3)
        self.assertNotIn('tone',self.ask('陪我聊聊吧',session='x',warm=True))
    def test_owner_only(self):
        http,url=server(self.db)
        host='127.0.0.1:'+str(http.server_port)
        th=threading.Thread(target=http.serve_forever,daemon=True)
        th.start()
        try:
            def post(origin='http://'+host,nonce=url.split('#')[-1]):
                c=HTTPConnection(host,timeout=3)
                c.request('POST','/owner','{"op":"list"}',{'Content-Type':'application/json','Origin':origin,'X-Desk':nonce})
                r=c.getresponse()
                r.read()
                c.close()
                return r.status
            self.assertEqual(post(),200)
            self.assertEqual(post(origin='http://wrong.local'),403)
            self.assertEqual(post(nonce=''),403)
        finally:
            http.shutdown()
            http.server_close()
            th.join()
    def test_page(self):
        self.assertNotIn('</script><b>',page({'sample':'</script><b>'}))
        with self.assertRaises(ValueError):act(self.db,{'op':'drop','id':1,'rev':1})
    def test_intersection(self):
        from dieshi_trial.lenses import demo
        demo(self.db)
        self.assertEqual(ids(self.ask('查交叉：关系+哲学')),[3,6])
        self.assertEqual(ids(self.ask('查交叉：语言+关系')),[2])
        self.assertEqual(self.work.recall('查交叉：关系')['state'],'skip')
        self.db.refocus(2,2,'语言，暗号')
        self.assertFalse(ids(self.ask('查交叉：语言+关系')))
        self.assertEqual(ids(self.ask('查交叉：语言+暗号')),[2])
        with self.assertRaises(ValueError):self.db.refocus(2,2,'关系')
        self.change('pause',2,3)
        self.assertFalse(ids(self.ask('查交叉：暗号')))
        self.change('resume',2,4)
        self.change('correct',2,5,'情况变化了。')
        self.assertFalse(ids(self.ask('查交叉：暗号')))
    def test_focus_date(self):
        self.add(lenses='日常',on_day='2031-02-21')
        self.assertFalse(ids(self.ask('查交叉：日常','2031-02-22')))
        self.assertEqual(ids(self.ask('查交叉：日常','2031-02-21')),[1])
        with self.assertRaises(ValueError):self.add(lenses='关系',topic='tone')
    def test_relearn(self):
        k=self.lesson()
        self.db.assess(k,1,'裁边注意事项','印刷方法')
        self.change('approve',k,1)
        self.db.feedback(k,2,True,'第一组演练通过')
        self.assertNotIn('第一组',str(self.ask('如何裁边')))
        self.db.feedback(k,2,False,'第二组结果有偏差')
        self.assertFalse(ids(self.ask('如何裁边')))
        with self.assertRaises(ValueError):self.change('resume',k,3)
        self.assertEqual(len(self.db.outcomes()),2)
        new=self.db.add('调整纸张后再裁边。','裁边',kind='lesson',parent=1,rev=2,positive='如何裁边',negative='装订方式')
        self.assertNotEqual(new['id'],k)
        self.assertEqual(new['status'],'pending')
        self.change('remove',1,2)
        self.assertFalse(self.db.outcomes())
    def test_tone_feedback(self):
        k=self.add('工程间歇可以活泼些','语气',topic='tone')
        self.db.feedback(k,2,False,'打断太频繁')
        self.assertEqual(self.db.cards()[0]['status'],'paused')
        self.change('correct',k,3,'工程间歇简短问候')
        self.change('resume',k,4)
        with self.assertRaises(ValueError):self.db.feedback(k,2,True,'上一次有效')
