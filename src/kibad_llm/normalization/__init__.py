"""Scientific-name normalization helpers.

Modules:
    gbif: Resolve scientific names against the GBIF Species Match API.
    cli: Normalize names in JSON Lines files from the command line.
    types: Shared normalization results and CLI method definitions.
"""

from .gbif import normalize_spezies, normalize_spezies_batch

__all__ = [
    "normalize_spezies",
    "normalize_spezies_batch",
]
