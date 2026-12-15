"""Behavioral tests for schema documentation ownership and rendering."""

from copy import deepcopy
from typing import Any

import pytest

from kibad_llm.schema.description import build_schema_description
from kibad_llm.schema.utils import (
    METADATA_SCHEMA_WITH_EVIDENCE,
    wrap_terminals_with_metadata,
)


def _schema(field: dict[str, Any]) -> dict[str, Any]:
    """Place a field in an object schema without introducing extra documentation."""
    return {"type": "object", "properties": {"example": field}}


@pytest.mark.parametrize(
    "field",
    [
        {"type": "string"},
        {"type": "string", "enum": ["A", "B"]},
        {"type": "object", "properties": {"child": {"type": "string"}}},
        {"type": "array", "items": {"type": "string"}},
        {"anyOf": [{"type": "string"}, {"type": "null"}]},
        {"oneOf": [{"type": "null"}, {"type": "string", "enum": ["A", "B"]}]},
    ],
    ids=["scalar", "enum", "object", "array", "anyof", "oneof"],
)
@pytest.mark.parametrize("evidence", [False, True])
@pytest.mark.parametrize("include_field_descriptions", [False, True])
def test_property_description_has_one_owner(field, evidence, include_field_descriptions):
    """Field documentation appears once or is hidden entirely, regardless of wrapping."""
    schema = _schema({**field, "description": " Field\n  instructions. "})
    if evidence:
        schema = wrap_terminals_with_metadata(schema, METADATA_SCHEMA_WITH_EVIDENCE)
    before = deepcopy(schema)
    output = build_schema_description(
        schema, include_field_descriptions=include_field_descriptions
    )
    assert output.count("Field instructions.") == int(include_field_descriptions)
    assert "Beschreibung: Field instructions." not in output
    assert "Hinweise zu den Werten: Field instructions." not in output
    assert schema == before


def test_distinct_field_and_type_annotations_with_equal_text_are_preserved():
    """Source identity, rather than text equality, determines annotation ownership."""
    schema = {
        "type": "object",
        "description": "Root documentation.",
        "properties": {
            name: {"$ref": "#/$defs/Child", "description": "Same wording."}
            for name in ("first", "second")
        },
        "$defs": {
            "Child": {
                "type": "object",
                "description": "Same wording.",
                "properties": {"leaf": {"type": "string", "description": "Leaf instructions."}},
            }
        },
    }
    assert build_schema_description(schema, header=None) == (
        "Beschreibung: Root documentation.\n"
        "- first: Same wording. | Kardinalität: 1 | Typ: object\n"
        "  Beschreibung: Same wording.\n"
        "  - leaf: Leaf instructions. | Kardinalität: 1 | Typ: string\n"
        "- second: Same wording. | Kardinalität: 1 | Typ: object\n"
        "  Beschreibung: Same wording.\n"
        "  - leaf: Leaf instructions. | Kardinalität: 1 | Typ: string"
    )
    hidden = build_schema_description(schema, include_field_descriptions=False)
    assert hidden.count("Same wording.") == 2
    assert "Leaf instructions." not in hidden
    assert "Root documentation." in hidden


@pytest.mark.parametrize("evidence", [False, True])
def test_array_item_and_nullable_branch_descriptions_are_preserved(evidence):
    """Descriptions on distinct item/branch schemas are type documentation."""
    schema = {
        "type": "object",
        "properties": {
            "items": {
                "type": "array",
                "description": "List instructions.",
                "items": {"type": "string", "description": "Item documentation."},
            },
            "optional": {
                "description": "Field instructions.",
                "anyOf": [
                    {"type": "null"},
                    {"type": "string", "description": "Branch documentation."},
                ],
            },
        },
    }
    if evidence:
        schema = wrap_terminals_with_metadata(schema, METADATA_SCHEMA_WITH_EVIDENCE)
    output = build_schema_description(schema, include_field_descriptions=False)
    assert "instructions." not in output
    assert output.count("Beschreibung: Item documentation.") == 1
    assert output.count("Beschreibung: Branch documentation.") == 1


def test_nested_type_descriptions_survive_inline_field_description_removal():
    """Suppressing one field's duplicate must not suppress documentation deeper in its tree."""
    schema = _schema(
        {
            "type": "object",
            "description": "Inline field instructions.",
            "properties": {"nested": {"$ref": "#/$defs/Nested"}},
        }
    )
    schema["$defs"] = {
        "Nested": {"type": "object", "description": "Nested type.", "properties": {}}
    }
    output = build_schema_description(schema)
    assert output.count("Inline field instructions.") == 1
    assert "    Beschreibung: Nested type." in output


