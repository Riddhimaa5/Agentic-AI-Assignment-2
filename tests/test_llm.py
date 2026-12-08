"""LLM client + JSON extraction + the 'LLM may only reword, never invent' guarantee."""
from helpers import KB, passages_for, run_tests

import src.llm as llm_mod
from src.a2a_specialist.core import analyze
from src.llm import LLMClient, LLMError, extract_json


def test_extract_json_handles_fences_and_chatter():
    assert extract_json('Sure!\n```json\n{"approved": false, "issues": ["bad {x}"]}\n```\nthanks') == \
        {"approved": False, "issues": ["bad {x}"]}


def test_extract_json_errors():
    for bad in ("no json here", '{"unterminated": '):
        try:
            extract_json(bad)
            assert False
        except ValueError:
            pass


class _Resp:
    def __init__(self, code, data): self.status_code, self._d, self.text = code, data, str(data)
    def json(self): return self._d


def test_gemini_request_shape_and_parsing(monkeypatch=None):
    seen = {}
    def fake_post(url, json=None, headers=None, timeout=None):
        seen.update(url=url, body=json, headers=headers)
        return _Resp(200, {"candidates": [{"content": {"parts": [{"text": "hello"}]}}]})
    orig, llm_mod.requests.post = llm_mod.requests.post, fake_post
    try:
        out = LLMClient("gemini", "gemini-x", "KEY").generate("sys", "prompt")
    finally:
        llm_mod.requests.post = orig
    assert out == "hello" and seen["url"].endswith("/models/gemini-x:generateContent")
    assert seen["headers"]["x-goog-api-key"] == "KEY"
    assert seen["body"]["systemInstruction"]["parts"][0]["text"] == "sys"


def test_missing_key_is_a_clear_error():
    try:
        LLMClient("gemini", "m", "").generate("s", "p")
        assert False
    except LLMError as e:
        assert "GEMINI_API_KEY" in str(e)


class _FakeLLM:
    def __init__(self, reply): self.reply = reply
    def generate(self, system, prompt, temperature=0.0): return self.reply


def test_specialist_rejects_llm_output_with_invented_number():
    q = "How much is the revaluation fee?"
    _, ps = passages_for(q)
    bad = _FakeLLM(f"The revaluation fee is Rs. 1200. {ps[0]['citation']}")
    sp = analyze(q, ps, KB, llm=bad)
    assert sp["mode"] == "rules-only" and "1200" not in sp["ruling"] and "Rs. 800" in sp["ruling"]


def test_specialist_accepts_clean_llm_wording():
    q = "How much is the revaluation fee?"
    _, ps = passages_for(q)
    good = _FakeLLM(f"Revaluation costs Rs. 800 per paper, with no refund if marks stay the same. {ps[0]['citation']}")
    sp = analyze(q, ps, KB, llm=good)
    assert sp["mode"] == "llm-gated" and sp["ruling"].startswith("Revaluation costs")


def test_specialist_survives_llm_outage():
    class Down:
        def generate(self, *a, **k): raise LLMError("down")
    q = "What is the library fine per day?"
    _, ps = passages_for(q)
    assert analyze(q, ps, KB, llm=Down())["mode"] == "rules-only"


if __name__ == "__main__":
    run_tests(globals())
