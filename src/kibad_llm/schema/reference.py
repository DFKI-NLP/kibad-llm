"""Pydantic models for Faktencheck reference data.

Both formats require every annotation field. Multi-valued fields accept a list
or `null`. The evaluator treats `null` and `[]` as the same empty set of labels.

Classes:
    FaktencheckCoreReference: Annotations for biodiversity level, ecosystem type, habitat, and taxa.
    FaktencheckReference: Complete annotations exported from the Faktencheck database.
"""

from typing import Literal

from pydantic import BaseModel, Field, NonNegativeInt, field_validator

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


class TaxonGroup(_ReferenceModel):
    """Core annotations identify taxa by species group."""

    species_group: SpeciesGroupEnum


class CoreEcosystem(_ReferenceModel):
    """A core ecosystem always has a category and can lack a specific term."""

    category: EcosystemTypeCategoryEnum
    term: EcosystemTypeTermEnum | None


class FaktencheckCoreReference(ReferencePaper):
    """Core annotations for one paper. The corrected dataset uses `[]` for empty fields."""

    biodiversity_level: list[BiodiversityLevelEnum] | None
    ecosystem_type: list[CoreEcosystem] | None = Field(json_schema_extra={"uniqueItems": True})
    habitat: list[HabitatEnum] | None
    taxa: list[TaxonGroup] | None

    @field_validator("ecosystem_type")
    @classmethod
    def unique_ecosystems(cls, entries: list[CoreEcosystem] | None) -> list[CoreEcosystem] | None:
        """Check that each ecosystem category and term pair occurs only once.

        Args:
            entries: Ecosystems for one paper or `None`. Two entries with a `null` term
                and the same category also count as duplicates.

        Returns:
            The original list in its input order or `None`.

        Raises:
            ValueError: Two entries have the same category and term.
        """
        if entries is None:
            return None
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
    depth: SoilDepthEnum


class ExportLocation(_ReferenceModel):
    """A missing federal state is exported as null."""

    country: str
    federal_state: LocationFederalStateEnum | None
    name: str


class ConservationArea(_ReferenceModel):
    """A named conservation area with an optional description."""

    name: str
    description: str | None
    success: SuccessEnum


class Measure(_ReferenceModel):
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


class ExportEcosystem(_ReferenceModel):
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
    ecosystem_type: list[ExportEcosystem] | None
    habitat: list[HabitatEnum] | None
    impulse_measure: list[Measure] | None
    indirect_driver: list[IndirectDriver] | None
    landuse: list[LanduseEnum] | None
    location: list[ExportLocation] | None
    management_measure: list[Measure] | None
    measure: list[Literal["Impulsmaßnahme", "Managementmaßnahme", "Schutzgebietsmaßnahme"]] | None
    method: list[MethodEnum] | None
    natural_region: list[NaturalRegionEnum] | None
    soil: list[ExportSoil] | None
    study_type: list[StudyTypeEnum] | None
    taxa: list[ExportTaxon] | None
