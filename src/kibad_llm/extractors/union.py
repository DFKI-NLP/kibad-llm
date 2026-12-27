"""[`UnionExtractor`][.UnionExtractor] for multi-pass extraction with per-pass parameter overrides.

Classes:
    UnionExtractor: Runs extraction once per override set on the same text and aggregates
        the results.
"""

from typing import Any

from .aggregation_utils import Aggregator
from .base import CompositeExtractor


def _normalize_overrides(overrides: list[dict] | dict[str, dict]) -> dict[str, dict]:
    """Keep pass names or use the position of each unnamed pass."""
    if not overrides:
        raise ValueError("overrides must contain at least one set of parameters")
    if isinstance(overrides, list):
        return {str(i): override for i, override in enumerate(overrides)}
    return overrides


class UnionExtractor(CompositeExtractor):
    """Run one extraction per override set and aggregate the structured outputs.

    Attributes:
        overrides: Settings for each pass, keyed by pass name or list index.
    """

    def __init__(
        self,
        overrides: list[dict] | dict[str, dict],
        aggregator: Aggregator,
        return_as_list: list[str] | None = None,
        **kwargs,
    ):
        """Configure extraction defaults and normalize pass names."""
        super().__init__(aggregator, return_as_list, **kwargs)
        self.overrides = _normalize_overrides(overrides)

    def __call__(self, text: str, text_id: str, *offsets: Any, **kwargs: Any) -> dict[str, Any]:
        """Run each pass with its overrides taking precedence over the call settings."""
        results = []
        for override_params in self.overrides.values():
            current_kwargs = {**kwargs, **override_params}
            current_result = self._extract_once(text, text_id, *offsets, **current_kwargs)
            results.append(current_result)
        return self._aggregate(results)
