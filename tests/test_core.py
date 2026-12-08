from types import SimpleNamespace as NS

import httpx
from groq import APITimeoutError, RateLimitError

import pytest
from pydantic import ValidationError

from agent import AgentError, Answer, interpret
from catalogue import UC_HOME, Service, load_catalogue
from db import DEMO_ID, SQLiteStore, choose_proof, clean_label, valid_pincode
from llm import MODEL_NAME

SERVICES = load_catalogue()
CASES = [
    ("kitchen sink choked water not going", "Sink or drain blockage"),
    ("AC se paani tapak raha hai", "AC repair"),
    ("geyser makes noise and water is lukewarm", "Geyser repair"),
    ("need threading and waxing before saturday", "Waxing and threading"),
    ("cockroaches in kitchen", "General pest control"),
    ("fan making noise", "Fan installation or repair"),
    ("haircut at home for my dad", "Haircut and grooming"),
]


def history(text):
    return [{"role": "user", "content": text}]


def fake(*items):
    calls = []
    def create(**kwargs):
        result = items[len(calls)]
        calls.append(kwargs)
        if isinstance(result, Exception):
            raise result
        return NS(choices=[NS(message=NS(content=result))])
    return NS(chat=NS(completions=NS(create=create))), calls


def test_catalogue():
    assert len(SERVICES) == 33
    assert len({s.category_key for s in SERVICES}) == 11
    assert all(s.target[0] == UC_HOME for s in SERVICES)
    for url in ["https://noturbancompany.com", "https://www.urbancompany.com@elsewhere.test/a",
                "https://www.urbancompany.com/a?x=y", "http://urbancompany.com/a"]:
        with pytest.raises(ValidationError):
            Service.model_validate(SERVICES[0].model_dump() | {"public_url": url})


@pytest.mark.parametrize("query, name", CASES)
def test_demo_match(query, name):
    assert interpret(history(query), SERVICES, local=True).match.service_name == name


def test_out_of_scope():
    assert interpret(history("book me a cab"), SERVICES, local=True).type == "out_of_scope"


@pytest.mark.parametrize("query, helpline", [("smell of gas in kitchen", "1906"),
                                            ("switch is sparking", "112"),
                                            ("water on a socket", "112"),
                                            ("gas ki smell aa rahi hai", "1906")])
def test_safety_before_model(query, helpline):
    model, calls = fake()
    answer = interpret(history(query), SERVICES, client=model)
    assert answer.type == "safety" and any(helpline in s for s in answer.safety_steps)
    assert calls == []


def test_schema_and_retry():
    with pytest.raises(ValidationError):
        Answer.model_validate({"type": "answer"})
    valid = '{"type":"answer","match":{"category_key":"plumbing","service_name":"Sink or drain blockage","why":"₹100 today"},"cost_drivers":["invented"],"confidence":"high"}'
    model, calls = fake("invalid", valid)
    answer = interpret(history("kitchen sink choked"), SERVICES, client=model)
    assert [x["model"] for x in calls] == [MODEL_NAME] * 2
    assert calls[0]["temperature"] == 0.2
    assert calls[0]["timeout"] == 20
    assert calls[0]["response_format"] == {"type": "json_object"}
    assert "invented" not in answer.cost_drivers
    assert "₹" not in answer.match.why
    model, calls = fake("invalid", "invalid")
    with pytest.raises(AgentError):
        interpret(history("test"), SERVICES, client=model)
    assert len(calls) == 2


def test_unknown_service_rejected():
    model, calls = fake(*['{"type":"answer","match":{"category_key":"generic","service_name":"invented","why":"test"}}'] * 2)
    with pytest.raises(AgentError):
        interpret(history("unknown"), SERVICES, client=model)


def test_clarify_budget():
    turns = [{"role": r, "content": t} for r, t in (
        ("user", "my sink"), ("assistant", "Does it drain?"), ("user", "no"),
        ("assistant", "Which room?"), ("user", "kitchen"),
    )]
    model, calls = fake('{"type":"clarify","clarifying_question":"What kind?"}',
                        '{"type":"answer","match":{"category_key":"plumbing","service_name":"Sink or drain blockage","why":"x"}}')
    assert interpret(turns, SERVICES, client=model).type == "answer"
    assert "Questions remaining: 0" in calls[0]["messages"][0]["content"]


def test_pincode_and_label():
    assert valid_pincode("560102")
    assert not valid_pincode("56010")
    assert not valid_pincode("१२३४५६")
    with pytest.raises(ValueError):
        clean_label("Flat A123")


def test_vouches_threshold_and_fallback(tmp_path):
    store = SQLiteStore(tmp_path / "db.sqlite3")
    demo = store.society(DEMO_ID)
    assert choose_proof(demo, store.counts(DEMO_ID), "plumbing").sample
    a = store.join("Oak Court", "560102", "HSR Layout, Bengaluru")
    b = store.join("Elm Court", "560102", "HSR Layout, Bengaluru")
    assert store.join("oak court", "560102", "HSR Layout, Bengaluru")["id"] == a["id"]
    assert store.vouch(a["id"], "plumbing", "t1")
    assert not store.vouch(a["id"], "plumbing", "t1")
    assert choose_proof(a, store.counts(a["id"]), "plumbing") is None
    assert store.vouch(b["id"], "plumbing", "t1")
    for i in range(2, 6):
        assert store.vouch(b["id"], "plumbing", f"t{i}")
    proof = choose_proof(a, store.counts(a["id"]), "plumbing")
    assert (proof.count, proof.sample, proof.place) == (5, False, a["locality"])
    assert choose_proof(b, store.counts(b["id"]), "plumbing").place == b["name"]
    assert choose_proof(demo, store.counts(DEMO_ID), "salon_men").sample


def test_groq_retries_429_then_success(monkeypatch):
    pauses = []
    monkeypatch.setattr("llm.sleep", pauses.append)
    failure = RateLimitError("private error", response=httpx.Response(429, request=httpx.Request(
        "POST", "https://api.groq.com/openai/v1/chat/completions")), body=None)
    model, calls = fake(failure, '{"type":"out_of_scope"}')
    assert interpret(history("book me a cab"), SERVICES, client=model).type == "out_of_scope"
    assert len(calls) == 2
    assert len(pauses) == 1 and pauses[0] > 0


@pytest.mark.parametrize("timed_out", [False, True])
def test_busy_after_second_groq_failure(monkeypatch, timed_out):
    monkeypatch.setattr("llm.sleep", lambda _: None)
    request = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
    failure = APITimeoutError(request) if timed_out else RateLimitError(
        "private error", response=httpx.Response(429, request=request), body=None)
    model, calls = fake(failure, failure)
    with pytest.raises(AgentError, match="Too many requests right now, please try again in a minute"):
        interpret(history("sink blocked"), SERVICES, client=model)
    assert len(calls) == 2
