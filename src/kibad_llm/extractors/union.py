"""[`UnionExtractor`][.UnionExtractor] for multi-pass extraction with per-pass parameter overrides.

Classes:
    UnionExtractor: Runs extraction once per override set on the same text and aggregates
        the results.
"""

from typing import Any

from .aggregation_utils import Aggregator
from .base import CompositeExtractor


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
        """Configure the shared extractor and normalize pass names."""
        if len(overrides) < 1:
            raise ValueError("overrides must contain at least one set of parameters")
        if isinstance(overrides, list):
            overrides = {str(i): override for i, override in enumerate(overrides)}
        super().__init__(aggregator, return_as_list, **kwargs)
        self.overrides = overrides

    def __call__(self, text: str, text_id: str, *offsets: Any, **kwargs: Any) -> dict[str, Any]:
        """Run each pass with its overrides taking precedence over the call settings."""
        results = [
            self.extractor(text, text_id, *offsets, **(kwargs | override))
            for override in self.overrides.values()
        ]
        return self._aggregate(results)
