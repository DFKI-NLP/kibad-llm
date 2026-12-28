"""Types shared by normalization providers and the JSON Lines CLI.

Classes:
    NormalizationResult: The output and normalization status for one input.

Attributes:
    Normalizer: A callable that normalizes one input string.
"""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, TypeAlias


@dataclass(frozen=True)
class NormalizationResult:
    """Keep the output independent of whether the input counts toward coverage.

    Attributes:
        value: Fields to write for this input, or `None` if there is no output.
        is_normalized: Whether the provider successfully normalized the input.
            A fallback can have a value while this is `False`.
    """

    value: dict[str, Any] | None
    is_normalized: bool


Normalizer: TypeAlias = Callable[[str], NormalizationResult]
