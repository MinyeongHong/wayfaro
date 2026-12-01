"""Deterministic, request-local source units. Never infer employment ownership."""
from dataclasses import dataclass
import re

from .llm import MatchError
from .schemas import Evidence

MAX_UNIT_CHARACTERS = 1200
MAX_DOCUMENT_CHARACTERS = 40000


@dataclass(frozen=True, repr=False)
class EvidenceUnit:
    id: str
    block_id: str
    start: int
    end: int
    quote: str

    def for_llm(self):
        # Positions stay local. The model selects IDs, never generates quotations.
        return {"id": self.id, "block_id": self.block_id, "text": self.quote}


def build_units(original, source):
    if source not in ("cv", "jd"):
        raise ValueError("Unsupported evidence source")
    if len(original) > MAX_DOCUMENT_CHARACTERS:
        raise MatchError("EVIDENCE_INPUT_TOO_LARGE")
    units = []
    cursor = 0
    block = 0
    new_block = True
    for line in original.splitlines(keepends=True):
        end = cursor + len(line)
        if not line.strip():
            new_block = True
            cursor = end
            continue
        if new_block or re.match(r"^\s*(?:[-*•▪◦]|\d+[.)])\s+", line):
            block += 1
        new_block = False
        start = cursor
        while start < end:
            stop = min(start + MAX_UNIT_CHARACTERS, end)
            if stop < end:
                # Prefer a nearby whitespace boundary; never discard either side.
                boundaries = list(re.finditer(r"\s+", original[start + MAX_UNIT_CHARACTERS // 2:stop]))
                if boundaries:
                    stop = start + MAX_UNIT_CHARACTERS // 2 + boundaries[-1].end()
            quote = original[start:stop]
            if quote.strip():
                units.append(EvidenceUnit(f"{source}_{len(units) + 1:04d}",
                    f"{source}_block_{block:04d}", start, stop, quote))
            start = stop
        cursor = end
    # Coverage and exact ranges are defensive invariants, not model judgments.
    position = 0
    for unit in units:
        if (unit.start < position or original[position:unit.start].strip()
                or original[unit.start:unit.end] != unit.quote):
            raise MatchError("EVIDENCE_RANGE_MISMATCH")
        position = unit.end
    if original[position:].strip():
        raise MatchError("EVIDENCE_RANGE_MISMATCH")
    return units


def resolve_ids(ids, units, original, source, *, minimum=0, maximum=8):
    if not minimum <= len(ids) <= maximum:
        raise MatchError("EVIDENCE_COUNT_INVALID", retryable=True)
    available = {unit.id: unit for unit in units}
    selected = set()
    evidence = []
    for identifier in ids:
        if not identifier.startswith(source + "_"):
            raise MatchError("EVIDENCE_WRONG_SOURCE", retryable=True)
        if identifier in selected:
            raise MatchError("EVIDENCE_DUPLICATE_ID", retryable=True)
        selected.add(identifier)
        unit = available.get(identifier)
        if unit is None:
            raise MatchError("EVIDENCE_UNKNOWN_ID", retryable=True)
        if not (0 <= unit.start < unit.end <= len(original)) or original[unit.start:unit.end] != unit.quote:
            raise MatchError("EVIDENCE_RANGE_MISMATCH")
        evidence.append(Evidence(start=unit.start, end=unit.end, quote=original[unit.start:unit.end]))
    return evidence
