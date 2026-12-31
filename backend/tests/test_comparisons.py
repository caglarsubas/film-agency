"""Local comparison history against a temporary PostgreSQL cluster and fictional catalog."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import datetime
from hashlib import sha256
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier
from unittest import TestCase, skipUnless
from unittest.mock import patch
from uuid import uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient
from psycopg.errors import RaiseException

from backend import comparisons, db, providers


def session():
    return {"X-Session-Id": str(uuid4())}


def variant(provider, model, mode, **options):
    return dict(provider=provider, model=model, height=480, mode=mode,
                override="", seed=None, clip_id=None, note="") | options


@skipUnless(os.getenv("FILM_TEST_SOCKET"), "Run on an isolated local PostgreSQL cluster.")
class Comparisons(TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.enterContext(patch.dict(os.environ, PICTAL_LIBRARY=str(root)))
        self.file = root / "media/example.mp4"
        self.file.parent.mkdir()
        self.file.write_bytes(b"synthetic")
        self.source = dict(size=9, path="media/example.mp4", sha256=sha256(b"synthetic").hexdigest())
        text = dict(en="Example", tr="Örnek")
        take = dict(id="a", group="take", provider="brioi", title=text, description=text,
                    width=160, height=96, frames=12, fps=24.0, source=self.source)
        cut = {k: v for k, v in take.items() if k != "provider"} | dict(id="cut", group="cut")
        work = dict(id="s04", title="Shot", revision="v2", stage="review", next=text, notes=[],
                    summary=text, clips=[take, cut])
        other = work | dict(id="s06", clips=[take | dict(id="other")])
        self.project = uuid4().hex
        self.peer = uuid4().hex
        self.catalog = dict(version=1, projects=[
            dict(id=self.project, kind="film", title="Demo", subtitle="One", works=[work, other]),
            dict(id=self.peer, kind="series", title="Another", subtitle="Two", works=[deepcopy(work)]),
        ])
        self.path = root / "catalog.json"
        self.save_catalog()
        self.url = f"/api/comparisons/{self.project}/s04"
        self.payload = dict(request_id=str(uuid4()), revision="v2", plan="P01", take="T01",
                            prompt="Pan slowly.", aspect="9:16", seconds=7, variants=[
                                variant("brioi", "HappyWan", "standard", clip_id="a", note="Local sample"),
                                variant("loopling", "Kling 4.5", "text_or_frames", seed=0, override="Hold still."),
                                variant("higgsfield", "Seedance 2.5", "unlimited"),
                            ])
        app = FastAPI()
        app.include_router(comparisons.router)
        self.client = self.enterContext(TestClient(app))

    def save_catalog(self):
        self.path.write_text(json.dumps(self.catalog))

    def post(self, payload, status=200, url=None):
        reply = self.client.post(url or self.url, headers=session(), json=payload)
        self.assertEqual(reply.status_code, status)
        return reply.json()

    def history(self, url=None):
        response = self.client.get(url or self.url, headers=session())
        self.assertEqual(response.status_code, 200)
        result = response.json()
        self.assertIs(result["allowed"], False)
        return result["items"]

    def counts(self):
        with db.connect() as conn:
            return conn.execute("""SELECT (SELECT count(*) FROM queue_jobs) AS jobs,
                (SELECT count(*) FROM queue_trials) AS trials,
                (SELECT count(*) FROM applications) AS applications,
                (SELECT count(*) FROM projects) AS projects""").fetchone()

    def test_three_rehearsals_share_a_temporary_job_and_create_no_queue_entries(self):
        before = self.counts()
        with patch.object(providers, "simulate", wraps=providers.simulate) as simulate:
            item = self.post(self.payload)
        calls = simulate.call_args_list
        self.assertEqual(len(calls), 3)
        self.assertEqual({c.args[0].uid for c in calls}, {item["request_id"]})
        self.assertEqual([c.kwargs["prompt"] for c in calls], ["Pan slowly.", "Hold still.", "Pan slowly."])
        self.assertEqual(calls[1].kwargs["seed"], 0)
        self.assertEqual(calls[0].kwargs["aspect"], "9:16")
        self.assertEqual(self.counts(), before)
        self.assertEqual(item.keys(), self.payload.keys() | {"version", "created_at", "allowed"})
        self.assertTrue(datetime.fromisoformat(item["created_at"]).tzinfo)
        self.assertEqual(item["version"], 1)
        self.assertFalse(item["allowed"])
        for v, original in zip(item["variants"], self.payload["variants"], strict=True):
            self.assertTrue(v["simulated"])
            self.assertEqual(v.keys(), original.keys() | {"estimate", "simulated", "reference_kind"})
            self.assertEqual({key: v[key] for key in original}, original)
        self.assertEqual([v["estimate"] for v in item["variants"]], ["0.09", "0.07", "0"])
        self.assertEqual([v["reference_kind"] for v in item["variants"]], ["video", "frames", "text"])
        self.assertEqual(self.history(), [item])
        for internal in ("example.mp4", "sha256", "fingerprint", self.source["sha256"], "trial_id"):
            self.assertNotIn(internal, json.dumps(item))

    def test_cross_session_replay_and_scope_isolation(self):
        item = self.post(self.payload)
        self.assertEqual(self.post(self.payload), item)
        other = self.url.replace(self.project, self.peer)
        self.assertEqual(self.history(other), [])
        self.assertEqual(self.history(self.url.replace("s04", "s06")), [])
        self.post(self.payload, 409, other)
        self.post(self.payload | {"prompt": "Changed"}, 409)
        self.post(self.payload | {"variants": self.payload["variants"][1:]}, 409)
        self.assertEqual(self.history(), [item])

    def test_concurrent_replays_and_versions_per_shot(self):
        def race(rows):
            barrier = Barrier(2, timeout=5)

            def save(row):
                barrier.wait()
                return self.post(row)

            with ThreadPoolExecutor(max_workers=2) as pool:
                return list(pool.map(save, rows))

        a, b = race([self.payload, self.payload])
        self.assertEqual(a, b)
        versions = race([self.payload | dict(request_id=str(uuid4()), seconds=i) for i in (5, 10)])
        self.assertEqual({r["version"] for r in versions}, {2, 3})
        self.assertEqual([item["version"] for item in self.history()], [3, 2, 1])
        for key in ({"plan": "P02"}, {"take": "T02"}):
            item = self.post(self.payload | key | dict(request_id=str(uuid4())))
            self.assertEqual(item["version"], 1)

    def test_validation_and_required_session(self):
        self.assertEqual(self.client.get(self.url).status_code, 422)
        self.assertEqual(self.client.post(self.url, json=self.payload).status_code, 422)
        self.assertEqual(self.client.delete(self.url, headers=session()).status_code, 405)
        variants = self.payload["variants"]
        for bad in (dict(plan="P/01"), dict(take=""), dict(seconds=True), dict(seconds=61),
                    dict(prompt=" "), dict(prompt="x" * 4001), dict(prompt="bad\x00text"),
                    dict(aspect="4:5"), dict(allowed=True), dict(variants=[]),
                    dict(variants=[variants[0]] * 2), dict(variants=variants + [variants[0]])):
            self.post(self.payload | bad, 422)
        for change in (dict(seed=True), dict(seed=-1), dict(seed=2147483648), dict(note="x" * 1001),
                       dict(override="x" * 4001), dict(height="480"), dict(source="local")):
            self.post(self.payload | dict(variants=[variants[0] | change]), 422)
        self.assertEqual(self.history(), [])

    def test_foreign_clips_wrong_provider_disabled_route_and_stale_revision(self):
        for url in (self.url.replace("s04", "unknown"), self.url.replace(self.project, "unknown")):
            self.post(self.payload, 404, url)
        self.post(self.payload | dict(revision="v1"), 409)
        for change in (dict(clip_id="cut"), dict(clip_id="other"), dict(provider="loopling", clip_id=None),
                       dict(model="Seedance 2.5 Flash"), dict(mode="unknown")):
            self.post(self.payload | dict(variants=[self.payload["variants"][0] | change]), 409)
        wrong = self.payload["variants"][1] | dict(clip_id="a")
        self.post(self.payload | dict(variants=[self.payload["variants"][0], wrong]), 409)
        self.assertEqual(self.history(), [])

    def test_replaced_file_and_revised_catalog_detach_old_clip(self):
        item = self.post(self.payload)
        self.file.write_bytes(b"different")  # same length
        self.assertIsNone(self.history()[0]["variants"][0]["clip_id"])
        self.post(self.payload | dict(request_id=str(uuid4())), 409)
        self.source["sha256"] = sha256(b"different").hexdigest()
        self.save_catalog()
        self.assertIsNone(self.history()[0]["variants"][0]["clip_id"])
        newer = self.post(self.payload | dict(request_id=str(uuid4())))
        self.assertEqual(newer["variants"][0]["clip_id"], "a")
        self.catalog["projects"][0]["works"][0]["revision"] = "v3"
        self.save_catalog()
        self.post(self.payload, 409)
        self.assertEqual(self.history()[1]["version"], item["version"])
        self.assertIsNone(self.history()[0]["variants"][0]["clip_id"])

    def test_history_is_immutable_and_uses_effective_prompt_for_fingerprint(self):
        self.post(self.payload)
        with db.connect() as conn:
            row = conn.execute("SELECT * FROM comparison_plans WHERE request_id=%s",
                               (self.payload["request_id"],)).fetchone()
            self.assertEqual(row["simulations"][0]["pin"]["sha256"], self.source["sha256"])
            for command in ("UPDATE comparison_plans SET version=10", "DELETE FROM comparison_plans"):
                with self.assertRaises(RaiseException), conn.transaction():
                    conn.execute(command + " WHERE request_id=%s", (self.payload["request_id"],))
        with patch.object(providers, "simulate", wraps=providers.simulate) as simulate:
            self.post(self.payload | dict(request_id=str(uuid4())))
        call = simulate.call_args_list[0]
        original = providers.simulate(*call.args, **call.kwargs)
        for change in (dict(prompt="New action."), dict(seed=42), dict(aspect="1:1"), dict(seconds=3)):
            changed = providers.simulate(*call.args, **(call.kwargs | change))
            self.assertNotEqual(original.trial.fingerprint, changed.trial.fingerprint)

    def pilot_plan(self):
        plan = deepcopy(self.payload)
        plan.update(aspect="16:9", seconds=5, prompt="Güneş doğuyor.  ")
        plan["variants"][1].update(seed=None, override="  Hold still.  ")
        return plan

    def test_three_provider_preview_matches_saved_version_and_prompt(self):
        before = self.counts()
        data = self.pilot_plan()
        item = self.post(data)
        url = self.url + "/" + item["request_id"] + "/draft"
        self.assertNotEqual(self.client.get(url).status_code, 200)
        response = self.client.get(url, headers=session())
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("Local sample", response.text)
        self.assertNotIn("example.mp4", response.text)
        result = response.json()
        self.assertEqual([result[k] for k in ("comparison_version", "plan", "take", "request_id")],
                         [item[k] for k in ("version", "plan", "take", "request_id")])
        self.assertEqual([result[k] for k in ("network", "allowed", "submissions")], [False, False, 0])
        a, b, c = result["variants"]
        self.assertEqual([r["provider"] for r in (a, b, c)], ["higgsfield", "brioi", "loopling"])
        self.assertEqual([r["override"] for r in (a, b, c)], [False, False, True])
        self.assertTrue(a["payload"]["params"]["use_unlim"])
        self.assertFalse(a["payload"]["params"]["use_credits"])
        self.assertEqual(a["payload"]["params"]["prompt"], data["prompt"])
        self.assertEqual(b["payload"]["prompt"], data["prompt"])
        self.assertEqual(c["payload"]["prompt"], "  Hold still.  ")
        for row in result["variants"]:
            config = next(v for v in data["variants"] if v["provider"] == row["provider"])
            body = {k: row[k] for k in ("provider", "model", "transport", "operation", "payload")}
            body.update(height=480, mode=config["mode"])
            encoded = json.dumps(body, separators=(",", ":"), sort_keys=True, ensure_ascii=False).encode()
            self.assertEqual(row["request_sha256"], sha256(encoded).hexdigest())
        next_item = self.post(dict(data, prompt="Later", request_id=str(uuid4())))
        other = self.client.get(url.replace(item["request_id"], next_item["request_id"]), headers=session()).json()
        self.assertNotEqual(other["variants"][1]["request_sha256"], b["request_sha256"])
        self.assertEqual(other["variants"][2], c)
        self.assertEqual(self.client.get(url, headers=session()).json(), result)
        for bad in [url.replace(self.project, self.peer), url.replace("s04", "s06")]:
            self.assertEqual(self.client.get(bad, headers=session()).status_code, 404)
        self.assertEqual(self.client.get(url + "?live=1", headers=session()).status_code, 422)
        self.file.write_bytes(b"corrupted")
        self.assertEqual(self.client.get(url, headers=session()).status_code, 409)
        self.assertEqual(self.counts(), before)

    def test_preview_never_silently_changes_unsupported_parameters(self):
        plan = self.pilot_plan()
        seeded = deepcopy(plan["variants"])
        seeded[0].update(seed=0)
        for options in (dict(seconds=6), dict(aspect="9:16"), dict(variants=seeded),
                        dict(variants=plan["variants"][:2])):
            item = self.post(dict(plan, request_id=str(uuid4()), **options))
            url = self.url + "/" + item["request_id"] + "/draft"
            self.assertEqual(self.client.get(url, headers=session()).status_code, 409)
        item = self.post(plan)
        url = self.url + "/" + item["request_id"] + "/draft"
        self.catalog["projects"][0]["works"][0]["revision"] = "v3"
        self.save_catalog()
        self.assertEqual(self.client.get(url, headers=session()).status_code, 409)
