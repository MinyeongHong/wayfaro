"""Dataset contracts and source validation, independent of provider execution."""
import json
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

FIXTURES = Path(__file__).parent / 'fixtures'


class Contract(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True, hide_input_in_errors=True)


class Document(Contract):
    text: str | None = None
    path: str | None = None

    @model_validator(mode='after')
    def one_source(self):
        if (self.text is None) == (self.path is None):
            raise ValueError('Exactly one document source is required')
        return self


class Expected(Contract):
    id: str
    requirement: str
    expected_status: Literal['MATCHED', 'UNVERIFIED']
    importance: Literal['REQUIRED', 'PREFERRED', 'UNSPECIFIED'] | None = None
    jd_quotes: list[str] = Field(min_length=1)
    primary_quotes: list[str] = []
    weak_quotes: list[str] = []
    related_quotes: list[str] = []
    expect_empty: bool = False
    notes: list[str] = []


class ExpectedResponsibility(Contract):
    id: str
    text: str
    jd_quotes: list[str] = Field(min_length=1)


class Case(Contract):
    id: str = Field(pattern=r'^[A-Za-z0-9_-]+$')
    category: str
    cv: str
    jd: str
    expected: list[Expected] = []
    responsibilities: list[ExpectedResponsibility] | None = None
    expected_path: str | None = None
    anchors: dict[str, list[str]] = {}
    scope: str = 'Declared expected requirements; other extracted items require review.'


class Group(Contract):
    documents: dict[str, Document]
    cases: list[Case]


class Dataset(Group):
    dataset_version: str
    synthetic_only: Literal[True]
    includes: list[str] = []


def fixture_file(root, name):
    path = (root / name).resolve()
    if not path.is_relative_to(root.resolve()) or not path.is_file():
        raise ValueError('Invalid fixture reference')
    return path


def document_text(document, root):
    return document.text if document.text is not None else fixture_file(root, document.path).read_bytes().decode("utf-8")


def unique_span(original, quote):
    start = original.find(quote)
    if not quote or start < 0 or original.find(quote, start + 1) >= 0:
        raise ValueError('Anchor must occur exactly once in its source')
    return start, start + len(quote)


def load_dataset(root=FIXTURES):
    root = Path(root)
    dataset = Dataset.model_validate_json((root / 'dataset.json').read_text())
    for name in dataset.includes:
        group = Group.model_validate_json(fixture_file(root, name).read_text())
        if dataset.documents.keys() & group.documents.keys():
            raise ValueError('Duplicate document ID')
        dataset.documents.update(group.documents)
        dataset.cases.extend(group.cases)
    ids = [case.id for case in dataset.cases]
    if len(ids) != len(set(ids)):
        raise ValueError('Duplicate case ID')
    for case in dataset.cases:
        if case.cv not in dataset.documents or case.jd not in dataset.documents:
            raise ValueError('Unknown document reference')
        if case.expected_path:
            if case.expected:
                raise ValueError('Conflicting expectation sources')
            entries = json.loads(fixture_file(root, case.expected_path).read_text())
            case.expected = [Expected(**{**entry, 'importance': entry['importance'].upper(),
                'jd_quotes': case.anchors.get(entry['id'], [])}) for entry in entries]
            if set(case.anchors) != {item.id for item in case.expected}:
                raise ValueError('Expectation anchors must match declared IDs')
        if (not case.expected and case.responsibilities is None) or len({item.id for item in case.expected}) != len(case.expected):
            raise ValueError('Empty or duplicate expected requirement')
        cv = document_text(dataset.documents[case.cv], root)
        jd = document_text(dataset.documents[case.jd], root)
        for text in (cv, jd):
            if not 30 <= len(text) <= 40000 or '\x00' in text:
                raise ValueError('Invalid evaluation document length')
        if case.responsibilities is not None:
            if len({item.id for item in case.responsibilities}) != len(case.responsibilities):
                raise ValueError('Duplicate expected responsibility')
            for item in case.responsibilities:
                for quote in item.jd_quotes:
                    unique_span(jd, quote)
        for item in case.expected:
            for quote in item.jd_quotes:
                unique_span(jd, quote)
            for quote in item.primary_quotes + item.weak_quotes + item.related_quotes:
                unique_span(cv, quote)
    return dataset