@pytest.mark.parametrize("keyword", ["anyOf", "oneOf", "allOf"])
def test_enum_composition_preserves_sources_and_combines_choices(keyword):
    """Choice documentation survives composition and is not confused with field instructions."""
    schema = _schema(
        {
            "description": "Choose a value.",
            keyword: [
                {"$ref": "#/$defs/A"},
                {"$ref": "#/$defs/A"},
                {"$ref": "#/$defs/B"},
            ],
        }
    )
    schema["$defs"] = {
        "A": {"type": "string", "enum": ["A", "B"], "description": "Choice documentation."},
        "B": {"type": "string", "enum": ["B", "C"], "description": "Choice documentation."},
    }
    output = build_schema_description(schema, header=None)
    choices = "B" if keyword == "allOf" else "A; B; C"
    assert output == (
        f"- example: Choose a value. | Kardinalität: 1 | Typ: string | Zulässige Werte: {choices}"
        " | Hinweise zu den Werten: Choice documentation.; Choice documentation."
    )


def test_empty_enum_intersection_stays_empty():
    """An empty intersection must not be repopulated by a later branch."""
    schema = _schema(
        {"allOf": [{"type": "string", "enum": [choice]} for choice in ("A", "B", "A")]}
    )
    assert build_schema_description(schema, header=None).endswith("Zulässige Werte: ")


def test_nullable_enum_without_explicit_type_uses_the_non_null_branch():
    """Enums need not include a type keyword to retain their choices and documentation."""
    schema = _schema({"anyOf": [{"type": "null"}, {"enum": ["A"], "description": "Enum notes."}]})
    output = build_schema_description(schema)
    assert "Typ: null" not in output
    assert "Zulässige Werte: A | Hinweise zu den Werten: Enum notes." in output


def test_allof_type_constraint_preserves_object_properties_and_documentation():
    """A separate type constraint does not replace the branch containing properties."""
    schema = _schema(
        {
            "allOf": [
                {"type": "object", "description": "Object documentation."},
                {
                    "properties": {
                        "child": {"type": "string", "description": "Child instructions."}
                    }
                },
            ]
        }
    )
    output = build_schema_description(schema)
    assert output.count("Beschreibung: Object documentation.") == 1
    assert "- child: Child instructions." in output


def test_multi_branch_structural_allof_fails_explicitly():
    """Object intersections requiring a property merge must not silently lose fields."""
    schema = _schema({"allOf": [_schema({"type": "string"}), _schema({"type": "integer"})]})
    with pytest.raises(ValueError, match="multi-branch structural allOf"):
        build_schema_description(schema)


@pytest.mark.parametrize("keyword", ["anyOf", "oneOf"])
@pytest.mark.parametrize("evidence", [False, True])
def test_object_union_items_are_rendered_as_variants(keyword, evidence):
    """Fields shared by all object branches appear once; each branch shows its own choices."""

    def variant(doc: str, choices: list[str]) -> dict[str, Any]:
        """Build an object branch with one enum field."""
        return {
            "type": "object",
            "description": doc,
            "properties": {
                "name": {"type": "string", "description": "Shared field."},
                "kind": {"type": "string", "enum": choices},
            },
        }

    schema = _schema(
        {
            "type": "array",
            "description": "Field instructions.",
            "items": {keyword: [{"$ref": "#/$defs/First"}, {"$ref": "#/$defs/Second"}]},
        }
    )
    schema["$defs"] = {
        "First": variant("First doc.", ["A"]),
        "Second": variant("Second doc.", ["B"]),
    }
    if evidence:
        schema = wrap_terminals_with_metadata(schema, METADATA_SCHEMA_WITH_EVIDENCE)
    output = build_schema_description(
        schema, header=None, cardinality_prefix=None, type_prefix=None
    )
    if not evidence:
        assert output == "\n".join(
            [
                "- example: Field instructions.",
                "  - name: Shared field.",
                "  - Variante 1:",
                "    Beschreibung: First doc.",
                "    - kind: | Zulässige Werte: A",
                "  - Variante 2:",
                "    Beschreibung: Second doc.",
                "    - kind: | Zulässige Werte: B",
            ]
        )
    else:
        lines = output.split("\n")
        # wrapped fields keep their content/evidence_anchor children below the field line
        assert lines.count("  - name: Shared field.") == 1
        positions = [
            lines.index(line)
            for line in ("  - name: Shared field.", "  - Variante 1:", "  - Variante 2:")
        ]
        choice_a, choice_b = (
            next(i for i, line in enumerate(lines) if f"Zulässige Werte: {c}" in line)
            for c in "AB"
        )
        assert positions[0] < positions[1] < choice_a < positions[2] < choice_b


