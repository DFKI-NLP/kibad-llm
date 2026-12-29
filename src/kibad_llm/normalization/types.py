"""Types shared by normalization providers and the JSON Lines CLI.

Classes:
    NormalizationResult: The output and normalization status for one input.
    NormalizationMethod: A provider's command-line options and normalizer factory.

Attributes:
    Normalizer: A callable that normalizes one input string.
"""

import argparse
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, TypeAlias

from pydantic import BaseModel


class NormalizationResult(BaseModel, frozen=True, extra="forbid", strict=True):
    """Persist the provider's output and coverage decision together for one input.

    Attributes:
        value: Fields to write for this input, or `None` if there is no output.
        is_normalized: Whether the provider contributed usable normalized information,
            including partial matches, before output field selection. A fallback that
            only repeats the input does not count.
    """

    value: dict[str, Any] | None
    is_normalized: bool


Normalizer: TypeAlias = Callable[[str], NormalizationResult]


@dataclass(frozen=True)
class NormalizationMethod:
    """Configure a normalization provider for the command-line interface.

    Attributes:
        add_arguments: Add provider-specific options to the subcommand parser.
        create_normalizer: Create a normalizer from the parsed arguments.
        help: Short description shown in the list of subcommands.
        description: Detailed description shown in the subcommand's help.
        prepare_reference_value: Optional provider-specific checks and output selection
            for a saved value. The CLI preserves the stored coverage decision.
    """

    add_arguments: Callable[[argparse.ArgumentParser], None]
    create_normalizer: Callable[[argparse.Namespace], Normalizer]
    help: str
    description: str
    prepare_reference_value: (
        Callable[[argparse.Namespace, str, dict[str, Any] | None], dict[str, Any] | None] | None
    ) = None
