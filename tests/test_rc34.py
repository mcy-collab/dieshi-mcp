from unittest.mock import patch
from datetime import datetime,timedelta
from tests.test_rc24 import Pilot
from dieshi_trial.activity import ActivityPort
from dieshi_trial.logic import BJ
from dieshi_trial.scale import seed


class Retrieval(Pilot):
    def compare(self,q):
        self.db.indexed=True
        result=self.db.recall(q)
        self.db.indexed=False
        self.assertEqual(result,self.db.recall(q))
        return result

    def test_local_concept_basis(self):
        from dieshi_trial.encoder import LocalVectors
        k=self.card('冬装放在柜子里','衣物记录')
        e=self.db.paraphrase(k,2,'围巾放在哪里|领巾放在何处','围巾怎么清洗')['id']
        self.db.manage('approve',e,1)
        v=LocalVectors.from_groups([['围巾','领巾','围脖'],['放在','收纳'],['清洗','水洗']])
        self.db.bind_local(v)
        self.assertEqual(self.db.recall('围脖怎么收纳？')['references'][0]['via'],'encoder')
        self.assertFalse(self.db.recall('围脖怎么水洗？').get('references'))

    def test_large_no_scan(self):
        seed(self.db,1800)
        import dieshi_trial.store as store
        with patch.object(store,'explore',wraps=store.explore) as f:
            r=self.db.recall('回顾库存A00001的事')
            self.assertLess(len(f.call_args.args[2]),200)
            self.assertEqual(r['references'][0]['id'],10)

    def test_bridge_and_conflicting_versions(self):
        self.card('编号A12345，旧城蓝船','库存A12345')
        self.card('旧城蓝船停在水边','码头')
        q='帮我回顾一下库存A12345的事'
        self.assertEqual(self.compare(q)['state'],'related')
        self.card('另一艘船','码头')
        self.assertEqual(self.compare(q)['state'],'conflict')

    def test_common_bridge_and_substring(self):
        self.card('编号Q00222，旧城蓝船','柜子')
        for i in range(6):
            self.card(f'旧城蓝船启程{i}',f'船队{i}')
        self.card('编号Q002220，另一码头','沙洲')
        r=self.compare('回顾Q00222')
        self.assertEqual(len(r['references']),1)
        self.assertEqual(r['references'][0]['note'],'编号Q00222，旧城蓝船')

    def test_two_spans(self):
        k=self.card('盒子在柜子里','档案材料')
        e=self.db.paraphrase(k,2,'手工纸的尺寸多少|如何收纳彩色丝带','回形针如何保管')['id']
        self.db.manage('approve',e,1)
        q='手工纸配的丝带呢？'
        self.assertEqual(self.compare(q)['references'][0]['via'],'paired_spans')
        for text in ['手工纸呢？','手工纸配回形针和丝带呢？','朋友的手工纸配的丝带呢？']:
            self.assertFalse(self.compare(text).get('references'))
        self.db.teach(k,2,q,False)
        self.assertFalse(self.compare(q).get('references'))

    @patch('dieshi_trial.activity._now',return_value=datetime(2030,1,1,12,tzinfo=BJ))
    def test_repeat_decay(self,clock):
        k=self.db.add('去海边散步','海边',kind='owner',who='us')['id']
        self.db.manage('approve',k,1)
        p=ActivityPort(self.db,'test',cues={('room','sea'):(k,2,('下雨',))})
        for i in range(3):
            p.record_use('sent'+str(i),'room','sea','mentioned')
        clock.return_value+=timedelta(days=8)
        self.assertEqual(p.suggest('room','下雨了',permitted=True)['reason'],'repeated')
        clock.return_value+=timedelta(days=7)
        self.assertEqual(p.suggest('room','下雨了',permitted=True)['reason'],'cue')
