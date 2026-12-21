import os,unittest,tempfile,subprocess,sys,json
from pathlib import Path
from unittest.mock import patch
from dieshi_trial.field import evaluate,seed_field,CASES
from dieshi_trial.store import initialize,Store
from dieshi_trial.rpc import Protocol
from dieshi_trial import register

def ids(result):
    return [r['id'] for r in result.get('references',[])]

class Trail(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.db=initialize(self.root/'qa')
        seed_field(self.db)
        self.ask=self.db.recall

    def add(self,text,tag,**kw):
        card=self.db.add(text,tag,**kw)
        self.db.manage('approve',card['id'],1)
        return card['id']

    def test_from_text(self):
        r=self.ask(CASES[0][1])
        self.assertEqual(ids(r),[1,2])
        self.assertEqual(r['references'][1]['source'],1)
        self.assertEqual(r['references'][1]['cue'],'蓝格收据')
        self.assertFalse(r['facts'])
        self.assertNotIn('answer',r)

    def test_no_fixed_dictionary(self):
        i=self.add('朝雾车站用的是葡萄信笺。','临时甲')
        j=self.add('葡萄信笺分作两册。','临时乙')
        self.assertEqual(ids(self.ask('回顾朝雾车站')),[i,j])

    def test_shared_tag(self):
        self.assertEqual(ids(self.ask(CASES[1][1])),[4,5])
    def test_no_ascii_prefix(self):
        self.assertEqual(ids(self.ask(CASES[2][1])),[7,8])
    def test_no_common_phrase(self):
        for i in range(3):self.add('蓝格收据属于另一组'+str(i),'干扰'+str(i))
        self.assertEqual(ids(self.ask('回顾黄铜相机')),[1])
    def test_no_seed(self):
        r=self.ask(CASES[7][1])
        self.assertEqual(r['state'],'miss')
        self.assertEqual(r['decision'],'abstain')
    def test_no_private_expansion(self):
        w=initialize(self.root/'work','work')
        seed_field(w)
        self.assertNotIn('references',w.recall('帮我回顾黄铜相机'))
        r=w.recall('沿线找：黄铜相机')
        self.assertEqual(len(r['references']),2)
        for c in r['references']:self.assertEqual(set(c),{'on_day','kind','note'})
    def test_authority(self):
        for q in ['别回顾黄铜相机','小说里回顾黄铜相机','回顾黄铜相机的验证码']:
            self.assertEqual(self.ask(q)['state'],'skip')
        for q in ['黄铜相机','帮我回顾昨天的黄铜相机','回顾黄铜相机的歌名','回顾一下黄铜相机是多少元','复盘黄铜相机，排除收据']:
            self.assertNotIn('references',self.ask(q))
        self.db.teach(1,2,CASES[0][1],False)
        self.assertEqual(self.ask(CASES[0][1])['state'],'skip')
    def test_filters(self):
        self.add('黄铜相机一','语气',topic='tone')
        self.add('黄铜相机二','文档',kind='report')
        self.add('黄铜相机三','一月',on_day='2021-01-03')
        self.add('黄铜相机四','联合+检索')
        self.db.add('黄铜相机五','待审')
        self.assertEqual(ids(self.ask('回顾黄铜相机','2029-01-01')),[1,2])
    def test_hide(self):
        self.db.separate(14,2,15,2)
        self.assertEqual(ids(Store(self.db.home).recall('回顾古桥测绘')),[14])
        self.assertEqual(ids(self.ask('回顾展览中装置')),[15])
        self.assertEqual(set(ids(self.ask('回顾银色船票'))),{14,15})
        self.assertFalse(self.db.separate(15,2,14,2)['changed'])
        self.db.separate(15,2,14,2,True)
        self.assertEqual(ids(self.ask('回顾古桥测绘')),[14,15])
    def test_version(self):
        self.db.separate(14,2,15,2)
        self.db.manage('pause',15,2)
        self.db.manage('resume',15,3)
        self.assertEqual(ids(self.ask('回顾古桥测绘')),[14])
        self.db.manage('correct',15,4,'银色船票确认是测绘留下的。')
        self.assertEqual(ids(self.ask('回顾古桥测绘')),[14,15])
        with self.assertRaises(ValueError):self.db.separate(14,2,15,2)
    def test_derived_results(self):
        self.db.manage('pause',1,2)
        self.assertEqual(self.ask('复盘黄铜相机')['state'],'miss')
        self.db.manage('resume',1,3)
        self.db.manage('remove',2,2)
        self.assertEqual(ids(self.ask('复盘黄铜相机')),[1])
    def test_clipping(self):
        for i in range(5):self.add('黄铜相机'+str(i),'测试'+str(i))
        r=self.ask('回顾黄铜相机')
        self.assertEqual(r['decision'],'abstain')
        self.assertTrue(r['truncated'])
    def test_conflict(self):
        self.add('收据已经退回','物件乙')
        r=self.ask('回顾黄铜相机')
        self.assertEqual(r['state'],'conflict')
        self.assertNotIn('收据',str(r))
    def test_harness(self):
        class Host:
            dieshi_ephemeral_context=True
            hooks={}
            def register_hook(self,k,v):self.hooks[k]=v
        h=Host()
        with patch.dict(os.environ,dict(DIESHI_TRIAL_HOME=str(self.db.home),DIESHI_TRIAL_SESSION='ok'),clear=True):register(h)
        call=h.hooks['pre_llm_call']
        self.assertIn('植物图鉴',call(session_id='ok',platform='cli',user_message=CASES[0][1])['context'])
        self.assertIn('起点',call(session_id='ok',platform='cli',user_message=CASES[7][1])['context'])
        self.assertIsNone(call(session_id='different',platform='cli',user_message=CASES[0][1]))
    def test_no_write(self):
        before=self.db.history()
        self.ask('回顾黄铜相机')
        self.assertEqual(before,self.db.history())
        self.assertNotIn('separate',str(Protocol(self.db,True).available))
    def test_feedback_cli(self):
        base=[sys.executable,'-B',str(Path(__file__).resolve().parents[1]/'trial.py'),'--root',str(self.db.home)]
        for act,wanted in [('separate',[14]),('restore-trail',[14,15])]:
            result=json.loads(subprocess.check_output(base+[act,'14','2','15','2']))
            self.assertTrue(result['changed'])
            self.assertEqual(ids(self.ask('回顾古桥测绘')),wanted)
    def test_counts(self):
        d=evaluate()
        for arm in ['literal','extended']:
            self.assertEqual(d['counts'][arm]['correct']+d['counts'][arm]['missed'],13)
        self.assertEqual(ids(d['corrected']),[14])
        self.assertEqual(ids(d['restored']),[14,15])
