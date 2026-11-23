import json
import re

from app.llm.base import LLMError, LLMResult


class MockLLM:
    """Deterministic TEST DOUBLE. It is not a language model: it applies fixed string rules keyed on the
    'TASK:' header of the prompt so the pipeline, parsing and API can be tested without a model.
    Never use it to judge retrieval or answer quality."""
    name = "mock"
    model = "mock-1"

    def complete(self, system, prompt, *, temperature=0.0, max_tokens=512, json_mode=False) -> LLMResult:
        task = re.search(r"^TASK: (\w+)", system, re.M)
        n = re.search(r"^N: (\d+)", system, re.M)
        q = re.search(r"<query>(.*?)</query>", prompt, re.S)
        c = re.search(r"<context>(.*?)</context>", prompt, re.S)
        a = re.search(r"<answer>(.*?)</answer>", prompt, re.S)
        if not task or not q:
            raise LLMError("mock LLM: prompt has no TASK header or <query>")
        out = self._answer(task.group(1), q.group(1).strip(), int(n.group(1)) if n else 3,
                           c.group(1) if c else "", a.group(1).strip() if a else "")
        text = out if isinstance(out, str) else json.dumps(out)
        return LLMResult(text, self.name, self.model, len((system + prompt).split()), len(text.split()), 0.1)

    @staticmethod
    def _blocks(context: str) -> list[tuple[int, str]]:
        parts = re.split(r"^\[(\d+)\] source: [^\n]*\n", context.strip("\n"), flags=re.M)
        return [(int(parts[i]), parts[i + 1].strip()) for i in range(1, len(parts) - 1, 2)]

    @staticmethod
    def _answer(task: str, q: str, n: int, context: str, answer: str):
        from app.retrieval.tokenizer import tokenize
        if task == "rewrite":
            r = re.sub(r"^((please|hey|um+|can you|could you|tell me|i want to know)[ ,]+)+", "", q, flags=re.I)
            return {"rewritten": r.strip(" ?!.") or q}
        if task == "expand":
            return {"queries": [f"{q} overview", f"{q} explained", f"{q} guide", f"{q} basics"][:n]}
        if task == "multi_query":
            return {"queries": [f"{q} definition", f"{q} examples", f"{q} how it works", f"{q} limitations"][:n]}
        if task == "decompose":
            parts = [p.strip(" ,.?") for p in re.split(r"\s+and\s+|;", q)]
            return {"sub_questions": [p for p in parts if len(p.split()) >= 2][:n] or [q]}
        if task == "step_back":
            return {"step_back": f"Background and general principles related to {q}"}
        if task == "hyde":
            return {"passage": f"{q}. This passage explains {q} in detail and covers its main concepts."}
        if task == "classify":
            from app.query_translation.classifier import classify_heuristic
            label, reason = classify_heuristic(q)
            return {"label": label, "reason": reason}
        if task == "self_query":
            return {"query": q, "filters": {}}
        if task == "sufficiency":
            terms, have = set(tokenize(q)), set(tokenize(context))
            missing = sorted(terms - have)
            cov = 1 - len(missing) / len(terms) if terms else 1.0
            return {"sufficient": cov >= 0.8, "missing": [] if cov >= 0.8 else [" ".join(missing)],
                    "reason": f"lexical coverage {cov:.2f}"}
        if task == "retrieval_decision":
            return {"retrieve": not re.match(r"^(hi|hello|hey|thanks|thank you)\b", q, re.I),
                    "reason": "mock rule: greetings need no lookup"}
        if task == "grade_blocks":
            qt, grades = set(tokenize(q)), []
            for num, text in MockLLM._blocks(context):
                cov = len(qt & set(tokenize(text))) / len(qt) if qt else 0.5
                grades.append({"block": num, "label": "relevant" if cov >= 0.6 else "partial" if cov >= 0.25 else "irrelevant"})
            return {"grades": grades}
        if task == "answer":
            qt, best, best_n = set(tokenize(q)), 0, None
            for num, text in MockLLM._blocks(context):
                overlap = len(qt & set(tokenize(text)))
                if overlap > best:
                    best, best_n, best_text = overlap, num, text
            if best_n is None:
                return "INSUFFICIENT_CONTEXT"
            first_sentence = re.split(r"(?<=[.!?])\s+", best_text)[0]
            return f"{first_sentence} [{best_n}]"        
        if task == "verify_support":
            have, sentences = set(tokenize(context)), []
            for s in re.split(r"(?<=[.!?])\s+", re.sub(r"\[\d+\]", "", answer)):
                terms = set(tokenize(s))
                if len(terms) >= 3:
                    sentences.append((s.strip(), len(terms & have) / len(terms)))
            bad = [s for s, cov in sentences if cov < 0.5]
            level = "supported" if not bad else ("not_supported" if len(bad) == len(sentences) else "partially_supported")
            return {"verdict": level, "unsupported_claims": bad[:5], "reason": "mock lexical check"}
        if task == "direct_answer":
            return "Hello! Ask me something about your documents."
        if task == "judge_faithfulness":   # mock rule: a sentence is "supported" if most of its words are in the context
            have, claims = set(tokenize(context)), []
            for s in re.split(r"(?<=[.!?])\s+", answer):
                terms = set(tokenize(s))
                if len(terms) >= 3:
                    claims.append({"claim": s.strip(), "supported": len(terms & have) / len(terms) >= 0.5})
            return {"claims": claims}
        if task == "judge_relevancy":   # mock rule: share of the question's words that the answer uses
            qt = set(tokenize(q))
            cov = len(qt & set(tokenize(answer))) / len(qt) if qt else 0.0
            return {"score": 1 + round(4 * cov), "reason": f"mock lexical coverage {cov:.2f}"}
        raise LLMError(f"mock LLM: unknown task '{task}'")