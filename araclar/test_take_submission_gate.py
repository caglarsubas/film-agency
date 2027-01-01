"""Offline tests only. This synthetic responder never reads a real decision."""
from dataclasses import replace
from hashlib import sha256
import unittest
from uuid import uuid4

from araclar.submission_gate import PanelGate
from backend import db
from m3.contract import Scope


def panel_fixture(remote_scope, *, active_count=68):
    """A single synthetic panel with fresh responses and one-use preflights."""
    app = dict(project="film-agency", production=remote_scope.production, work=remote_scope.work,
               attempt=remote_scope.attempt, revision=remote_scope.revision, edition=remote_scope.edition,
               epoch=remote_scope.epoch)
    shot = dict(scene=remote_scope.scene, plan=remote_scope.plan)
    seen = set()

    def call(name, arguments):
        if name == "film_agency_status" and arguments == {"work": remote_scope.work}:
            return dict(app, decision="APPROVED", status="AVAILABLE_FOR_CHECK", release="fixture-release",
                        plans=[shot.copy()], active=active_count, excluded=len(db.RULES) - active_count,
                        total=len(db.RULES))
        if name == "film_agency_preflight":
            expected = dict(app, **shot, operation="ai_video")
            if (set(arguments) == set(expected) | {"tool", "fingerprint", "request_id"}
                    and all(arguments[k] == v for k, v in expected.items())
                    and arguments["request_id"] not in seen):
                seen.add(arguments["request_id"])
                return dict(arguments, allowed=True, release="fixture-release")
        return {"allowed": False}

    return call


_SCOPE = Scope("local-project", "episode", "Synthetic", "remote-work", 1, "rev1", db.EDITION,
               "epoch-1", "S01", "P01", "T01", "ai_video")
_SHA = sha256(b'{"input":"fixture"}').hexdigest()


