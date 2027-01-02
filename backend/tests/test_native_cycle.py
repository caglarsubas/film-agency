"""Exercise the Mac worker, Studio HTTP contract and private stdin bridge together, offline."""
import json
import os
import subprocess
import sys
from unittest import TestCase, skipUnless
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient

from backend import db, local
from backend.main import app
from backend.tests.test_desktop import READ, advance, headers, snapshot


REVIEW = "/api/v1/desktop/review"
WORKER = """
import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import { readFileSync } from 'node:fs'
import { homedir } from 'node:os'

globalThis.fetch = () => { throw Error('unexpected network call') }
const { simulate, syncCatalog } = await import('./clients/chatgpt-review.mjs')
const { recordLimits, store } = await import('./clients/chatgpt-catalog.mjs')
const { python, home, context, request_id } = JSON.parse(readFileSync(0, 'utf8'))
assert.equal(homedir(), home)
const operations = []
function command(data) {
  operations.push(data.op)
  return JSON.parse(execFileSync(python, ['-B','-m','backend.native_review'],
    {input:JSON.stringify(data), encoding:'utf8', timeout:15000}))
}
if (!request_id) {
  const local = store(home)
  const checked_at = new Date(Date.now()-60000).toISOString()
  local.saveRegistration({client_id:'oaiapp_test', subject_hash:'b'.repeat(64)})
  local.saveReport({checked_at, state:'checked', catalog:'listed', plan_permission:'verified',
    models:[{slug:'fixture', display_name:'Fixture'}]})
  recordLimits(home, {source:'chatgpt_settings_usage', app:'Pictal Studio',
    catalog_checked_at:checked_at, observed_at:new Date(Date.now()-1000).toISOString(),
    plan_enabled:true, weekly_limit_pct:10, used_pct:0, allow_app_credits:false, automatic_reload:false})
  const synced = await syncCatalog({home, command})
  assert.deepEqual(operations, ['sync'])
  console.log(JSON.stringify(synced))
} else {
  const readContext = async (...args) => {
    assert.deepEqual(args, ['/api/v1/desktop/context'])
    return context
  }
  const io = {home, command, readContext}
  const result = await simulate(request_id, io)
  assert.deepEqual(operations, ['inspect','claim','finish'])
  await assert.rejects(simulate(request_id, io))
  assert.deepEqual(operations, ['inspect','claim','finish','inspect'])
  console.log(JSON.stringify(result))
}
"""


@skipUnless(os.getenv("FILM_TEST_SOCKET"), "Disposable PostgreSQL required")
class NativeCycleTests(TestCase):
    def test_offline_mac_worker_returns_one_pending_review_for_v3(self):
        root = self.enterContext(local.temporary_cluster())
        home = root / "home"
        home.mkdir(mode=0o700)
        self.enterContext(patch.dict(os.environ, PICTAL_DESKTOP_PAUSED="0", PICTAL_DESKTOP_PROPOSALS="0"))
        client = self.enterContext(TestClient(app, base_url="http://127.0.0.1", headers=headers()))
        advance()
        before = snapshot()

        def worker(**data):
            env = dict(HOME=str(home), PATH=os.environ["PATH"], LANG="en_US.UTF-8",
                       FILM_TEST_SOCKET=str(root / "socket"), FILM_DATA_DIR=str(root))
            run = subprocess.run(["node", "--input-type=module", "-e", WORKER], cwd=db.ROOT, env=env,
                                 input=json.dumps(dict(python=sys.executable, home=str(home), **data)),
                                 text=True, capture_output=True, timeout=65)
            self.assertEqual(run.returncode, 0, run.stderr)
            return json.loads(run.stdout)

        self.assertEqual(worker(), dict(state="synced", model_count=1, weekly_limit_pct=10, live=False))
        view = client.get(REVIEW).json()
        self.assertEqual((view["revision"], view["mode"], view["weekly_limit_pct"]), ("v3", "offline", 10))
        request_id = str(uuid4())
        job = dict(request_id=request_id, model=view["models"][0]["slug"], focus="continuity",
                   context_id=view["context_id"], revision=view["revision"], base_version=view["proposal_version"],
                   catalog_checked_at=view["catalog_checked_at"])
        self.assertEqual(client.post(REVIEW, json=job).json()["latest"]["status"], "prepared")
        context = client.get(READ).json()
        result = worker(request_id=request_id, context=context)
        expected = dict(request_id=request_id, source="simulation", status="pending", correction="right_hand")
        self.assertEqual(result, dict(expected, requires_director=True))
        self.assertEqual(client.get(REVIEW).json()["latest"], dict(expected, model="fixture", focus="continuity"))
        self.assertEqual(client.get(READ).json(), context)
        self.assertEqual(snapshot(), before)
