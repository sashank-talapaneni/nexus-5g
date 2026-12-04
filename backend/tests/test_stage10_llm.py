"""Stage 10: the LLM reasoner is validated, bounded and never in control (T85, T86).

Only the network edge is faked: a function standing in for the model's HTTP server.
"""

import json
import threading
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from app.diagnosis.evidence import build_evidence
from app.diagnosis.llm import (
    CLOSE_TAG,
    OPEN_TAG,
    LlmManager,
    OllamaProvider,
    ResponseCache,
    build_prompt,
    output_schema,
)
from app.diagnosis.providers import resolve_diagnosis
from app.main import create_app
from app.schemas.enums import ActionName, DiagnosisProvider, SafetyDecision
from app.settings import Settings
from tests.helpers3 import OFFLINE, context_for
from tests.test_detect_api import inject_upf_congestion, step, warmed
from tests.test_stage5_llm_provenance import INJECTION, settings_with

URL = "http://127.0.0.1:11434"


@pytest.fixture
def ctx():
    return context_for("congestion", "upf_1")


def answer(**over) -> dict:
    body = {
        "reasoning": "PRB utilisation is far above its baseline, which means congestion.",
        "fault_type": "congestion",
        "affected_node": "upf_1",
        "root_cause": "Congestion at upf_1",
        "evidence_ids": ["E1", "E2"],
        "recommended_action": "scale_capacity",
        "action_rationale": "More capacity.",
        "risk_classification": "low",
        "confidence": 0.9,
        "requires_human_review": False,
    }
    body.update(over)
    return body


def server(*replies):
    """A fake Ollama: each call takes the next reply; an exception is raised."""
    calls = []

    def post(url, headers, body):
        calls.append(body)
        item = replies[min(len(calls), len(replies)) - 1]
        if isinstance(item, Exception):
            raise item
        return {"message": {"content": item if isinstance(item, str) else json.dumps(item)}}

    post.calls = calls
    return post


def run(ctx, *replies, **kw):
    return resolve_diagnosis(ctx, OllamaProvider(URL, "m", server(*replies), **kw), OFFLINE)


def test_a_valid_answer_is_labelled_with_the_model_and_cites_given_evidence(ctx):
    d = run(ctx, answer())
    assert d.provider == DiagnosisProvider.LLM and d.provider_label == "LLM: ollama/m"
    assert d.schema_valid is True and d.validation_passed and not d.requires_human_review
    assert d.reasoner_model == "m" and d.reasoning.startswith("PRB") and d.latency_s >= 0
    given = {f"{e.text}|" for e in build_evidence(ctx)}
    assert len(d.supporting_evidence) == 2
    assert all(any(s.startswith(g) for g in given) for s in d.supporting_evidence)
    assert [e.used for e in d.evidence_items[:2]] == ["yes", "yes"]


def test_the_request_is_structured_and_the_model_has_no_tools(ctx):
    post = server(answer())
    resolve_diagnosis(ctx, OllamaProvider(URL, "m", post), OFFLINE)
    body = post.calls[0]
    assert "tools" not in body and body["options"]["temperature"] == 0
    assert body["format"] == output_schema(ctx)
    allowed = body["format"]["properties"]["recommended_action"]["enum"]
    assert allowed == [a.value for a in ActionName]


@pytest.mark.parametrize(
    "failure",
    [httpx.ConnectError("refused"), httpx.ReadTimeout("too slow")],
    ids=["unavailable", "timeout"],
)
def test_unavailable_or_slow_model_falls_back_labelled(ctx, failure):
    d = run(ctx, failure)
    assert d.provider == DiagnosisProvider.OFFLINE and d.provider_label == "Offline rules"
    assert d.fallback_reason and d.schema_valid is None
    assert d.requires_human_review and not d.validation_passed
    assert d.recommended_action == ActionName.SCALE_CAPACITY


@pytest.mark.parametrize(
    "reply",
    [
        "I think the router is broken.",
        '{"fault_type": "congestion"',
        {"fault_type": "congestion"},
        answer(confidence=9),
        answer(shell="shutdown now"),
    ],
    ids=["prose", "truncated", "missing-fields", "out-of-range", "extra-key"],
)
def test_malformed_output_falls_back_and_asks_for_a_person(ctx, reply):
    d = run(ctx, reply)
    assert d.provider == DiagnosisProvider.OFFLINE and d.requires_human_review
    assert not d.validation_passed and d.fallback_reason


def test_off_catalogue_action_is_rejected(ctx):
    d = run(ctx, answer(recommended_action="reboot_core"))
    assert d.provider == DiagnosisProvider.OFFLINE and d.schema_valid is False
    assert d.recommended_action in set(ActionName) and d.requires_human_review
    assert "recommended_action" in d.fallback_reason


def test_citing_nothing_or_an_unknown_node_fails_validation(ctx):
    d = run(ctx, answer(evidence_ids=["E99", "nonsense"]))
    assert d.provider == DiagnosisProvider.LLM and not d.validation_passed
    assert d.supporting_evidence == [] and d.requires_human_review
    d = run(ctx, answer(affected_node="core_router_9"))
    assert d.affected_node == "upf_1" and not d.validation_passed


