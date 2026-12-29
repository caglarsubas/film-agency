from dataclasses import replace
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
import json
import tomllib
import unittest
from m3 import contract as m

class Contract(unittest.TestCase):
    def setUp(self):
        self.scope=m.Scope("DUMMY-A","E01","Test","E01-S04",2,"rev2","f"*64,"fixture","S04","P01","T1","ai_video")
        self.job=m.draft(self.scope)
        self.kl=m.choose("Kling 4.5",480,"text_or_frames")
        self.happy=m.choose("HappyWan",480,"standard")
    def trial(self,route=None,**kw):
        route=route or self.kl
        raw=json.dumps({k:route[k] for k in ('model','height','mode','provider')}).encode()
        return m.simulate(self.job,route,"mock.video","fixture-account",raw,**kw)
    def test_mcp_disabled(self):
        data=tomllib.loads(Path(__file__).with_name("saglayicilar.toml.example").read_text())['mcp_servers']
        self.assertEqual(set(data),{'brioi','loopling'})
        self.assertEqual(data['loopling']['enabled_tools'],[])
        self.assertEqual(set(data['brioi']['enabled_tools']),{'get_balance','search_models','get_model','estimate_cost','get_service_status'})
        for conf in data.values():
            self.assertIs(conf["enabled"],False)
            self.assertTrue(set(conf)<={'url','enabled','enabled_tools','tool_timeout_sec','disabled_tools'})
    def test_no_dispatch(self):
        for field in ("production","network","auto_fallback","auto_top_up","pilot_slots_per_provider","max_live_spend_usd"):
            with self.subTest(field),self.assertRaises(ValueError):
                m.check_policy({**m.POLICY,field:2})
        self.assertFalse(self.kl["allowed"])
    def test_model_selection(self):
        expected=[('Seedance 2.5',480,'unlimited','higgsfield'),('HappyWan',480,'standard','brioi'),
                  ('Kling 4.5',480,'multi_reference','brioi'),('Kling 4.5',480,'text_or_frames','loopling'),
                  ('Seedance 2.6',720,'standard','brioi'),('Seedance 2.6 Flash',480,'standard','loopling')]
        for model,height,mode,provider in expected:
            r=m.choose(model,height,mode)
            self.assertEqual(provider,r['provider']);self.assertFalse(r['allowed']);self.assertTrue(r['needs_catalog_check'])
        with self.assertRaises(ValueError):m.choose("Kling 4.5",720,"text_or_frames")
    def test_unconfirmed_flash(self):
        for name,height in [('Seedance 2.5 Flash',480),('Seedance 2.6 Flash',720)]:
            with self.assertRaises(ValueError):self.trial(m.choose(name,height,'standard'))
    def test_no_paid_fallback(self):
        route=m.choose("Seedance 2.5",480,"unlimited")
        self.assertEqual(m.fixture_cost(route,5,unit="included",price=None),Decimal(0))
        with self.assertRaises(ValueError):m.fixture_cost(route,5,unit="second",price="1")
        with self.assertRaises(ValueError):self.trial({**route,'provider':'brioi'})
    def test_reference_duration(self):
        self.assertEqual(m.fixture_cost(self.happy,'5.5',unit='second',price='0.01',ref_seconds='2.5'),Decimal('0.08'))
        with self.assertRaises(ValueError):m.fixture_cost(self.kl,5,unit='second',price='0.01',ref_seconds=1)
    def test_metering(self):
        r=m.choose('Seedance 2.6',720,'standard')
        self.assertEqual(m.fixture_cost(r,5,unit='second',price='0.1'),Decimal('0.5'))
        self.assertEqual(m.fixture_cost(r,5,unit='per_million_tokens',price='10',tokens=1500),Decimal('0.015'))
        with self.assertRaises(ValueError):m.fixture_cost(r,5,unit='second',price='0.2',tokens=10)
        with self.assertRaises(ValueError):m.fixture_cost(self.kl,5,unit='second',price='NaN')
    def test_multiref(self):
        r=m.choose('Kling 4.5',480,'multi_reference')
        with self.assertRaises(ValueError):m.fixture_cost(r,5,unit='second',price='0.1')
        self.assertEqual(m.fixture_cost(r,5,unit='quote',price='0.99'),Decimal('.99'))
    def test_slot(self):
        for route in (self.kl,self.happy):
            with self.assertRaises(ValueError):self.trial(route,occupied=1)
    def test_scope(self):
        a=self.trial()
        self.assertFalse(m.compare_binding(a,a)['allowed'])
        for k,v in dict(project='DUMMY-B',episode='E02',production='Other',work='E01-S06',attempt=3,
                        revision='rev3',edition='1'*64,epoch='stale',scene='S06',plan='P03',take='T2',operation='delivery').items():
            b=replace(a,job=replace(a.job,scope=replace(self.scope,**{k:v})))
            with self.subTest(k),self.assertRaises(ValueError):m.compare_binding(a,b)
    def test_recheck(self):
        a=self.trial()
        for k in ('provider','model','tool','account_alias','fingerprint','trial_id'):
            with self.subTest(k),self.assertRaises(ValueError):m.compare_binding(a,replace(a,**{k:'modified'}))
    def test_loopling_replay(self):
        a=self.trial()
        b=m.status_update(a,'mock-job','sent')
        self.assertEqual(a.replay_key,b.replay_key)
        self.assertNotEqual(a.replay_key,self.trial().replay_key)
        self.assertEqual(m.recovery(b,a),'READ_STATUS_ONLY')
        self.assertEqual(m.recovery(a,a),'NO_DISPATCH')
        self.assertEqual(a.job.uid,b.job.uid)
        with self.assertRaises(ValueError):m.recovery(b,replace(a,provider_job='another'))
    def test_uncertain_cost(self):
        for a in (self.trial(self.happy), self.trial(self.kl)):
            b=m.status_update(a,None,'uncertain')
            self.assertEqual(m.recovery(b,a),'RECONCILE_JOB_AND_COST')
            with self.assertRaises(ValueError):m.recovery(b,replace(a,provider="different"))
            with self.assertRaises(ValueError):m.status_update(b,'new','sent')
        self.assertIsNone(self.trial(self.happy).replay_key)
    def test_failed(self):
        a=self.trial()
        b=m.status_update(m.status_update(a,'external','sent'),'external','failed')
        self.assertEqual(m.recovery(b,a),'RECONCILE_BEFORE_NEW_TRIAL')
        with self.assertRaises(ValueError):m.status_update(b,'external','completed')
    def test_qc_link(self):
        a=self.trial()
        for event in ('sent','running','completed'):a=m.status_update(a,'mock',event)
        blob=b'synthetic';signature=sha256(blob).hexdigest()
        result=m.receipt(a,self.scope,'mock',signature,blob,'1.20')
        self.assertFalse(result['allowed']);self.assertEqual(result['quality'],'not_reviewed')
        self.assertEqual(result['local_job'],self.job.uid)
        for scope,ext,raw in ((replace(self.scope,scene='S06'),'mock',blob),(self.scope,'other',blob),(self.scope,'mock',b'x')):
            with self.assertRaises(ValueError):m.receipt(a,scope,ext,signature,raw,'1')
    def test_percentiles(self):
        rows=[dict(trial_id=i,provider="mock",route="A",status="completed",queue=i,generation=i*2,estimated_usd="0.1",actual_usd="0.12") for i in range(1,21)]
        rows.append(dict(trial_id=21,provider="mock",route="A",status="timeout",estimated_usd="0.1"))
        s=m.pilot_summary(rows)
        self.assertEqual(s['generation'],dict(n=20,p50=20,p95=38))
        self.assertEqual(s['queue']['p95'],19);self.assertEqual(s['timeout'],1)
        self.assertEqual(s['actual_usd'],dict(known_sum='2.40',unknown=1))
        with self.assertRaises(ValueError):m.pilot_summary(rows+rows[:1])
        with self.assertRaises(ValueError):m.pilot_summary(rows+[dict(rows[0],trial_id=22,route='B')])
