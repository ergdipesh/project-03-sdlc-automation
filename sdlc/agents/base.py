import json

from ..llm import LLM, extract_json
from ..memory import LongTermMemory, ShortTermMemory

SYSTEM = (
    "You are a senior business analyst / QA lead in an enterprise software team. "
    "Ground EVERYTHING in the provided CONTEXT; never invent requirements. "
    "Cite sources by their labels (e.g. S1). Reply with ONLY valid JSON, no commentary."
)


class BaseAgent:
    name = "agent"

    def __init__(self, llm: LLM, short: ShortTermMemory, long: LongTermMemory):
        self.llm, self.short, self.long = llm, short, long

    def _ask(self, task: str, instructions: str, context: str, payload: dict, recall_query: str = "") -> dict:
        conventions = self.long.recall(recall_query or instructions, k=3)
        prompt = (
            f"TASK: {task}\n{instructions}\n\n"
            f"TEAM CONVENTIONS / PAST FEEDBACK:\n{chr(10).join('- ' + c for c in conventions) or '(none)'}\n\n"
            f"RECENT AGENT ACTIVITY:\n{self.short.render() or '(none)'}\n\n"
            f"CONTEXT:\n{context or '(none)'}\n\n"
            f"INPUT_JSON:\n{json.dumps(payload)}"
        )
        last_err = None
        for _ in range(2):  # one retry on malformed JSON
            raw = self.llm.complete(SYSTEM, prompt)
            try:
                data = extract_json(raw)
                self.short.add(self.name, f"{task} -> ok")
                return data
            except ValueError as e:
                last_err = e
                prompt += "\n\nYour previous reply was not valid JSON. Reply with JSON only."
        raise RuntimeError(f"{self.name}: could not get valid JSON ({last_err})")
