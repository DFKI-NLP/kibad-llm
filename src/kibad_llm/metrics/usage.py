"""Collect numeric backend usage and reporting coverage from saved predictions."""

from collections import Counter, defaultdict
from collections.abc import Hashable
from typing import Any

from kibad_llm.metric import Metric
from kibad_llm.utils.dictionary import flatten_dict


def _path_to_json_pointer(path: tuple[str | int | float, ...]) -> str:
    """Encode each path segment as a slash-prefixed RFC 6901 reference token."""
    return "".join("/" + str(key).replace("~", "~0").replace("/", "~1") for key in path)


class UsageCollector(Metric):
    """Sum backend-reported usage by JSON Pointer and count reports for each counter."""

    def __init__(self) -> None:
        """Initialize an empty usage collector."""
        self.reset()

    def reset(self) -> None:
        """Clear the totals and request counts."""
        self._totals: defaultdict[str, int | float] = defaultdict(int)
        self._requests_per_field: Counter[str] = Counter()
        self._requests = 0
        self._requests_with_usage = 0

    def _update(
        self, prediction: dict[str, Any], reference: Any, record_id: Hashable | None = None
    ) -> None:
        """Include the usage saved for each request in a prediction row.

        Args:
            prediction: The full saved prediction, including its backend metadata.
            reference: Unused reference value accepted for metric interface compatibility.
            record_id: Optional identifier for the prediction row.

        Raises:
            ValueError: The prediction contains neither supported metadata key.
        """
        if "backend_metadata_list" in prediction:
            metadata_entries = prediction["backend_metadata_list"]
        elif "backend_metadata" in prediction:
            metadata_entries = [prediction["backend_metadata"]]
        else:
            raise ValueError(
                f"No backend metadata keys found in prediction for record id={record_id}. "
                "Expected 'backend_metadata' or 'backend_metadata_list'."
            )

        self._requests += len(metadata_entries)
        for metadata in metadata_entries:
            usage = None if metadata is None else metadata.get("usage")
            if usage is None:
                continue

            has_usage = False
            for path, value in flatten_dict(usage, pad_keys=False).items():
                if isinstance(value, (int, float)) and not isinstance(value, bool):
                    pointer = _path_to_json_pointer(path)
                    self._totals[pointer] += value
                    self._requests_per_field[pointer] += 1
                    has_usage = True

            self._requests_with_usage += has_usage

    def _compute(self) -> dict[str, Any]:
        """Return run-level totals and coverage for the saved requests.

        Returns:
            Numeric totals by JSON Pointer relative to `usage`, the total request count,
            the number of requests reporting any numeric counter, and counts by counter.
        """
        return {
            "totals": dict(self._totals),
            "coverage": {
                "requests": self._requests,
                "requests_with_usage": self._requests_with_usage,
                "requests_per_field": dict(self._requests_per_field),
            },
        }
