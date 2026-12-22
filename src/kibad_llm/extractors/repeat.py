"""[`RepeatingExtractor`][.RepeatingExtractor] for repeated extraction with aggregation.

Classes:
    RepeatingExtractor: Runs extraction `n` times on the same text and aggregates the results.
    RepeatingExtractorWithChunking: Runs chunked extraction `n` times and aggregates the results.

Functions:
    get_repeat_request_parameters: Build the request parameters of a single repetition.
"""

from typing import Any

from .aggregation_utils import Aggregator
from .base import extract_from_text_lenient
from .multi_pass import MultiPassExtractorWithChunking


def get_repeat_request_parameters(
    request_parameters: dict[str, Any] | None, seed: int | None, index: int
) -> dict[str, Any] | None:
    """Build the request parameters of a single repetition.

    Args:
        request_parameters: Request parameters shared by all repetitions.
        seed: Seed of the first repetition. None leaves the request parameters unchanged.
        index: Zero-based index of the repetition.

    Returns:
        The shared parameters with `seed` set to `seed + index`, or unchanged if `seed` is None.
    """
    if seed is None:
        return request_parameters
    return {**(request_parameters or {}), "seed": seed + index}


class RepeatingExtractor:
    """Extractor that repeats extraction multiple times and aggregates results per key.

    This extractor calls the base extraction function multiple times (n times) on the same
    input text and aggregates the structured outputs.

    Attributes:
        aggregator: Aggregator function to use for aggregating results
        n: Number of repetitions (default: 3)
        return_as_list: List of field names to return as lists of all extracted values
            (default: None)
        seed: Seed of the first repetition, each further one adds 1 (default: None, i.e. no seed
            is requested). Needed for backends that are configured with a fixed seed per request,
            since these answer every repetition alike. Not supported by the Codex backend.
        default_kwargs: Additional keyword arguments passed to the base extraction function.
    """

    def __init__(
        self,
        aggregator: Aggregator,
        n: int = 3,
        return_as_list: list[str] | None = None,
        seed: int | None = None,
        **kwargs,
    ):
        if n < 1:
            raise ValueError("n must be at least 1")
        self.n = n
        self.aggregator = aggregator
        self.return_as_list = return_as_list or []
        self.seed = seed
        self.default_kwargs = kwargs

    def __call__(self, *args, **kwargs) -> dict[str, Any]:
        """Process singular text in multiple passes without chat history.

        Args:
            *args (Any): Are forwarded unchanged:
                [`extract_from_text_lenient`][kibad_llm.extractors.base.extract_from_text_lenient]

        Keyword Args:
            * (Any): Refer to [`extract_from_text_lenient`][kibad_llm.extractors.base.extract_from_text_lenient]

        Returns:
            Dict with the key `structured` that holds the aggregated structured outputs.
            Additionally there can be lists for fields at the keys `"{field}_list"`.
        """
        combined_kwargs = {**self.default_kwargs, **kwargs}
        results = []
        for i in range(self.n):
            current_kwargs = combined_kwargs
            if self.seed is not None:
                current_kwargs = {
                    **combined_kwargs,
                    "request_parameters": get_repeat_request_parameters(
                        combined_kwargs.get("request_parameters"), seed=self.seed, index=i
                    ),
                }
            current_result = extract_from_text_lenient(*args, **current_kwargs)
            results.append(current_result)

        structured_outputs = [v.get("structured", None) for v in results]
        aggregated_structured = self.aggregator(structured_outputs)
        result: dict[str, Any] = {
            "structured": aggregated_structured,
        }
        for field in self.return_as_list:
            result[f"{field}_list"] = [v.get(field, None) for v in results]

        return result


class RepeatingExtractorWithChunking(MultiPassExtractorWithChunking):
    """Extractor that repeats chunked extraction multiple times and aggregates results per key.

    Each repetition processes the chunks of the text and combines their results with
    `chunking_aggregator`. The combined results of all repetitions are then aggregated with
    `aggregator`, e.g. by majority vote.

    See [`MultiPassExtractorWithChunking`][kibad_llm.extractors.multi_pass.MultiPassExtractorWithChunking]
    for the remaining parameters and the order of the `"{field}_list"` entries (one repetition
    corresponds to one pass).

    Attributes:
        n: Number of repetitions.
        seed: Seed of the first repetition, each further one adds 1, or None to request no seed.
    """

    def __init__(
        self,
        aggregator: Aggregator,
        chunking_aggregator: Aggregator,
        n: int = 3,
        seed: int | None = None,
        request_parameters: dict[str, Any] | None = None,
        **kwargs,
    ):
        """Create one pass per repetition.

        Args:
            aggregator: Aggregator function to use across repetitions.
            chunking_aggregator: Aggregator function to use across the chunks of one repetition.
            n: Number of repetitions.
            seed: Seed of the first repetition, each further one adds 1. Needed for backends that
                are configured with a fixed seed per request, since these answer every repetition
                alike. Use None for backends without seed support, such as Codex.
            request_parameters: Request parameters shared by all repetitions.

        Keyword Args:
            **kwargs (Any): Forwarded to
                [`MultiPassExtractorWithChunking`][kibad_llm.extractors.multi_pass.MultiPassExtractorWithChunking].

        Raises:
            ValueError: If `n` is smaller than 1.
        """
        if n < 1:
            raise ValueError("n must be at least 1")
        self.n = n
        self.seed = seed
        super().__init__(
            overrides={
                f"repeat_{i}": {
                    "request_parameters": get_repeat_request_parameters(
                        request_parameters, seed=seed, index=i
                    )
                }
                for i in range(n)
            },
            aggregator=aggregator,
            chunking_aggregator=chunking_aggregator,
            **kwargs,
        )
