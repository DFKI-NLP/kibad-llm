"""[`RepeatingExtractor`][.RepeatingExtractor] for repeated extraction with aggregation.

Classes:
    RepeatingExtractor: Runs extraction `n` times on the same text and aggregates the results.
"""

from typing import Any

from .aggregation_utils import Aggregator
from .base import CompositeExtractor, ExtractionResult


class RepeatingExtractor(CompositeExtractor):
    """Run the same extraction `n` times and aggregate the structured outputs.

    Attributes:
        n: Number of repetitions.
    """

    def __init__(
        self,
        aggregator: Aggregator,
        n: int = 3,
        return_as_list: list[str] | None = None,
        **kwargs,
    ):
        """Set the number of repetitions and the extraction defaults."""
        if n < 1:
            raise ValueError("n must be at least 1")
        super().__init__(aggregator, return_as_list, **kwargs)
        self.n = n

    def __call__(self, text: str, text_id: str, *offsets: Any, **kwargs: Any) -> ExtractionResult:
        """Aggregate independent repetitions with the same document and call settings."""
        results = []
        for _ in range(self.n):
            current_result = self._extract_once(text, text_id, *offsets, **kwargs)
            results.append(current_result)
        return self._aggregate(results)
