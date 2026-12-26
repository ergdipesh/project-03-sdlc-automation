"""LLM abstraction: Anthropic, OpenAI, and an offline MockLLM (heuristic) so the whole pipeline runs without keys."""
import json
import os
import re
from abc import ABC, abstractmethod

from .config import Settings


class LLM(ABC):
    @abstractmethod
    def complete(self, system: str, prompt: str, max_tokens: int = 4000) -> str: ...


class AnthropicLLM(LLM):
    def __init__(self, model: str):
        import anthropic

        self.client, self.model = anthropic.Anthropic(), model

    def complete(self, system, prompt, max_tokens=4000):
        r = self.client.messages.create(model=self.model, max_tokens=max_tokens, system=system,
                                        messages=[{"role": "user", "content": prompt}])
        return "".join(b.text for b in r.content if b.type == "text")


class OpenAILLM(LLM):
    def __init__(self, model: str):
        from openai import OpenAI

        self.client, self.model = OpenAI(), model

    def complete(self, system, prompt, max_tokens=4000):
        r = self.client.chat.completions.create(
            model=self.model, max_tokens=max_tokens,
            messages=[{"role": "system", "content": system}, {"role": "user", "content": prompt}])
        return r.choices[0].message.content or ""


def extract_json(text: str):
    """Robustly pull the first JSON object/array out of an LLM reply (handles ``` fences and chatter)."""
    text = re.sub(r"```(?:json)?", "", text)
    dec = json.JSONDecoder()
    for i, ch in enumerate(text):
        if ch in "{[":
            try:
                return dec.raw_decode(text[i:])[0]
            except json.JSONDecodeError:
                continue
    raise ValueError("No valid JSON found in LLM output")


# ---------------------------------------------------------------- offline mock
_REQ = re.compile(r"\b(shall|must|should|will be able to|can)\b", re.I)
_ROLES = ["customer", "admin", "administrator", "manager", "agent", "user", "tester", "developer"]


class MockLLM(LLM):
    """Deterministic heuristic 'LLM' for demos/tests. Real quality needs a real model."""

    def complete(self, system, prompt, max_tokens=4000):
        task = re.search(r"TASK:\s*(\w+)", prompt).group(1)
        payload = {}
        if "INPUT_JSON:" in prompt:
            payload = json.JSONDecoder().raw_decode(prompt.split("INPUT_JSON:", 1)[1].lstrip())[0]
        fn = {"user_stories": self._stories, "test_cases": self._tests, "refine": self._refine}[task]
        return json.dumps(fn(prompt, payload))

    def _stories(self, prompt, payload):
        ctx = prompt.split("CONTEXT:", 1)[1].split("INPUT_JSON:", 1)[0]
        blocks = re.finditer(r"\[(S\d+)\] \(([^)]*)\)\n(.*?)(?=\n\[S\d+\] \(|\Z)", ctx, re.S)
        limit, stories, seen = payload.get("max_items", 8), [], set()
        for m in blocks:
            label, text = m.group(1), m.group(3)
            for sent in re.split(r"(?<=[.!?])\s+|\n+", text):
                sent = re.sub(r"^(\W*|[A-Z]{2,}-\d+:?\s*)", "", sent.strip())
                if len(sent.split()) < 5 or not _REQ.search(sent) or sent.lower() in seen:
                    continue
                seen.add(sent.lower())
                role = next((r for r in _ROLES if re.search(rf"\b{r}s?\b", sent, re.I)), "user")
                goal = re.sub(r"^(the\s+)?(system|application|platform|portal)\s+(shall|must|should|will)\s+", "",
                              sent, flags=re.I).rstrip(".")
                goal = re.sub(r"^(allow|enable)\s+\w+\s+to\s+", "", goal, flags=re.I)
                stories.append({
                    "title": " ".join(goal.split()[:8]).capitalize(),
                    "as_a": role, "i_want": goal[0].lower() + goal[1:],
                    "so_that": "the business requirement is fulfilled and traceable",
                    "acceptance_criteria": [
                        f"Given a valid {role}, when they {goal[0].lower() + goal[1:]}, then the system completes the action successfully",
                        f"Given invalid or missing input, when the {role} attempts to {goal[0].lower() + goal[1:]}, then a clear error is shown and no data is changed",
                    ],
                    "priority": "Must" if re.search(r"shall|must", sent, re.I) else "Should",
                    "sources": [label],
                })
                if len(stories) >= limit:
                    return {"stories": stories}
        return {"stories": stories}

    @staticmethod
    def _case(story, idx, kind):
        crit = story["acceptance_criteria"][idx]
        return {
            "story_id": story["id"],
            "title": f"{kind}: {story['title']}",
            "type": "Positive" if kind == "Verify" else "Negative",
            "preconditions": f"{story['as_a'].capitalize()} account exists and is authenticated",
            "steps": [f"Set up the scenario: {crit.split(', when')[0]}",
                      f"Perform the action: {crit.split(', when ', 1)[-1].split(', then ', 1)[0]}", "Observe the system response"],
            "expected": crit.split("then ", 1)[-1],
            "covers": [idx], "sources": story.get("sources", []),
        }

    def _tests(self, prompt, payload):
        cases = []
        for s in payload["stories"]:
            for i in range(len(s["acceptance_criteria"])):
                cases.append(self._case(s, i, "Verify" if i == 0 else "Reject"))
        return {"test_cases": cases}

    def _refine(self, prompt, payload):
        stories = {s["id"]: s for s in payload["stories"]}
        added = [self._case(stories[u["story_id"]], u["criterion_index"], "Verify")
                 for u in payload["uncovered"] if u["story_id"] in stories]
        return {"stories": payload["stories"], "added_test_cases": added,
                "notes": [f"Added {len(added)} test case(s) to close coverage gaps."] if added else ["No gaps found."]}


def get_llm(s: Settings) -> LLM:
    p = s.llm_provider.lower()
    if p == "anthropic":
        return AnthropicLLM(s.anthropic_model)
    if p == "openai":
        return OpenAILLM(s.openai_model)
    if p == "mock":
        return MockLLM()
    raise ValueError(f"Unsupported LLM provider: {s.llm_provider!r}. Choose mock, anthropic or openai.")
