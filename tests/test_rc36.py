from tests.test_rc24 import Pilot
from dieshi_trial.pocket import dispatch
from dieshi_trial.activity import ActivityPort
from dieshi_trial.journal import Journal
from dieshi_trial.desk import server


class Pocket(Pilot):
    def do(self,op,**kw):
        return dispatch(self.db,dict(op=op,**kw))

    def test_pages(self):
        for i in range(21):
            self.db.add('测试条目'+str(i),'标签'+str(i))
        rows=self.do('cards',status='pending')
        self.assertTrue(rows['more'])
        self.assertEqual(len(rows['items']),20)
        self.assertEqual(self.do('cards',status='pending',cursor=2)['items'][0]['id'],1)
        self.assertEqual(len(self.do('cards',q='标签20',status='pending')['items']),1)
        self.assertRaises(ValueError,self.do,'cards',cursor=True)

    def test_batch_detects_change(self):
        self.db.add('放在海边','贝壳')
        self.db.add('放在花园','秋千')
        selected=[i['review'] for i in self.do('cards',status='pending')['items']]
        self.db.add('放在盒子','贝壳')
        self.assertRaises(ValueError,self.do,'batch',selected=selected)
        self.assertEqual(self.do('cards')['items'],[])
        self.do('batch',selected=selected[:1])
        self.assertEqual(len(self.do('cards')['items']),1)

    def test_revisions(self):
        k=self.card('雨伞在走廊','雨伞')
        self.do('edit',id=k,rev=2,note='雨伞在门口',tags='雨伞')
        self.assertRaises(ValueError,self.do,'pause',id=k,rev=2)
        self.assertEqual([i['note'] for i in self.do('timeline',id=k)['items']],['雨伞在走廊','雨伞在门口'])
        self.do('annotate',id=k,rev=3,nature='joke')
        self.assertEqual(self.do('cards')['items'][0]['nature'],'joke')
        self.assertRaises(ValueError,self.do,'remove',id=k,rev=3,confirm='')

    def test_cold(self):
        k=self.card('画轴在门后','画轴')
        self.do('watch',id=k,rev=2,days=45)
        self.assertEqual(self.do('cards')['items'][0]['days'],45)
        self.do('archive',id=k,rev=2)
        self.assertNotIn('门后',str(self.do('cards',status='archived')))
        self.do('restore',id=k,rev=3)
        self.assertEqual(self.do('cards')['items'],[])
        self.do('approve',id=k,rev=4)
        self.assertEqual(self.do('explain',q='画轴')['state'],'hit')
        self.assertEqual(self.do('metrics')['memory']['turns'],0)

    def test_opt_in_per_revision(self):
        a=ActivityPort(self.db,'writer')
        a.plan('ev','trip',action='visit')
        a.attempt('ev',permitted=True)
        a.outcome('ev','confirmed',receipt='secret')
        j=Journal(a,enabled=True)
        def write(n):
            j.record('trip','喜欢展览',previous=n,reason='私人感想' if n else '',question='私人感想',model='alpha',
                     source='self',stage='tentative',evidence=[('ev',0)])
        write(0)
        self.assertEqual(self.do('journal')['items'],[])
        j.share('trip',1,allow=True)
        data=self.do('journal')
        self.assertIn('喜欢展览',str(data))
        for private in ('私人感想','secret','alpha'):
            self.assertNotIn(private,str(data))
        j.share('trip',1,allow=False)
        self.assertEqual(self.do('journal')['items'],[])
        j.share('trip',1,allow=True)
        write(1)
        self.assertEqual(self.do('journal')['items'],[])
        self.assertRaises(ValueError,j.share,'trip',1,allow=True)

    def test_loopback(self):
        h,url=server(self.db,pocket=True)
        with h:
            self.assertEqual(h.server_address[0],'127.0.0.1')
            self.assertIn('/#',url)