class PanelGateTests(unittest.TestCase):
    def check(self, call, scope=_SCOPE, tool="generate_video", digest=_SHA, request_id=None,
              active_count=68):
        return PanelGate(call).check(scope, tool, digest, str(uuid4()) if request_id is None else request_id,
                                     active_count=active_count)

    def test_request_projection_and_release_reread(self):
        answer = panel_fixture(_SCOPE)
        calls = []

        def call(name, arguments):
            calls.append((name, arguments.copy()))
            return dict(answer(name, arguments), reason=None, isError=False)

        for tool in ("generate_video", "POST /v1/videos", "POST /v1/video/generations"):
            calls.clear()
            request_id = str(uuid4())
            self.assertIsNone(self.check(call, tool=tool, request_id=request_id))
            status = ("film_agency_status", {"work": "remote-work"})
            self.assertEqual(calls, [status, ("film_agency_preflight", {
                "project": "film-agency", "production": "Synthetic", "work": "remote-work",
                "attempt": 1, "revision": "rev1", "edition": db.EDITION, "epoch": "epoch-1",
                "scene": "S01", "plan": "P01", "operation": "ai_video", "tool": tool,
                "fingerprint": _SHA, "request_id": request_id,
            }), status])

    def test_invalid_inputs_stop_before_status(self):
        calls = []
        for args in (dict(scope=None), dict(scope=replace(_SCOPE, attempt=True)),
                     dict(scope=replace(_SCOPE, edition="0" * 64)), dict(scope=replace(_SCOPE, plan=" ")),
                     dict(scope=replace(_SCOPE, operation="ai_voice")), dict(active_count=True),
                     dict(active_count=0), dict(active_count=len(db.RULES) + 1), dict(tool="other"),
                     dict(digest=_SHA.upper()), dict(digest=b"1"), dict(request_id=False),
                     dict(request_id="INVALID"), dict(request_id="00000000-0000-0000-0000-000000000000"),
                     dict(request_id=uuid4().hex)):
            with self.subTest(args=args), self.assertRaises(ValueError):
                self.check(lambda *v: calls.append(v), **args)
        self.assertEqual(calls, [])

    def test_no_saved_or_generic_grant(self):
        for source in (True, None, "approval.json", {"allowed": True}):
            with self.subTest(source=source), self.assertRaises(ValueError):
                self.check(source)
            with self.subTest(response=source), self.assertRaises(ValueError):
                self.check(lambda *_: source)

    def test_bad_status_cannot_open_preflight(self):
        plan = {"scene": "S01", "plan": "P01"}
        for changes in (dict(status="BLOCKED"), dict(decision="GEÇER"), dict(release=" "),
                        dict(reason="NO_RELEASE"), dict(isError=0), dict(revoked=True),
                        dict(attempt=True), dict(edition="0" * 64), dict(revision="other"),
                        dict(production="other"), dict(project="other"), dict(work="other"),
                        dict(epoch="other"), dict(scene="other"), dict(total=1),
                        dict(active=67, excluded=18), dict(excluded=17.0), dict(plans=[]),
                        dict(plans=[plan, plan]), dict(plans=[dict(plan, plan="other")]),
                        dict(plans=[dict(plan, scene="other")]), dict(plans=[plan, False])):
            names = []

            def call(name, arguments):
                names.append(name)
                return dict(panel_fixture(_SCOPE)(name, arguments), **changes)

            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.check(call)
            self.assertEqual(names, ["film_agency_status"])

    def test_missing_evidence_on_either_side(self):
        for index in (0, 1, 2):
            fixture = panel_fixture(_SCOPE)
            status = fixture("film_agency_status", {"work": _SCOPE.work})
            keys = set(status)
            if index == 1:
                keys -= {"plans", "decision", "active", "excluded", "total", "status"}
                keys |= {"allowed", "scene", "plan", "operation", "fingerprint", "tool", "request_id"}
            for key in keys:
                calls = []

                def call(name, arguments):
                    result = fixture(name, arguments)
                    if len(calls) == index:
                        del result[key]
                    calls.append(name)
                    return result

                with self.subTest(index=index, key=key), self.assertRaises(ValueError):
                    self.check(call)
                self.assertEqual(len(calls), index + 1)

    def test_preflight_must_bind_each_exact_argument(self):
        for changes in (dict(allowed=False), dict(allowed=1), dict(isError=True), dict(expired=True),
                        dict(release="other"), dict(request_id=str(uuid4())), dict(edition="0" * 64),
                        dict(operation="ai_image"), dict(fingerprint="0" * 64), dict(tool="POST /v1/videos"),
                        dict(project="other"), dict(production="other"), dict(work="other"),
                        dict(revision="other"), dict(epoch="other"), dict(attempt=True),
                        dict(scene="other"), dict(plan="other")):
            fixture = panel_fixture(_SCOPE)

            def call(name, arguments):
                if name == "film_agency_preflight":
                    # A transport that mutates its inputs cannot rewrite the expected echo.
                    if "fingerprint" in changes:
                        arguments.update(changes)
                    return dict(fixture(name, arguments), **changes)
                return fixture(name, arguments)

            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.check(call)

    def test_shared_response_changed_in_place(self):
        for changes in (dict(release="new"), dict(decision="REVOKED"),
                        dict(plans=[dict(scene="S01", plan="P01"), dict(scene="S01", plan="P02")])):
            fixture = panel_fixture(_SCOPE)
            status = fixture("film_agency_status", {"work": _SCOPE.work})

            def call(name, arguments):
                if name == "film_agency_status":
                    return status
                status.update(changes)
                return fixture(name, arguments)

            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.check(call)

    def test_replay_or_disconnection_never_falls_back(self):
        request_id = str(uuid4())
        fixture = panel_fixture(_SCOPE)
        self.check(fixture, request_id=request_id)
        with self.assertRaises(ValueError):
            self.check(fixture, request_id=request_id)
        for index in (0, 1, 2):
            calls = []

            def call(name, arguments):
                calls.append(name)
                if len(calls) == index + 1:
                    raise ConnectionError("private detail")
                return fixture(name, arguments)

            with self.subTest(index=index), self.assertRaisesRegex(ValueError, "^panel_unavailable$"):
                self.check(call)
            self.assertEqual(len(calls), index + 1)
