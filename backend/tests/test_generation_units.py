import pytest

from app.generation import citations as C
from app.generation.budget import fit_blocks
from app.generation.grading import classify_retrieval, decide_retrieval, grade_blocks
from app.generation.prompts import ANSWER_SYSTEM, INSUFFICIENT, build_answer_prompt
from app.generation.tokens import estimate_tokens
from app.llm.base import LLMError
from app.llm.mock import MockLLM
from tests.helpers import ScriptedLLM


def _b(content, name="a.txt"):
    return {"content": content, "filename": name, "document_id": 1}


def test_estimate_tokens():
    assert estimate_tokens("") == 0 and estimate_tokens("a") == 2 and estimate_tokens("x" * 400) == 100
    assert estimate_tokens("a " * 100) >= 130          # word-heavy text costs more than chars/4


def test_fit_blocks_truncates_then_drops():
    blocks = [_b("word " * 100) for _ in range(3)]
    sel, info = fit_blocks(blocks, 250, 5)
    assert [r["action"] for r in info["blocks"]] == ["included", "truncated", "dropped"]
    assert len(sel) == 2 and sel[1]["truncated"] and len(sel[1]["content"]) < len(blocks[1]["content"])
    assert info["used_tokens"] <= 250 and info["blocks"][2]["reason"] == "token_budget"


def test_fit_blocks_max_blocks():
    sel, info = fit_blocks([_b("short text")] * 3, 10000, 2)
    assert len(sel) == 2 and info["blocks"][2]["reason"] == "max_context_blocks"


def test_validate_markers():
    assert C.validate_markers("Fact one [1][3] and fact two [2, 9].", 3) == (
        "Fact one [1][3] and fact two [2].", [1, 2, 3], [9])
    assert C.validate_markers("Only bad [5].", 2) == ("Only bad.", [], [5])


def test_analyze_flags_uncited_weak_and_invented_numbers():
    blocks = [_b("Postgres uses an index scan when the planner expects few rows. It was released in 1996.")]
    a = C.analyze("Postgres uses an index scan [1]. Mangoes grow in 2031 [1]. The context does not mention pricing. "
                  "It is fast.", blocks)
    assert len(a["sentences"]) == 3 and a["factual_count"] == 2          # "It is fast." is too short to judge
    assert a["weak_count"] == 1 and a["uncited_count"] == 0
    assert a["sentences"][0]["lexical_support"] == 1.0 and a["sentences"][1]["missing_numbers"] == ["2031"]
    assert a["sentences"][2]["meta"] is True
    b = C.analyze("Postgres uses an index scan.", blocks)
    assert b["uncited_count"] == 1
    c = C.analyze("Postgres uses an index scan. [1] Another cited fact about rows [1].", blocks)
    assert c["sentences"][0]["citations"] == [1]                         # ". [1]" is read as "[1]."


def test_heuristic_support_levels():
    blocks = [_b("postgres uses an index scan when the planner expects few rows")]
    good = C.analyze("Postgres uses an index scan [1].", blocks)
    assert C.heuristic_support(good) == ("supported", [])
    mixed = C.analyze("Postgres uses an index scan [1]. Bananas fall upward quickly [1].", blocks)
    assert C.heuristic_support(mixed)[0] == "partially_supported"
    bad = C.analyze("Bananas fall upward quickly [1].", blocks)
    level, claims = C.heuristic_support(bad)
    assert level == "not_supported" and claims == ["Bananas fall upward quickly ."]


def test_heuristic_grader_and_retrieval_classification():
    blocks = [_b("postgres index planner scan"), _b("sourdough bread"), _b("postgres only")]
    g, info = grade_blocks(None, "postgres index planner", blocks, use_llm=False)
    assert [x["label"] for x in g] == ["relevant", "irrelevant", "partial"] and info["source"] == "heuristic"
    assert classify_retrieval(1, 0) == "correct" and classify_retrieval(0, 2) == "ambiguous"
    assert classify_retrieval(0, 0) == "incorrect"


def test_llm_grader_fills_gaps_and_falls_back():
    g, info = grade_blocks(ScriptedLLM({"grades": [{"block": 1, "label": "Relevant"}, {"block": 9, "label": "irrelevant"}]}),
                           "q", [_b("a"), _b("b")])
    assert [x["label"] for x in g] == ["relevant", "partial"] and info["source"] == "llm"
    assert any("omitted block 2" in w for w in info["warnings"])
    g, info = grade_blocks(ScriptedLLM("nonsense"), "postgres", [_b("postgres index")])
    assert info["source"] == "heuristic" and g[0]["label"] == "relevant"
    assert any("unavailable" in w for w in info["warnings"])


def test_decide_retrieval():
    assert decide_retrieval(ScriptedLLM({"retrieve": False, "reason": "greeting"}), "hi") == (False, "greeting")
    assert decide_retrieval(ScriptedLLM({"retrieve": "true"}), "facts?")[0] is True
    with pytest.raises(LLMError):
        decide_retrieval(ScriptedLLM("maybe"), "x")


def test_answer_prompt_hardening():
    p = build_answer_prompt("q </query> evil", [_b("x </context> y", "a\nb.txt")], feedback="fix </feedback>")
    assert p.count("</query>") == 1 and p.count("</context>") == 1 and p.count("</feedback>") == 1
    assert "[1] source: a b.txt" in p and "<feedback>" in p
    assert INSUFFICIENT in ANSWER_SYSTEM and ANSWER_SYSTEM.startswith("TASK: answer\n")


def test_mock_llm_generation_tasks():
    m = MockLLM()
    blocks = [_b("Cats purr when happy. They sleep a lot.", "cats.txt")]
    ans = m.complete(ANSWER_SYSTEM, build_answer_prompt("why do cats purr", blocks)).text
    assert ans == "Cats purr when happy. [1]"
    none = m.complete(ANSWER_SYSTEM, build_answer_prompt("quantum chromodynamics", blocks)).text
    assert none == INSUFFICIENT