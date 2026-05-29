from __future__ import annotations

import json
from pathlib import Path

import pytest


@pytest.fixture
def fixture_path() -> Path:
    return Path(__file__).parent / "fixtures"


@pytest.fixture
def load_text(fixture_path: Path):
    def _load(*parts: str) -> str:
        return (fixture_path.joinpath(*parts)).read_text(encoding="utf-8")

    return _load


@pytest.fixture
def load_json(fixture_path: Path):
    def _load(*parts: str):
        return json.loads((fixture_path.joinpath(*parts)).read_text(encoding="utf-8"))

    return _load
