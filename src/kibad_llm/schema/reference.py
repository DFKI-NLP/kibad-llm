"""Pydantic models for Faktencheck reference data.

Both formats require every annotation field. Multi-valued fields accept a list
or `null`. The evaluator treats `null` and `[]` as the same empty set of labels.

Classes:
    FaktencheckCoreReference: Annotations for biodiversity level, ecosystem type, habitat, and taxa.
    FaktencheckReference: Complete annotations exported from the Faktencheck database.
"""

from typing import Literal

from pydantic import BaseModel, Field, NonNegativeInt

from kibad_llm.normalization.types import NormalizationResult
from kibad_llm.schema.types import (
    BiodiversityLevelEnum,
    ClimateEnum,
    DirectDriverEnum,
    EcosystemServiceCategoryEnum,
    EcosystemServiceTermEnum,
    EcosystemTypeCategoryEnum,
    EcosystemTypeTermEnum,
    HabitatEnum,
    IndirectDriverEnum,
    LanduseEnum,
    LocationFederalStateEnum,
    MethodEnum,
    NaturalRegionEnum,
    SoilDepthEnum,
    SpatialExtentEnum,
    SpatialResolutionEnum,
    SpeciesGroupEnum,
    StudyTypeEnum,
    SuccessEnum,
    TemporalExtentUnit,
    TemporalResolutionEnum,
    TransformationPotentialEnum,
)


class _ReferenceModel(BaseModel, extra="forbid", strict=True):
    """Check stored JSON values without coercion or unrecognized columns."""


class ReferencePaper(_ReferenceModel):
    """A reference record identifies one paper by its nonblank Zotero key."""

    zotitem_ptr_id: str = Field(pattern=r"\S")


class CoreTaxon(_ReferenceModel):
    """Core annotations identify taxa by species group."""

    species_group: SpeciesGroupEnum


class CoreEcosystemType(_ReferenceModel):
    """A core ecosystem always has a category and can lack a specific term."""

    category: EcosystemTypeCategoryEnum
    term: EcosystemTypeTermEnum | None


class FaktencheckCoreReference(ReferencePaper):
    """Core annotations for one paper. The corrected dataset uses `[]` for empty fields."""

    biodiversity_level: list[BiodiversityLevelEnum] | None
    ecosystem_type: list[CoreEcosystemType] | None
    habitat: list[HabitatEnum] | None
    taxa: list[CoreTaxon] | None


class Taxon(_ReferenceModel):
    """Database taxon with optional normalization results keyed by field and then method."""

    species_group: SpeciesGroupEnum
    collective_term: bool
    german_name: str
    scientific_name: str | None
    normalized: dict[str, dict[str, NormalizationResult]] | None = None


class Soil(_ReferenceModel):
    """The questionnaire permits new soil names and fixes the depth vocabulary."""

    name: str
    depth: SoilDepthEnum


class Location(_ReferenceModel):
    """A missing federal state is exported as null."""

    country: str
    federal_state: LocationFederalStateEnum | None
    name: str


class ConservationArea(_ReferenceModel):
    """A named conservation area with a required, nullable description column."""

    name: str
    description: str | None
    success: SuccessEnum


class MeasureDetails(_ReferenceModel):
    """Management and impulse measures share the same database columns."""

    description: str
    success: SuccessEnum


class DirectDriver(_ReferenceModel):
    """Direct driver with a required, nullable details column."""

    category: DirectDriverEnum
    details: str | None


class IndirectDriver(_ReferenceModel):
    """Indirect driver with a required, nullable details column."""

    category: IndirectDriverEnum
    details: str | None


class EcosystemType(_ReferenceModel):
    """The database joins each ecosystem to a specific term."""

    category: EcosystemTypeCategoryEnum
    term: EcosystemTypeTermEnum
    description: str | None


class EcosystemService(_ReferenceModel):
    """The database joins each ecosystem service to a specific term."""

    category: EcosystemServiceCategoryEnum
    term: EcosystemServiceTermEnum
    details: str | None


class FaktencheckReference(ReferencePaper):
    """Full database record. The converter writes `null` when a query returns no rows."""

    status: Literal["abgeschlossen"]
    bibtex_author: str
    bibtex_title: str
    bibtex_type: str
    bibtex_year: str

    spatial_extent: SpatialExtentEnum | None
    spatial_measurements: int | None
    spatial_resolution: SpatialResolutionEnum | None
    temporal_extent: int | None
    temporal_extent_unit: TemporalExtentUnit | None
    temporal_measurements: int | None
    temporal_resolution: TemporalResolutionEnum | None
    start_year: NonNegativeInt | None
    end_year: NonNegativeInt | None
    project: str | None
    transformation_potential: TransformationPotentialEnum | None

    biodiversity_level: list[BiodiversityLevelEnum] | None
    biodiversity_variable: list[str] | None
    climate: list[ClimateEnum] | None
    conservation_area: list[ConservationArea] | None
    direct_driver: list[DirectDriver] | None
    ecosystem_service: list[EcosystemService] | None
    ecosystem_type: list[EcosystemType] | None
    habitat: list[HabitatEnum] | None
    impulse_measure: list[MeasureDetails] | None
    indirect_driver: list[IndirectDriver] | None
    landuse: list[LanduseEnum] | None
    location: list[Location] | None
    management_measure: list[MeasureDetails] | None
    measure: list[Literal["Impulsmaßnahme", "Managementmaßnahme", "Schutzgebietsmaßnahme"]] | None
    method: list[MethodEnum] | None
    natural_region: list[NaturalRegionEnum] | None
    soil: list[Soil] | None
    study_type: list[StudyTypeEnum] | None
    taxa: list[Taxon] | None
