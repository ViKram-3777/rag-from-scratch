import json
import re

from app.llm.base import LLMError, LLMResult


class ScriptedLLM:
    """Returns pre-written replies in call order, records every prompt it receives."""
    name, model = "scripted", "scripted-1"

    def __init__(self, *outputs):
        self.outputs, self.calls = list(outputs), []

    def complete(self, system, prompt, *, temperature=0.0, max_tokens=512, json_mode=False):
        self.calls.append({"system": system, "prompt": prompt})
        out = self.outputs.pop(0)
        return LLMResult(out if isinstance(out, str) else json.dumps(out), self.name, self.model, 10, 5, 1.0)


class TaskLLM:
    """Scripted replies keyed by the TASK header, so tests do not depend on call order across tasks.
    A list gives successive replies for that task (the last one repeats). An unscripted task fails like an
    unavailable provider, which exercises the fallbacks."""
    name, model = "task-scripted", "task-1"

    def __init__(self, **scripts):
        self.scripts = {k: (list(v) if isinstance(v, list) else [v]) for k, v in scripts.items()}
        self.calls = []

    def complete(self, system, prompt, *, temperature=0.0, max_tokens=512, json_mode=False):
        task = re.match(r"TASK: (\w+)", system).group(1)
        self.calls.append({"task": task, "system": system, "prompt": prompt,
                           "temperature": temperature, "max_tokens": max_tokens})
        outs = self.scripts.get(task)
        if not outs:
            raise LLMError(f"no scripted reply for task '{task}'")
        out = outs.pop(0) if len(outs) > 1 else outs[0]
        return LLMResult(out if isinstance(out, str) else json.dumps(out), self.name, self.model, 10, 5, 1.0)

    def tasks(self, name):
        return [c for c in self.calls if c["task"] == name]


class DownLLM:
    name, model = "down", "down-1"

    def complete(self, *a, **kw):
        raise LLMError("provider down")