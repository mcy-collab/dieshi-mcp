from concurrent.futures import ThreadPoolExecutor
from dieshi_trial.handoff import JournalSlot
from tests import test_retract_interpretation as fixture
from tests.test_rc24 import Pilot


class Slot(Pilot):
    add_event = fixture.Correction.add_event
    reopen = fixture.Correction.reopen

    def setUp(self):
        super().setUp()
        from dieshi_trial.activity import ActivityPort
        from dieshi_trial.journal import Journal
        self.activity=ActivityPort(self.db,'writer',quiet=(0,0))
        self.journal=Journal(self.activity,enabled=True)
        self.add_event('call','她的反问表示她在生气。')
        self.journal.record('contact','我猜她在生气。',model='sample',source='self',
                            stage='tentative',evidence=[('call',1)])
        self.slot=JournalSlot(self.journal)

    def prepare(self):
        return self.slot.prepare('contact',permitted=True)

    def take(self,ticket):
        return self.slot.take(ticket,permitted=True)['block']

    def test_external_change(self):
        t=self.prepare()
        self.reopen().withdraw('contact',previous=1,model='sample',reason='撤回')
        self.assertFalse(self.take(t))
        self.assertIsNone(self.prepare())

    def test_revision(self):
        t=self.prepare()
        self.reopen().record('contact','不同想法',model='sample',source='self',
            stage='tentative',evidence=[('call',1)],previous=1,reason='重新思考')
        self.assertFalse(self.take(t))
        self.assertIn('不同想法',self.take(self.prepare()))

    def test_single_consumer(self):
        t=self.prepare()
        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(sum(bool(x) for x in pool.map(self.take,[t,t])),1)

    def test_denial_and_budget(self):
        self.assertIsNone(self.slot.prepare('contact',permitted=1))
        t=self.prepare()
        self.assertFalse(self.slot.take(t,permitted=False)['block'])
        self.assertFalse(self.take(t))
        self.assertFalse(self.slot.take(self.prepare(),permitted=True,limit=120)['block'])
        t=self.prepare()
        self.slot.clear()
        self.assertFalse(self.take(t))

    def test_obsolete_confirmation_cancels(self):
        t=self.prepare()
        with self.assertRaises(ValueError):
            self.slot.retract('contact',event='call',view_rev=2,journal_rev=1,confirm=True)
        self.assertFalse(self.take(t))
        self.assertTrue(self.take(self.prepare()))

    def test_no_cross_window(self):
        other=JournalSlot(self.reopen())
        ticket=self.prepare()
        self.assertFalse(other.take(ticket,permitted=True)['block'])
        self.assertNotIn('生气',repr(self.slot._pending))
        self.slot.retract('contact',event='call',view_rev=1,journal_rev=1,confirm=True)
        self.assertFalse(self.take(ticket))