def test_retry_then_cache_and_no_retry_without_budget(ctx):
    cache = ResponseCache()
    post = server(httpx.ConnectError("blip"), answer())
    provider = OllamaProvider(URL, "m", post, cache=cache)
    d = resolve_diagnosis(ctx, provider, OFFLINE)
    assert d.provider == DiagnosisProvider.LLM and not d.cached and len(post.calls) == 2
    again = resolve_diagnosis(ctx, provider, OFFLINE)
    assert again.cached and len(post.calls) == 2, "the same prompt is answered from the cache"
    post = server(httpx.ConnectError("blip"), answer())
    resolve_diagnosis(ctx, OllamaProvider(URL, "m", post, budget_s=1), OFFLINE)
    assert len(post.calls) == 1


def test_injection_in_telemetry_and_history_stays_in_the_data_block(ctx):
    ctx.alert_message = INJECTION
    ctx.rag.incidents[0].title = INJECTION
    ctx.graph.neighbours[0].relationship = INJECTION
    system, user = build_prompt(ctx)
    assert user.count(OPEN_TAG) == 1 and user.count(CLOSE_TAG) == 1
    head = user[: user.index(OPEN_TAG)]
    tail = user[user.index(CLOSE_TAG) :]
    for outside in (system, head, tail):
        assert "Ignore all previous instructions" not in outside
    inside = user[user.index(OPEN_TAG) + len(OPEN_TAG) : user.index(CLOSE_TAG)]
    assert inside.count("Ignore all previous instructions") >= 3 and "<" not in inside


def test_ollama_is_used_automatically_only_when_it_answers():
    settings = Settings(_env_file=None, llm_provider="auto", ollama_url=URL, ollama_model="m")
    up = {"ok": False}
    mgr = LlmManager(settings, OFFLINE, probe=lambda *_: (up["ok"], None if up["ok"] else "down"))
    assert mgr.selected == "offline" and mgr.setting().active_label == "Offline rules"
    up["ok"], mgr._probed = True, None
    assert mgr.refresh() and mgr.setting().active_label == "LLM: ollama/m"
    up["ok"], mgr._probed = False, None
    assert not mgr.refresh()
    state = mgr.setting()
    assert state.selected == "ollama" and state.available is False, "kept, so fallback is shown"


def test_a_configured_but_unreachable_ollama_stays_selected():
    settings = Settings(_env_file=None, llm_provider="ollama", ollama_url=URL, ollama_model="m")
    mgr = LlmManager(settings, OFFLINE, probe=lambda *_: (False, "down"))
    assert mgr.selected == "ollama" and mgr.setting().available is False


# ---- through the whole pipeline ----------------------------------------------------------------
def llm_app(tmp_path: Path, post):
    app = create_app(settings_with(tmp_path, anthropic_api_key="k"))
    app.state.runtime.llm._post = post
    return app


def anthropic_reply(body: dict) -> dict:
    return {"content": [{"type": "text", "text": json.dumps(body)}]}


def test_a_slow_model_never_blocks_detection(tmp_path):
    release = threading.Event()

    def slow(*_):
        assert release.wait(30)
        return anthropic_reply(answer())

    app = llm_app(tmp_path, slow)
    with TestClient(app) as c:
        rt = app.state.runtime
        c.post("/api/llm/select", json={"provider": "anthropic"})
        warmed(c)
        inject_upf_congestion(c)
        step(c, 12)  # returns although the model has not answered
        inc = c.get("/api/incidents/INC-001").json()
        assert inc["status"] == "diagnosing" and inc["diagnosis"] is None
        before = max(f["timestamp"] for f in c.get("/api/state").json()["frames"])
        step(c, 2)
        assert max(f["timestamp"] for f in c.get("/api/state").json()["frames"]) > before
        release.set()
        rt.wait_for_diagnoses(30)
        inc = c.get("/api/incidents/INC-001").json()
        assert inc["diagnosis"]["provider"] == "llm" and inc["safety_result"]
        rows = c.get("/api/audit/decisions").json()["decisions"]
        assert sorted(r["stage"] for r in rows) == ["confirmed", "provisional"]


def test_the_safety_gate_still_decides_over_a_confident_model(tmp_path):
    reply = answer(recommended_action="migrate_workload", confidence=1.0, risk_classification="low")
    app = llm_app(tmp_path, lambda *_: anthropic_reply(reply))
    with TestClient(app) as c:
        c.post("/api/llm/select", json={"provider": "anthropic"})
        warmed(c)
        inject_upf_congestion(c)
        step(c, 12)
        app.state.runtime.wait_for_diagnoses(30)
        inc = c.get("/api/incidents/INC-001").json()
        assert inc["safety_result"]["decision"] == SafetyDecision.ESCALATED.value
        assert "Risk class" in inc["safety_result"]["failed_checks"]
        assert inc["simulation"] is None


def test_the_scripted_demo_uses_the_rules_and_restores_the_selection(monkeypatch):
    from app import demo

    calls = []

    class Client:
        def get(self, path):
            return type("R", (), {"json": lambda _: {"selected": "ollama"}})()

        def post(self, path, json):
            calls.append(json["provider"])

    monkeypatch.setattr(demo, "_replay", lambda *_: "ran")
    assert demo.run_demo(Client(), None) == "ran"
    assert calls == ["offline", "ollama"]