def test_shared_enum_documentation_is_repeated_per_field_occurrence():
    """Each use of a shared enum retains its documentation independently."""
    schema = {
        "type": "object",
        "properties": {name: {"$ref": "#/$defs/Enum"} for name in ("first", "second")},
        "$defs": {"Enum": {"type": "string", "enum": ["A"], "description": "Enum notes."}},
    }
    output = build_schema_description(schema)
    assert output.count("Hinweise zu den Werten: Enum notes.") == 2


def test_reference_chain_preserves_field_item_and_enum_documentation():
    """Array type documentation stays separate from its element enum's documentation."""
    schema = _schema({"$ref": "#/$defs/Items", "description": "Field instructions."})
    schema["$defs"] = {
        "Items": {
            "type": "array",
            "description": "Array documentation.",
            "items": {"$ref": "#/$defs/Alias", "description": "Item documentation."},
        },
        "Alias": {"$ref": "#/$defs/Enum", "description": "Alias documentation."},
        "Enum": {"type": "string", "enum": ["A"], "description": "Enum documentation."},
    }
    output = build_schema_description(schema, header=None)
    assert output == (
        "- example: Field instructions. | Kardinalität: 0..* | Typ: string | Zulässige Werte: A"
        " | Hinweise zu den Werten: Item documentation.; Alias documentation.; Enum documentation.\n"
        "  Beschreibung: Array documentation."
    )


@pytest.mark.parametrize(
    "bounds, cardinality",
    [
        ({}, "0..*"),
        ({"minItems": 1}, "1..*"),
        ({"maxItems": 3}, "0..3"),
        ({"minItems": 1, "maxItems": 3}, "1..3"),
    ],
)
def test_array_cardinality_shows_item_bounds(bounds, cardinality):
    """Array cardinality reflects minItems/maxItems and keeps 0..* without bounds."""
    schema = _schema({"type": "array", "items": {"type": "string"}, **bounds})
    output = build_schema_description(schema, header=None)
    assert output == f"- example: | Kardinalität: {cardinality} | Typ: string"


def test_formatting_options_apply_at_every_level():
    """Nested enum notes honor the same prefixes and separators as the root's fields."""
    schema = _schema(
        {
            "type": "object",
            "description": "Field instructions.",
            "properties": {"child": {"$ref": "#/$defs/Enum"}},
        }
    )
    schema["$defs"] = {
        "Enum": {"type": "string", "enum": ["A", "B"], "description": "Enum notes."}
    }
    assert build_schema_description(
        schema,
        header=None,
        type_prefix="T=",
        cardinality_prefix=None,
        choices_prefix="C=",
        choices_description_prefix="N=",
        component_separator=" / ",
        choices_separator=", ",
        indent_step="....",
    ) == (
        "- example: Field instructions. / T=object\n"
        "....- child: / T=string / C=A, B / N=Enum notes."
    )
    assert "Enum notes." not in build_schema_description(schema, choices_description_prefix=None)
    assert "Enum notes." in build_schema_description(schema, choices_prefix=None)


@pytest.mark.parametrize(
    "hide_types", [{"type_description_prefix": None}, {"include_type_descriptions": False}]
)
def test_hiding_type_descriptions_keeps_field_and_enum_documentation(hide_types):
    """Field, type, and choice documentation have independent visibility controls."""
    schema = _schema({"$ref": "#/$defs/Object", "description": "Field instructions."})
    schema["description"] = "Root documentation."
    schema["$defs"] = {
        "Object": {
            "type": "object",
            "description": "Object documentation.",
            "properties": {"child": {"$ref": "#/$defs/Enum"}},
        },
        "Enum": {"type": "string", "enum": ["A"], "description": "Enum notes."},
    }
    output = build_schema_description(schema, **hide_types)
    assert "documentation." not in output
    assert "Field instructions." in output
    assert "Enum notes." in output


def test_evidence_content_description_is_independent_of_field_instructions():
    """Explicit content documentation and evidence metadata are still rendered once."""
    schema = wrap_terminals_with_metadata(
        _schema({"type": "string", "description": "Field instructions."}),
        METADATA_SCHEMA_WITH_EVIDENCE,
        content_description="Extracted value.",
    )
    output = build_schema_description(schema)
    assert output.count("Field instructions.") == 1
    assert output.count("Extracted value.") == 1
    assert "- evidence_anchor:" in output


