"""[`UnionExtractor`][.UnionExtractor] for multi-pass extraction with per-pass parameter overrides.

Classes:
    UnionExtractor: Runs extraction once per override set on the same text and aggregates
        the results.
"""

from collections.abc import Sequence
from typing import Any

from .aggregation_utils import Aggregator
from .base import (
    CompositeExtractor,
    ExtractionResult,
    PassOverrides,
    normalize_pass_overrides,
)


class UnionExtractor(CompositeExtractor):
    """Run one extraction per override set and aggregate the structured outputs.

    Attributes:
        overrides: Settings for each pass, keyed by pass name or sequence index.
    """

    def __init__(
        self,
        overrides: PassOverrides,
        aggregator: Aggregator,
        return_as_list: Sequence[str] | None = None,
        **kwargs,
    ):
        """Configure extraction defaults and normalize pass names."""
        super().__init__(aggregator, return_as_list, **kwargs)
        self.overrides = normalize_pass_overrides(overrides)

    def __call__(self, text: str, text_id: str, **kwargs: Any) -> ExtractionResult:
        """Run each pass with its overrides taking precedence over the call settings."""
        results = []
        for override_params in self.overrides.values():
            current_kwargs = {**kwargs, **override_params}
            current_result = self._extract_once(text, text_id, **current_kwargs)
            results.append(current_result)
        return self._aggregate(results)
