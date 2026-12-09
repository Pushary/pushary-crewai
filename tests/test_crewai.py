"""Tests for the Pushary CrewAI adapter and its bound ask-human tool."""

import hashlib
import hmac
import importlib.util
import json
import os
import time
import unittest

import pushary_crewai as pc
from pushary import adapters

CREWAI_INSTALLED = importlib.util.find_spec("crewai") is not None


class FakeDecisions:
    def __init__(self, ask_result=None):
        self.ask_calls = []
        self._ask_result = ask_result or {}

    def ask(self, question, **kwargs):
        self.ask_calls.append({"question": question, **kwargs})
        return self._ask_result


class FakeClient:
    def __init__(self, decisions=None, enroll_result=None):
        self.decisions = decisions or FakeDecisions()
        self._enroll_result = enroll_result or {}
        self.enroll_calls = []

    def enroll(self, external_id):
        self.enroll_calls.append(external_id)
        return self._enroll_result


class WithFakeClient:
    def __init__(self, client):
        self.client = client
        self._orig = None
        self._orig_key = None

    def __enter__(self):
        self._orig = adapters.PusharyServer
        adapters.PusharyServer = lambda **kwargs: self.client
        self._orig_key = os.environ.get("PUSHARY_API_KEY")
        os.environ["PUSHARY_API_KEY"] = "pk_test.sk_test"
        return self.client

    def __exit__(self, *exc):
        adapters.PusharyServer = self._orig
        if self._orig_key is None:
            os.environ.pop("PUSHARY_API_KEY", None)
        else:
            os.environ["PUSHARY_API_KEY"] = self._orig_key


SECRET = "whsec_test"


def sign(body: str) -> str:
    return hmac.new(SECRET.encode(), body.encode(), hashlib.sha256).hexdigest()


def sign_timestamped(body: str, unix_seconds: int) -> str:
    digest = hmac.new(SECRET.encode(), f"{unix_seconds}.{body}".encode(), hashlib.sha256).hexdigest()
    return f"t={unix_seconds},v1={digest}"


class ConnectTests(unittest.TestCase):
    def test_connect_returns_universal_link(self):
        client = FakeClient(enroll_result={"universalLink": "https://pushary.com/e/tok"})
        with WithFakeClient(client):
            self.assertEqual(pc.connect("user_1"), "https://pushary.com/e/tok")


class AskHumanTests(unittest.TestCase):
    def test_ask_human_forwards_deterministic_key_and_returns_dict(self):
        decisions = FakeDecisions(ask_result={"answered": True, "value": "yes", "approved": True})
        with WithFakeClient(FakeClient(decisions=decisions)):
            out = pc.ask_human("Approve?", external_id="user_1", node="gate", idempotency_key="operation-1")
        self.assertTrue(out["approved"])
        self.assertEqual(
            decisions.ask_calls[0]["idempotency_key"],
            "operation-1",
        )


@unittest.skipUnless(CREWAI_INSTALLED, "needs crewai: pip install crewai")
class MakeToolTests(unittest.TestCase):
    def test_factory_builds_tool_bound_to_customer(self):
        decisions = FakeDecisions(ask_result={"answered": True, "value": "yes", "approved": True})
        with WithFakeClient(FakeClient(decisions=decisions)):
            tool = pc.make_ask_human_tool("user_1")
            self.assertIn("approved", tool._run("Approve?"))
        self.assertEqual(decisions.ask_calls[0]["external_id"], "user_1")

    def test_tool_sends_the_configured_backup_person(self):
        decisions = FakeDecisions(ask_result={"answered": True, "value": "yes", "approved": True})
        with WithFakeClient(FakeClient(decisions=decisions)):
            pc.make_ask_human_tool("user_1", fallback={"team": {"targetKind": "role", "targetRole": "admin"}, "afterSeconds": 300})._run("Approve?")
        self.assertEqual(decisions.ask_calls[0]["fallback"], {"team": {"targetKind": "role", "targetRole": "admin"}, "afterSeconds": 300})


class DescribeAnswerTests(unittest.TestCase):
    def test_formats_every_outcome(self):
        self.assertIn("approved", pc.describe_answer("confirm", {"answered": True, "approved": True}))
        self.assertIn("declined", pc.describe_answer("confirm", {"answered": True, "approved": False}))
        self.assertIn("NOT approved", pc.describe_answer("confirm", {"answered": False, "status": "expired"}))
        self.assertIn("B", pc.describe_answer("select", {"answered": True, "value": "B"}))


class ResolveCallbackTests(unittest.TestCase):
    def test_verifies_and_folds_approved(self):
        body = json.dumps({"correlationId": "d1", "answer": "yes", "answeredAt": ""})
        self.assertTrue(pc.resolve_pushary_callback(body, sign(body), SECRET)["approved"])

    def test_rejects_bad_signature(self):
        body = json.dumps({"correlationId": "d1", "answer": "yes", "answeredAt": ""})
        self.assertIsNone(pc.resolve_pushary_callback(body, "nope", SECRET))


class ResolveTimestampedCallbackTests(unittest.TestCase):
    BODY = json.dumps({"correlationId": "d1", "answer": "yes", "answeredAt": "", "context": "t-1"})

    def test_reads_the_pushary_signature_header(self):
        self.assertEqual(pc.TIMESTAMPED_SIGNATURE_HEADER, "Pushary-Signature")

    def test_verifies_a_fresh_signature_and_folds_approved(self):
        out = pc.resolve_timestamped_pushary_callback(self.BODY, sign_timestamped(self.BODY, int(time.time())), SECRET)
        self.assertEqual(out["correlationId"], "d1")
        self.assertTrue(out["approved"])
        self.assertEqual(out["context"], "t-1")

    def test_refuses_a_replay_past_the_tolerance(self):
        stale = sign_timestamped(self.BODY, int(time.time()) - 301)
        self.assertIsNone(pc.resolve_timestamped_pushary_callback(self.BODY, stale, SECRET))

    def test_refuses_a_body_only_signature_in_the_timestamped_header(self):
        self.assertIsNone(pc.resolve_timestamped_pushary_callback(self.BODY, sign(self.BODY), SECRET))

    def test_refuses_a_signature_over_another_body(self):
        other = json.dumps({"correlationId": "d1", "answer": "no", "answeredAt": ""})
        forged = sign_timestamped(other, int(time.time()))
        self.assertIsNone(pc.resolve_timestamped_pushary_callback(self.BODY, forged, SECRET))

    def test_refuses_a_missing_signature(self):
        self.assertIsNone(pc.resolve_timestamped_pushary_callback(self.BODY, None, SECRET))


class IsAffirmativeTests(unittest.TestCase):
    def test_fail_closed(self):
        self.assertTrue(pc.is_affirmative("yes"))
        self.assertFalse(pc.is_affirmative("no"))
        self.assertFalse(pc.is_affirmative(None))


if __name__ == "__main__":
    unittest.main()
