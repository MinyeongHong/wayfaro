"""Exact supplied v7 and instruction contracts, not actual LLM semantic evaluation."""
import hashlib

from app.services.matching.pipeline import MATCHING_PROMPT, PROMPT_VERSION


def test_supplied_v7_prompt_is_preserved_verbatim():
    assert PROMPT_VERSION == '7'
    assert hashlib.sha256(MATCHING_PROMPT.encode()).hexdigest() == (
        'a755e37327495b21212e4055c17124a83291dd0a1580a80e49b217aeb8724f3d')


def test_v7_only_changes_extraction_relative_to_v5():
    outside = MATCHING_PROMPT.split('1. EXTRACTION', 1)[0] + MATCHING_PROMPT.split('2. ASSESSMENT', 1)[1]
    assert hashlib.sha256(outside.encode()).hexdigest() == (
        'edbda42dff91264a3b7b1c3d3378e657c7c11fb5427a1191180df7d9e31daf8b')
    positions = [MATCHING_PROMPT.index(h, MATCHING_PROMPT.index('SAFETY AND SOURCE BOUNDARIES'))
                 for h in ['1. EXTRACTION', '2. ASSESSMENT', '3. EVIDENCE SELECTION', 'OUTPUT CHECK']]
    assert positions == sorted(positions)


def test_v7_assessability_is_independent_of_missing_cv_evidence():
    for phrase in ['Extract independently of CV relevance',
                   'one that could in principle be supported by factual CV',
                   'even if this CV contains no such evidence',
                   'unrelated or unsupported assessable requirement',
                   'Section headings are contextual clues, not filters',
                   'Include narrative expectations as well as bullets']:
        assert phrase in MATCHING_PROMPT


def test_v7_preserves_concrete_capabilities_and_excludes_subjective_claims():
    for phrase in ['concrete work activity', 'responsibility or demonstrable capability',
                   'explaining technical trade-offs, coordinating work across teams',
                   'Include specific work environments or experience contexts',
                   'Exclude subjective traits, motivation, enthusiasm, mindset, cultural fit',
                   'even\n  when listed as must-haves', '"excellent communication skills"',
                   '"write clean, efficient and reusable code" without concrete criteria or practices',
                   'retain only the assessable proposition and its applicable conditions',
                   'Do not invent a concrete qualification to replace a subjective statement']:
        assert phrase in MATCHING_PROMPT


def test_v7_keeps_deduplication_work_conditions_and_evidence_rules():
    for phrase in ['Consolidate the same underlying requirement', 'Apply explicit importance',
                   'Do not promote\n  a preferred extension into a required condition',
                   'Do not paraphrase a qualification into a new responsibility',
                   'do not mislabel these logistics as work eligibility',
                   'Prefer specific, attributable work or project descriptions',
                   'Dates alone are insufficient',
                   'Return cv_evidence_ids=[] when no meaningfully related evidence exists',
                   'Payment processing or payment-gateway integration alone does not establish subscription',
                   'LLM API integration does not establish model training or fine-tuning',
                   'General LLM use, a chatbot or an LLM API integration does not by itself establish',
                   'Exact source references establish provenance, not semantic correctness']:
        assert phrase in MATCHING_PROMPT