def test_escaped_reference_and_single_branch_allof():
    """A definition's identity is its decoded pointer, including escaped name characters."""
    schema = _schema(
        {"allOf": [{"$ref": "#/$defs/With~1slash~0tilde"}], "description": "Field instructions."}
    )
    schema["$defs"] = {
        "With/slash~tilde": {
            "type": "object",
            "description": "Type documentation.",
            "properties": {},
        }
    }
    output = build_schema_description(schema)
    assert output.count("Field instructions.") == 1
    assert output.count("Beschreibung: Type documentation.") == 1


@pytest.mark.parametrize("ref", ["#/$defs/Missing", "https://example.org/schema.json"])
def test_unresolvable_reference_fails_explicitly(ref):
    """Incomplete schema descriptions must not silently omit referenced documentation."""
    with pytest.raises(ValueError, match="Cannot resolve schema reference"):
        build_schema_description(_schema({"$ref": ref}))


def test_recursive_reference_fails_explicitly():
    """Recursive schemas produce a useful error rather than infinite expansion."""
    with pytest.raises(ValueError, match="Recursive schema"):
        build_schema_description(_schema({"$ref": "#"}))


def _object(**properties: str) -> dict[str, Any]:
    """Build an object branch whose properties are all required strings."""
    return {
        "type": "object",
        "properties": {name: {"type": "string"} for name in properties},
        "required": list(properties),
    }


def _plain(schema: dict[str, Any]) -> str:
    """Render without header, cardinality and type to keep expectations short."""
    return build_schema_description(schema, header=None, cardinality_prefix=None, type_prefix=None)


def test_root_object_union_is_rendered_as_variants():
    """A root union has no field to attach its variants to, so they are rendered at the root."""
    output = _plain({"oneOf": [_object(left="x"), _object(right="x")]})
    assert output == "\n".join(["- Variante 1:", "  - left:", "- Variante 2:", "  - right:"])


def test_mixed_union_keeps_documented_fallback():
    """Objects mixed with an enum keep showing the first typed branch, as on main."""
    schema = _schema(
        {"anyOf": [{"type": "string", "enum": ["unknown"]}, _object(a="x"), _object(b="x")]}
    )
    assert _plain(schema) == "- example: | Zulässige Werte: unknown"


def test_object_without_properties_is_a_variant():
    """An empty object is a valid branch and must not disappear from the union."""
    schema = _schema(
        {"anyOf": [_object(a="x"), {"type": "object", "additionalProperties": False}]}
    )
    assert _plain(schema) == "\n".join(
        ["- example:", "  - Variante 1:", "    - a:", "  - Variante 2:"]
    )


def test_all_of_with_object_union_is_unsupported():
    """Intersecting a union with another object must not silently drop the union."""
    schema = _schema({"allOf": [{"anyOf": [_object(a="x"), _object(b="x")]}, _object(c="x")]})
    with pytest.raises(ValueError, match="structural allOf"):
        build_schema_description(schema)


def test_all_of_with_object_union_and_const_is_unsupported():
    """A const on one branch must not bypass the structural allOf guard."""
    schema = _schema(
        {
            "allOf": [
                {**_object(c="x"), "const": {"a": "x", "c": "y"}},
                {"anyOf": [_object(a="x"), _object(b="x")]},
            ]
        }
    )
    with pytest.raises(ValueError, match="structural allOf"):
        build_schema_description(schema)


def test_nested_object_union_keeps_all_branches():
    """Branches of an inner union are rendered below their variant."""
    schema = _schema(
        {"anyOf": [{"oneOf": [_object(a="x"), _object(b="x")]}, _object(c="x"), _object(d="x")]}
    )
    output = _plain(schema)
    assert output == "\n".join(
        [
            "- example:",
            "  - Variante 1:",
            "    - Variante 1:",
            "      - a:",
            "    - Variante 2:",
            "      - b:",
            "  - Variante 2:",
            "    - c:",
            "  - Variante 3:",
            "    - d:",
        ]
    )


def test_const_discriminator_is_shown_as_choice():
    """A single-value Literal (const) distinguishes the variants and must be displayed."""

    def variant(kind: str) -> dict[str, Any]:
        """Build a branch with a shared field and a const tag."""
        return {
            "type": "object",
            "properties": {
                "kind": {"type": "string", "const": kind},
                "count": {"type": "integer"},
            },
        }

    output = _plain(_schema({"oneOf": [variant("bird"), variant("tree")]}))
    assert output == "\n".join(
        [
            "- example:",
            "  - count:",
            "  - Variante 1:",
            "    - kind: | Zulässige Werte: bird",
            "  - Variante 2:",
            "    - kind: | Zulässige Werte: tree",
        ]
    )
