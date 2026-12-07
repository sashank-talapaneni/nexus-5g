"""Stage 11 (T101): the optional local-model rephrase keeps the template on any doubt."""

import json

import httpx

from app.diagnosis.llm import LlmManager
from app.diagnosis.rephrase import rephrase, validate
from app.schemas.explain import RephraseRequest
from app.settings import Settings
from tests.helpers3 import OFFLINE

URL = "http://127.0.0.1:11434"
TEMPLATE = (
    "Blast radius fails: value 9, limit ≤ 4. "
    "The action would touch 9 components, more than the limit of 4."
)
REQ = RephraseRequest(text=TEMPLATE, numbers=["9", "4"])


def manager(
    reply: str | Exception, *, provider: str = "ollama", up: bool = True, calls: list | None = None
):
    def post(url, headers, body):
        if calls is not None:
            calls.append(body)
        if isinstance(reply, Exception):
            raise reply
        return {"message": {"content": reply}}

    s = Settings(
        _env_file=None, llm_provider=provider, ollama_url=URL, ollama_model="m", llm_budget_s=90
    )
    return LlmManager(
        s, OFFLINE, post=post, probe=lambda *_: (up, None if up else "Ollama is not reachable.")
    )


def test_offline_selected_keeps_template_without_calling():
    calls: list = []
    out = rephrase(manager("{}", provider="offline", calls=calls), REQ)
    assert out.rephrased is False and out.text == TEMPLATE and out.label == "template"
    assert "not selected" in out.reason and calls == []


def test_unreachable_model_keeps_template():
    out = rephrase(manager("{}", up=False), REQ)
    assert out.rephrased is False and out.text == TEMPLATE and "not reachable" in out.reason


def test_valid_reply_is_used_and_labelled():
    good = json.dumps(
        {"text": "The check fails: the fix would reach 9 parts, but only 4 are allowed."}
    )
    calls: list = []
    out = rephrase(manager(good, calls=calls), REQ)
    assert out.rephrased is True and out.label == "local model: ollama/m"
    assert "9" in out.text and "4" in out.text
    # the template is sent as delimited data, never as instructions
    assert "<untrusted_data>" in calls[0]["messages"][1]["content"]


def test_changed_or_added_number_is_rejected():
    changed = json.dumps({"text": "It fails: the fix would reach 8 parts; 4 are allowed."})
    out = rephrase(manager(changed), REQ)
    assert out.rephrased is False and out.text == TEMPLATE and "9" in out.reason
    added = json.dumps({"text": "It fails: it reaches 9 parts, 4 allowed, and costs 30 s."})
    assert "30" in rephrase(manager(added), REQ).reason


def test_new_claim_is_rejected():
    assert "guarantee" in validate(
        TEMPLATE, ["9", "4"], "It fails: 9 parts, 4 allowed. This is guaranteed safe."
    )
    assert validate("Not a guarantee.", [], "This is not a guarantee.") is None


def test_timeout_or_garbage_keeps_template():
    out = rephrase(manager(httpx.ReadTimeout("slow")), REQ)
    assert (
        out.rephrased is False and out.text == TEMPLATE and out.reason.startswith("The local model")
    )
    out = rephrase(manager('{"nope": 1}'), REQ)
    assert out.rephrased is False and out.text == TEMPLATE


def test_endpoint_returns_template_with_offline_rules(client):
    r = client.post("/api/explain/rephrase", json={"text": TEMPLATE, "numbers": ["9", "4"]})
    assert r.status_code == 200
    body = r.json()
    assert body["rephrased"] is False and body["text"] == TEMPLATE
    assert client.post("/api/explain/rephrase", json={"text": ""}).status_code == 422


def test_flipped_meaning_is_rejected_even_with_the_same_numbers():
    """T102: a real qwen2.5:3b reply kept 2.0% but said "at" the limit, not "already beyond"."""
    template = "packet loss is already beyond its SLA limit of 2.0%."
    reason = validate(template, ["2.0%"], "...packet loss is now at its SLA limit of 2.0%.")
    assert reason is not None and "beyond" in reason
    assert "fails" in validate(TEMPLATE, ["9", "4"], "It reaches 9 parts and 4 are allowed.")
    ok = "Packet loss is already beyond the 2.0% SLA limit."
    assert validate(template, ["2.0%"], ok) is None
