"""A reviewed correction is a host event, never an inferred mood or permission."""
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from dieshi_trial import MemoryPort, Store
from dieshi_trial.activity import ActivityPort
from dieshi_trial.journal import Journal
from dieshi_trial.pocket import dispatch
from dieshi_trial.runtime import Runtime
from tests.test_rc24 import Pilot


class Correction(Pilot):
    def setUp(self):
        super().setUp()
        self.card('临时来电不方便，提前约好可以打电话，也可以发消息。','来电条件')
        self.activity = ActivityPort(self.db,'writer',quiet=(0,0))
        self.journal = Journal(self.activity, enabled=True)
        self.add_event('call', '她的反问表示她在生气。')
        self.add_event('other', '这次消息已送到。')
        self.journal.record('contact','我猜她在生气。',model='sample',source='self',
                            stage='tentative',evidence=[('call',1),('other',1)])
        self.journal.share('contact',1,allow=True)

    def add_event(self, key, note):
        self.activity.plan(key,'contact',action='visit')
        self.assertEqual(self.activity.attempt(key,permitted=True),'reserved')
        self.activity.outcome(key,'confirmed',receipt='fixture-'+key)
        self.activity.reflect(key,note,model='sample',source='self',stage='tentative')

    def reopen(self):
        return Journal(ActivityPort(Store(self.root),'writer'),enabled=True)

    def retract(self, **kw):
        args = dict(topic='contact',event='call',view_rev=1,journal_rev=1,confirm=True)
        return self.journal.retract_interpretation(**(args | kw))

    def test_correct_in_place_and_after_reopen(self):
        old = self.journal.handoff('contact')['block']
        self.assertIn('生气',old)
        self.assertIn('生气',str(dispatch(self.db,dict(op='journal'))))
        cards = self.db.cards()
        self.assertEqual(self.retract(),dict(action='clear',block='',view_rev=2,journal_rev=2))
        for i,j in enumerate((self.journal,self.reopen())):
            db = j.port.db
            self.assertEqual(j.handoff('contact',visible=old)['action'],'clear')
            self.assertEqual(j.port.views('call'),[])
            self.assertNotIn('生气',str(j.port.continuity('contact')))
            self.assertEqual(dispatch(db,dict(op='journal'))['items'],[])
            self.assertEqual(j.port.views('other')[0]['rev'],1)
            self.assertEqual(len(j.port.continuity('contact')['events']),2)
            self.assertEqual(db.cards(),cards)
            p = MemoryPort(db,'session'+str(i),'app',personal_review=True)
            host = Runtime(p)
            def ask(q,event):
                return host.request([dict(role='user',content=q)],event=event,**p.binding)
            self.assertIn('提前约好',ask('还记得来电条件吗？','contact')['block'])
            for n,q in enumerate(('我问进度就是催你吗？','我现在真的急，先给结论')):
                self.assertEqual(ask(q,str(n))['action'],'clear')
        self.assertIn('生气',self.journal.history('contact')[1]['note'])

    def test_text_alone_cannot_retract(self):
        p = MemoryPort(self.db,'window','app',personal_review=True)
        Runtime(p).request([dict(role='user',content='我只是问问')],event='turn',**p.binding)
        self.assertEqual(self.journal.snapshot('contact')['view']['rev'],1)
        self.assertEqual(self.activity.views('call')[0]['rev'],1)

    def test_target_and_confirmation(self):
        self.add_event('unrelated','不是本篇依据。')
        for change in (dict(confirm=False),dict(confirm=1),dict(peer='another'),
                       dict(event='unrelated'),dict(topic='other'),dict(view_rev=True),
                       dict(view_rev=2),dict(journal_rev=2),dict(journal_rev=0)):
            self.assertRaises(ValueError,self.retract,**change)
        self.assertEqual(self.reopen().snapshot('contact')['view']['rev'],1)

    def test_changed_evidence(self):
        self.activity.reflect('call','修订后的解释',previous=1,reason='重新核对',
                              model='sample',source='self',stage='tentative')
        self.assertRaises(ValueError,self.retract)
        self.assertEqual(self.activity.views('call')[0]['rev'],2)
        self.assertEqual(self.journal.history('contact')[0]['rev'],1)

    def test_transaction_rollback(self):
        with patch.object(self.db,'audit',side_effect=RuntimeError):
            self.assertRaises(RuntimeError,self.retract)
        self.assertEqual(self.reopen().snapshot('contact')['view']['rev'],1)
        self.assertEqual(self.activity.views('call')[0]['rev'],1)

    def test_concurrent_confirmation(self):
        def confirm(_):
            try:
                return self.retract()['journal_rev']
            except ValueError:
                return 0
        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(sorted(pool.map(confirm,range(2))),[0,2])
        self.assertEqual(len(self.journal.history('contact')),2)
        self.assertEqual(len(self.activity.views('call',history=True)),2)

    def test_sibling_evidence_changed_since_display(self):
        self.activity.reflect('other','另一项依据发生修订',previous=1,reason='重新核对',
                              model='sample',source='self',stage='tentative')
        self.assertEqual(self.journal.snapshot('contact')['reason'],'stale')
        self.assertRaises(ValueError,self.retract)
        self.assertEqual(self.activity.views('call')[0]['rev'],1)
        self.assertEqual(self.journal.history('contact')[0]['rev'],1)
