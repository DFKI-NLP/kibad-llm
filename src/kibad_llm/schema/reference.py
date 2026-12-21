"""Stored Faktencheck annotations, using the same controlled vocabularies as extraction.

Use `model_validate_json(line)` on either reference model to check one JSONL record.
The stored keys are also the default names in `model_json_schema()`.
"""

from typing import Literal

from pydantic import BaseModel, Field, NonNegativeInt, field_validator

from kibad_llm.schema import types


class _ReferenceModel(BaseModel, extra="forbid", strict=True):
    """Check stored JSON values without coercion or unrecognized columns."""


class ReferencePaper(_ReferenceModel):
    """A reference record identifies one paper by its nonblank Zotero key."""

    zotitem_ptr_id: str = Field(pattern=r"\S")


class TaxonGroup(_ReferenceModel):
    """The corrected core set identifies taxa only by their species group."""

    species_group: types.SpeciesGroupEnum


class CoreEcosystem(_ReferenceModel):
    """A core ecosystem always has a category and can lack a specific term."""

    category: types.EcosystemTypeCategoryEnum
    term: types.EcosystemTypeTermEnum | None


class FaktencheckCoreReference(ReferencePaper):
    """Corrected development labels. An empty list means no labels apply."""

    biodiversity_level: list[types.BiodiversityLevelEnum]
    ecosystem_type: list[CoreEcosystem] = Field(json_schema_extra={"uniqueItems": True})
    habitat: list[types.HabitatEnum]
    taxa: list[TaxonGroup]

    @field_validator("ecosystem_type")
    @classmethod
    def unique_ecosystems(cls, entries: list[CoreEcosystem]) -> list[CoreEcosystem]:
        """Reject a repeated category and term within a paper."""
        if len({(entry.category, entry.term) for entry in entries}) != len(entries):
            raise ValueError("duplicate ecosystem entry")
        return entries


class ExportTaxon(TaxonGroup):
    """Database taxon with optional metadata from scientific-name normalization."""

    collective_term: bool
    german_name: str
    scientific_name: str | None
    gbif_normalized: dict[str, object] | None = None


class ExportSoil(_ReferenceModel):
    """The questionnaire permits new soil names and fixes the depth vocabulary."""

    name: str
    depth: types.SoilDepthEnum


class ExportLocation(_ReferenceModel):
    """A missing federal state is exported as null."""

    country: str
    federal_state: types.LocationFederalStateEnum | None
    name: str


class ConservationArea(_ReferenceModel):
    """A named conservation area with an optional description."""

    name: str
    description: str | None
    success: types.SuccessEnum


class Measure(_ReferenceModel):
    """Management and impulse measures share the same database columns."""

    description: str
    success: types.SuccessEnum


class DirectDriver(_ReferenceModel):
    """Direct driver with a required, nullable details column."""

    category: types.DirectDriverEnum
    details: str | None


class IndirectDriver(_ReferenceModel):
    """Indirect driver with a required, nullable details column."""

    category: types.IndirectDriverEnum
    details: str | None


class ExportEcosystem(_ReferenceModel):
    """The database joins each ecosystem to a specific term."""

    category: types.EcosystemTypeCategoryEnum
    term: types.EcosystemTypeTermEnum
    description: str | None


class EcosystemService(_ReferenceModel):
    """The database joins each ecosystem service to a specific term."""

    category: types.EcosystemServiceCategoryEnum
    term: types.EcosystemServiceTermEnum
    details: str | None


class FaktencheckReference(ReferencePaper):
    """Complete database export. Queries returning no rows produce null columns."""

    status: Literal["abgeschlossen"]
    bibtex_author: str
    bibtex_title: str
    bibtex_type: str
    bibtex_year: str

    spatial_extent: types.SpatialExtentEnum | None
    spatial_measurements: int | None
    spatial_resolution: types.SpatialResolutionEnum | None
    temporal_extent: int | None
    temporal_extent_unit: types.TemporalExtentUnit | None
    temporal_measurements: int | None
    temporal_resolution: types.TemporalResolutionEnum | None
    start_year: NonNegativeInt | None
    end_year: NonNegativeInt | None
    project: str | None
    transformation_potential: types.TransformationPotentialEnum | None

    biodiversity_level: list[types.BiodiversityLevelEnum] | None
    biodiversity_variable: list[str] | None
    climate: list[types.ClimateEnum] | None
    conservation_area: list[ConservationArea] | None
    direct_driver: list[DirectDriver] | None
    ecosystem_service: list[EcosystemService] | None
    ecosystem_type: list[ExportEcosystem] | None
    habitat: list[types.HabitatEnum] | None
    impulse_measure: list[Measure] | None
    indirect_driver: list[IndirectDriver] | None
    landuse: list[types.LanduseEnum] | None
    location: list[ExportLocation] | None
    management_measure: list[Measure] | None
    measure: list[Literal["Impulsmaßnahme", "Managementmaßnahme", "Schutzgebietsmaßnahme"]] | None
    method: list[types.MethodEnum] | None
    natural_region: list[types.NaturalRegionEnum] | None
    soil: list[ExportSoil] | None
    study_type: list[types.StudyTypeEnum] | None
    taxa: list[ExportTaxon] | None
