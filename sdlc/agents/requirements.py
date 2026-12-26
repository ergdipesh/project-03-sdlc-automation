"""Extract original statements, attach trusted provenance, and report review findings."""
import hashlib
import json
import re
from collections import defaultdict

from ..ingestion.chunking import document_id
from ..models import (AnalysisResponse, Requirement, RequirementFinding, RequirementSource,
                      RequirementsResponse)
from .base import BaseAgent

EXTRACT = (
    "Extract every requirement in this source chunk, not just the query topic. Preserve original wording, "
    "including any FR/NFR/BR/CON reference. Never rewrite, complete, merge, resolve or invent a requirement. "
    "Classify each statement as functional, non_functional, business_rule or constraint. "
    "Both text and evidence must be exact source excerpts; evidence must contain text. Output JSON: "
    '{"requirements":[{"text":"original statement","category":"functional",'
    '"evidence":"verbatim supporting quote"}]}. Return an empty list for non-requirement prose.'
)
ANALYZE = (
    "Review ONLY the original requirements in INPUT_JSON.requirements. Report ambiguous wording, "
    "incomplete details, potential conflicting statements/limits, and duplicates. Do not rewrite, "
    "remove or resolve requirements. Use only supplied requirement ids. Conflicting and duplicate "
    "findings need at least two ids. All findings are suggestions for human review, not verified facts. "
    'Output JSON: {"findings":[{"kind":"ambiguous|incomplete|conflicting|duplicate",'
    '"requirement_ids":["REQ-..."],"description":"specific issue and clarification needed"}]}.'
)


def _digest(prefix, *parts):
    raw = json.dumps(parts, ensure_ascii=False, separators=(",", ":"))
    return prefix + "-" + hashlib.sha256(raw.encode("utf-8")).hexdigest()


def requirement_id(doc_id: str, section: str, text: str) -> str:
    # Independent of query, model order, classification and ingestion revision UUID.
    return _digest("REQ", doc_id, section, " ".join(text.split()))


def requirement_batches(requirements, budget):
    """Bound each model call without dropping any requirement. Metadata stays outside the prompt."""
    batch, used = [], 0
    for req in requirements:
        cost = 2 * len(req.text) + len(req.id) + 400
        if cost > budget:
            raise ValueError(f"Requirement {req.id} exceeds the per-call context budget")
        if batch and used + cost > budget:
            yield batch
            batch, used = [], 0
        batch.append(req)
        used += cost
    if batch:
        yield batch


def requirement_context(requirements):
    labels, lines = {}, []
    for req in requirements:
        source = req.sources[0]
        label = next((key for key, value in labels.items() if value == source.chunk_id), None)
        if label is None:
            label = f"S{len(labels) + 1}"
            labels[label] = source.chunk_id
        lines.append(f"[{label}] ({source.doc} > {source.section}, page {source.page})\n{req.text}")
    return "\n".join(lines), labels


def _body(text):
    text = re.sub(r"^(?:FR|NFR|BR|CON|REQ|C)-[\w-]+[:.]?\s*", "", text, flags=re.I)
    return " ".join(text.casefold().split()).rstrip(".!?")


class RequirementExtractionAgent(BaseAgent):
    name = "RequirementExtractionAgent"

    def run(self, hits):
        requirements, notes = {}, []
        for hit in hits:
            chunk = hit.chunk
            data = self._ask("requirements", EXTRACT, f"[S1]\n{chunk.text}",
                             {"section": chunk.metadata["section"]}, RequirementsResponse)
            for candidate in data.requirements:
                text, quote = " ".join(candidate.text.split()), " ".join(candidate.evidence.split())
                if text not in quote or quote not in chunk.text:
                    notes.append(f"Rejected unsupported requirement excerpt from {chunk.id}.")
                    continue
                meta = chunk.metadata
                doc_id = meta.get("doc_id") or document_id(meta["doc"])
                rid = requirement_id(doc_id, meta["section"], text)
                sources = []
                for evidence_match in re.finditer(re.escape(quote), chunk.text):
                    for text_match in re.finditer(re.escape(text), quote):
                        start = evidence_match.start() + text_match.start()
                        start_word = (meta["word_start"] + len(chunk.text[:start].split())
                                      if "word_start" in meta else None)
                        sources.append(RequirementSource(
                            doc_id=doc_id, doc=meta["doc"], doc_type=meta.get("doc_type", "Other"),
                            section=meta["section"], page=meta.get("page"), chunk_id=chunk.id,
                            evidence=evidence_match.group(), section_index=meta.get("section_index"),
                            start_word=start_word))
                if rid not in requirements:
                    requirements[rid] = Requirement(id=rid, text=text, category=candidate.category, sources=sources)
                else:
                    old = requirements[rid]
                    if old.category != candidate.category:
                        notes.append(f"Classification disagreement for {rid}; retained the first classification for review.")
                    for source in sources:
                        if source not in old.sources:
                            old.sources.append(source)
        return list(requirements.values()), notes

    def analyze(self, requirements: list[Requirement], budget: int):
        findings, notes = {}, ["Findings require human review; original requirement statements are unchanged."]

        def add(kind, ids, description, detector):
            ids = sorted(set(ids))
            key = (kind, tuple(ids))
            if key not in findings:
                findings[key] = RequirementFinding(id=_digest("FIND", kind, ids), kind=kind,
                                                  requirement_ids=ids, description=description, detector=detector)

        groups = defaultdict(list)
        for req in requirements:
            groups[_body(req.text)].append(req.id)
            positions = {(s.doc_id, s.section_index, s.start_word) for s in req.sources
                         if s.start_word is not None and s.section_index is not None}
            if len(positions) > 1:
                add("duplicate", [req.id], "The same original statement occurs at multiple source positions.", "rule")
        for ids in groups.values():
            if len(ids) > 1:
                add("duplicate", ids, "Original statements have identical wording apart from source reference labels.", "rule")

        # Each pair of batches is reviewed together so cross-document/batch conflicts are not skipped.
        batches = list(requirement_batches(requirements, budget // 2))
        for i, left in enumerate(batches):
            for right in batches[i:]:
                batch = left if right is left else left + right
                payload = [{"id": r.id, "text": r.text, "category": r.category} for r in batch]
                context = "\n".join(f"{r.id}: {r.text}" for r in batch)
                data = self._ask("analyze_requirements", ANALYZE, context, {"requirements": payload}, AnalysisResponse)
                allowed = {r.id for r in batch}
                for finding in data.findings:
                    ids = finding.requirement_ids
                    if not set(ids).issubset(allowed) or (finding.kind in ("conflicting", "duplicate") and len(ids) < 2):
                        notes.append("Ignored an analysis finding with unsupported requirement references.")
                        continue
                    add(finding.kind, ids, finding.description, "llm")
        return list(findings.values()), notes
