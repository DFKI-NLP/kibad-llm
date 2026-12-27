"""Extractors for structured information extraction from text using LLMs.

Modules:
    base: The [`Extractor`][kibad_llm.extractors.base.Extractor] interface,
        [`ExtractionResult`][kibad_llm.extractors.base.ExtractionResult] for document predictions
        and [`CompositeExtractor`][kibad_llm.extractors.base.CompositeExtractor] for aggregation.
    simple: [`SimpleExtractor`][kibad_llm.extractors.simple.SimpleExtractor] for a single call.
    aggregation_utils: Aggregation functions for combining structured outputs across
        multiple extractions.
    chunking: [`ChunkingExtractor`][kibad_llm.extractors.chunking.ChunkingExtractor] for
        running extraction over document chunks.
    chunking_utils: Tokenization and chunk-iteration utilities used by
        [`ChunkingExtractor`][kibad_llm.extractors.chunking.ChunkingExtractor].
    conditional: [`ConditionalUnionExtractor`][kibad_llm.extractors.conditional.ConditionalUnionExtractor]
        for multi-pass extraction with chat history.
    repeat: [`RepeatingExtractor`][kibad_llm.extractors.repeat.RepeatingExtractor] for
        repeated extraction with majority-vote aggregation.
    union: [`UnionExtractor`][kibad_llm.extractors.union.UnionExtractor] for multi-pass
        extraction with per-pass parameter overrides.
    multi_pass: [`MultiPassExtractorWithChunking`][kibad_llm.extractors.multi_pass.MultiPassExtractorWithChunking]
        for multi-pass extraction with per-pass parameter overrides on document chunking.
"""

from .chunking import ChunkingExtractor
from .conditional import ConditionalUnionExtractor
from .multi_pass import MultiPassExtractorWithChunking
from .repeat import RepeatingExtractor
from .simple import SimpleExtractor
from .union import UnionExtractor

__all__ = [
    "ChunkingExtractor",
    "ConditionalUnionExtractor",
    "MultiPassExtractorWithChunking",
    "RepeatingExtractor",
    "SimpleExtractor",
    "UnionExtractor",
]
