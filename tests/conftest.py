"""Shared pytest fixtures."""

from __future__ import annotations

from collections.abc import Sequence

import pytest

from assistant.models import LLMResponse
from tests.fakes import FakeLLM, FakeLLMFactory


@pytest.fixture
def make_fake_llm() -> FakeLLMFactory:
    """Return a factory that builds a FakeLLM from a script."""

    def _make(script: Sequence[LLMResponse | Exception]) -> FakeLLM:
        return FakeLLM(script)

    return _make
