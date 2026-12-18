"""Faktencheck reference records stored in JSONL files.

Use `model_json_schema(by_alias=False)` to keep the English field names in shared
compound types. For direct validation, use
`model_validate_json(line, strict=True, by_alias=False, by_name=True)` so those
types accept the stored field names.
"""

from typing import Literal

from pydantic import BaseModel, Field, NonNegativeInt

from kibad_llm.schema import types


class _Reference(BaseModel, extra="forbid"):
    """Identify a paper by its nonblank Zotero key."""

    zotitem_ptr_id: str = Field(pattern=r"\S")


class FaktencheckCoreReference(_Reference):
    """Manually corrected labels. An empty list means no labels apply."""

    biodiversity_level: list[types.BiodiversityLevelEnum]
    ecosystem_type: list[types.EcosystemType]
    habitat: list[types.HabitatEnum]
    taxa: list[types.Taxa]


class GBIFDiagnostics(BaseModel, extra="allow"):
    """Match diagnostics retained by the GBIF normalizer."""

    confidence: int | None = Field(default=None, ge=0, le=100)
    matchType: str | None = None
    timeTaken: int | None = None
    timings: dict[str, int] | None = None
    note: str | None = None


class GBIFMatch(BaseModel, extra="allow"):
    """GBIF metadata, optionally filtered to selected response fields."""

    classification: dict[str, str] | None = None
    usage: dict[str, str] | None = None
    acceptedUsage: dict[str, str] | None = None
    synonym: bool | None = None
    diagnostics: GBIFDiagnostics | None = None
    additionalStatus: list[dict[str, str]] | None = None
    left: int | None = None
    right: int | None = None


class ReferenceTaxon(BaseModel, extra="forbid"):
    """Taxon exported from the database, optionally enriched with a GBIF match."""

    collective_term: bool
    german_name: str
    scientific_name: str | None
    species_group: types.SpeciesGroupEnum
    gbif_normalized: GBIFMatch | None = None


class ReferenceSoil(BaseModel, extra="forbid"):
    """The Fragenkatalog allows additional soil names and fixes the depth vocabulary."""

    name: str
    depth: types.SoilDepthEnum


class ReferenceLocation(BaseModel, extra="forbid"):
    """Location with a null federal state when the source has no state name."""

    country: str
    federal_state: types.LocationFederalStateEnum | None
    name: str


class ReferenceConservationArea(types.ConservationArea):
    """The converter always exports the description column, even when null."""

    description: str | None


class ReferenceDirectDriver(types.DirectDriver):
    """Direct driver with a required, nullable details column."""

    details: str | None


class ReferenceIndirectDriver(types.IndirectDriver):
    """Indirect driver with a required, nullable details column."""

    details: str | None


class ReferenceEcosystemType(BaseModel, extra="forbid"):
    """The database joins each ecosystem to a term and exports its description."""

    category: types.EcosystemTypeCategoryEnum
    term: types.EcosystemTypeTermEnum
    description: str | None


class ReferenceEcosystemService(BaseModel, extra="forbid"):
    """The database joins each ecosystem service to a term and exports its details."""

    category: types.EcosystemServiceCategoryEnum
    term: types.EcosystemServiceTermEnum
    details: str | None


class FaktencheckReference(_Reference):
    """One complete record from the Faktencheck database converter.

    The converter writes every column, using null when a query returns no rows.
    """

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
    conservation_area: list[ReferenceConservationArea] | None
    direct_driver: list[ReferenceDirectDriver] | None
    ecosystem_service: list[ReferenceEcosystemService] | None
    ecosystem_type: list[ReferenceEcosystemType] | None
    habitat: list[types.HabitatEnum] | None
    impulse_measure: list[types.ImpulseMeasure] | None
    indirect_driver: list[ReferenceIndirectDriver] | None
    landuse: list[types.LanduseEnum] | None
    location: list[ReferenceLocation] | None
    management_measure: list[types.ManagementMeasure] | None
    measure: list[Literal["Impulsmaßnahme", "Managementmaßnahme", "Schutzgebietsmaßnahme"]] | None
    method: list[types.MethodEnum] | None
    natural_region: list[types.NaturalRegionEnum] | None
    soil: list[ReferenceSoil] | None
    study_type: list[types.StudyTypeEnum] | None
    taxa: list[ReferenceTaxon] | None
