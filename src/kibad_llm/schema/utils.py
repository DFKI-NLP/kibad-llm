"""JSON Schema transformations for attaching extraction metadata, and for conforming values to a schema.

The description builder is re-exported here for compatibility with existing callers.
"""

from __future__ import annotations

from collections.abc import Mapping
from collections.abc import Mapping as ABCMapping
from typing import Any

# This is a re-export for legacy compatibility
from kibad_llm.schema.description import build_schema_description  # noqa: F401
from kibad_llm.schema.helpers import _ref_path, _resolve_ref

METADATA_SCHEMA_WITH_EVIDENCE: dict[str, Any] = {
    "type": "object",
    "properties": {
        "evidence_anchor": {
            "type": "string",
            "description": "Verbatim excerpt from the source text supporting the extracted content.",
        }
    },
    "required": ["evidence_anchor"],
    "additionalProperties": False,
}
# the above produces the same result as using this:
METADATA_SCHEMA_WITH_EVIDENCE_SHORTHAND: dict[str, Any] = {
    "evidence_anchor": {
        "type": "string",
        "description": "Verbatim excerpt from the source text supporting the extracted content.",
    }
}


def _is_objectish(node: Mapping[str, Any]) -> bool:
    node_type = node.get("type")
    if node_type == "object":
        return True
    return isinstance(node.get("properties"), ABCMapping) or "patternProperties" in node


def _is_arrayish(node: Mapping[str, Any]) -> bool:
    node_type = node.get("type")
    if node_type == "array":
        return True
    return "items" in node or "prefixItems" in node


def _schema_should_be_wrapped(
    root: Mapping[str, Any],
    node: Any,
    *,
    _ref_stack: set[str] | None = None,
) -> bool:
    """
    Decide whether a schema node should be replaced by the metadata wrapper produced by
    `wrap_terminals_with_metadata()`.

    Intuition
    ---------
    The wrapper is meant for "leaf-like" value schemas (e.g., string/integer/enum/const) so
    the model can return both the extracted value (`content`) and its metadata
    (e.g., `evidence_anchor`). We therefore wrap *value* nodes, not structural nodes.

    What counts as "should be wrapped"
    ----------------------------------
    Returns True if `node` represents a *non-null* scalar value schema, an enum, or a
    non-null const --- including the case where `node` is a `$ref` that resolves to such
    a schema.

    Examples that return True:
      - {"type": "string"}
      - {"type": "integer"}
      - {"enum": ["A", "B"], "type": "string"}
      - {"const": 123}
      - {"$ref": "#/$defs/HabitatEnum"}  (if that $defs entry is an enum / scalar schema)

    What does NOT get wrapped (and why)
    -----------------------------------
    - Objects and arrays are not wrapped because they are structural containers; their
      *children* (properties/items) are processed recursively instead.
    - Unions/compositions (anyOf/oneOf/allOf) are not wrapped at the union root if they
      include `null` or a structural branch. This is intentional:
        * For Optional[T] patterns (e.g., anyOf: [T, null]) we want the overall field to
          remain nullable, while only the non-null branch `T` receives metadata.
          Wrapping the union root would allow invalid combinations like
          {"content": null, "evidence_anchor": "..."}.
        * For unions like "string OR object", only the scalar branch should become a
          wrapper, while the object branch remains an object whose leaf fields are wrapped.
    - `const: null` is treated as non-wrappable for the same reason as nullable unions:
      it would again allow metadata without actual content.

    Implementation notes
    --------------------
    The function resolves local JSON Schema `$ref`s using `root` and uses `_ref_stack`
    for cycle protection.
    """

    if not isinstance(node, ABCMapping):
        return False

    if _is_objectish(node) or _is_arrayish(node):
        return False

    scalar_types = {"string", "number", "integer", "boolean"}

    # direct scalar type
    node_type = node.get("type")
    if isinstance(node_type, str):
        if node_type in scalar_types:
            return True
        if node_type in {"object", "array", "null"}:
            return False
    elif isinstance(node_type, list):
        if node_type and all(isinstance(t, str) and t in scalar_types for t in node_type):
            return True

    # enum/const
    if "const" in node and node.get("const") is None:
        return False

    if "enum" in node or "const" in node:
        return True

    # $ref
    ref = node.get("$ref")
    if isinstance(ref, str):
        target = _resolve_ref(root, ref)
        if not isinstance(target, ABCMapping):
            return False
        if _ref_stack is None:
            _ref_stack = set()
        if ref in _ref_stack:
            return False  # cycle safety
        _ref_stack.add(ref)
        return _schema_should_be_wrapped(
            root,
            target,
            _ref_stack=_ref_stack,
        )

    # anyOf / oneOf: terminal only if all branches are terminal
    for key in ("anyOf", "oneOf"):
        subs = node.get(key)
        if isinstance(subs, list) and subs:
            return all(_schema_should_be_wrapped(root, s, _ref_stack=_ref_stack) for s in subs)

    # allOf: allow annotation-only subschemas; terminal if:
    # - no subschema is object/array-ish AND
    # - at least one subschema is terminal
    subs = node.get("allOf")
    if isinstance(subs, list) and subs:
        any_terminal = False
        for s in subs:
            if isinstance(s, ABCMapping) and (_is_objectish(s) or _is_arrayish(s)):
                return False
            if _schema_should_be_wrapped(root, s, _ref_stack=_ref_stack):
                any_terminal = True
        return any_terminal

    return False


def _normalize_metadata_schema(metadata_schema: Mapping[str, Any]) -> dict[str, Any]:
    """
    Accept either:
    - a full object schema with "properties"
    - or a mapping of property_name -> subschema (we'll wrap it)
    """

    # full object schema
    if isinstance(metadata_schema, ABCMapping) and isinstance(
        metadata_schema.get("properties"), ABCMapping
    ):
        return dict(metadata_schema)

    # treat as properties dict
    if isinstance(metadata_schema, ABCMapping):
        return {
            "type": "object",
            "properties": dict(metadata_schema),
            "required": list(metadata_schema.keys()),
            "additionalProperties": False,
        }

    raise TypeError(
        "metadata_schema must be a mapping (either a full object schema with 'properties' "
        "or a mapping of metadata_field -> subschema)."
    )


def _is_metadata_wrapper(
    node: Mapping[str, Any],
    *,
    metadata_obj_schema: Mapping[str, Any],
    content_key: str,
) -> bool:
    """
    Structural check: is this node the wrapper we generate?
    If yes, we should NOT recurse into it again (prevents double-wrapping).
    """
    if not isinstance(node, ABCMapping):
        return False

    if node.get("type") != "object":
        return False

    props_any = node.get("properties")
    if not isinstance(props_any, ABCMapping):
        return False
    props = props_any

    if content_key not in props:
        return False

    meta_props_any = metadata_obj_schema.get("properties")
    meta_props = meta_props_any if isinstance(meta_props_any, ABCMapping) else {}
    for k in meta_props.keys():
        if k == content_key:
            continue
        if k not in props:
            return False

    req_any = node.get("required", [])
    if not isinstance(req_any, list):
        return False
    req = {str(x) for x in req_any}
    if content_key not in req:
        return False

    meta_req_any = metadata_obj_schema.get("required", [])
    if isinstance(meta_req_any, list):
        for k in meta_req_any:
            k = str(k)
            if k != content_key and k not in req:
                return False

    return True


def _wrap_value_schema_with_metadata(
    value_schema: Mapping[str, Any],
    *,
    metadata_obj_schema: Mapping[str, Any],
    content_key: str,
    content_description: str | None = None,
    metadata_before_content: tuple[str, ...] = (),
) -> dict[str, Any]:
    """
    Construct the wrapper-object schema for a single wrappable value schema.

    This takes the original value constraints (e.g., type/enum/const/$ref + validation
    keywords) and places them under `properties[content_key]`. The remaining properties
    come from `metadata_obj_schema` (e.g., `evidence_anchor`, later `confidence_score`),
    and the wrapper's `required` list is built as:

        ["<content_key>", *metadata_obj_schema["required"]]

    Notes:
    - `title` and `description` from `value_schema` are lifted to the wrapper object so
      that the field-level documentation stays attached to the field, not buried under
      `content`.
    - Optionally, `content_description` can be injected into the inner `content` schema
      to explain the wrapper semantics (e.g., “extracted value; see evidence_anchor”).
    - The wrapper's `additionalProperties` is inherited from `metadata_obj_schema`
      (defaulting to False if absent) to keep the wrapper strict.
    - The properties in `metadata_before_content` appear first, followed by `content_key`
      and the remaining metadata properties.

    This function assumes `value_schema` is already a "wrappable" schema node (as
    determined by `_schema_should_be_wrapped`); it does not attempt to handle unions,
    nullability, or structural schemas.
    """

    # Copy value schema into content schema, but lift title/description to wrapper
    content_schema = dict(value_schema)
    title = content_schema.pop("title", None)
    description = content_schema.pop("description", None)

    # Optionally attach a description to the inner content field.
    # Note: we popped the original description above (it lives on the wrapper now),
    # so there is no "existing" description on content_schema at this point.
    if content_description is not None:
        content_schema["description"] = content_description

    meta_props_any = metadata_obj_schema.get("properties", {})
    meta_props: dict[str, Any] = (
        dict(meta_props_any) if isinstance(meta_props_any, ABCMapping) else {}
    )

    # If caller included a "content" property in metadata, we override it
    meta_props.pop(content_key, None)

    required_any = metadata_obj_schema.get("required", [])
    meta_required = [str(x) for x in required_any] if isinstance(required_any, list) else []

    additional_props = metadata_obj_schema.get("additionalProperties")
    if additional_props is None:
        additional_props = False

    preceding_metadata = {
        name: meta_props[name] for name in metadata_before_content if name in meta_props
    }
    following_metadata = {
        name: prop_schema
        for name, prop_schema in meta_props.items()
        if name not in preceding_metadata
    }
    properties = {**preceding_metadata, content_key: content_schema, **following_metadata}
    required = [content_key, *[r for r in meta_required if r != content_key]]

    wrapper: dict[str, Any] = {
        "type": "object",
        "properties": properties,
        "required": required,
        "additionalProperties": additional_props,
    }

    if title is not None:
        wrapper["title"] = title
    if description is not None:
        wrapper["description"] = description

    return wrapper


WRAPPED_CONTENT_KEY = "content"


def wrap_terminals_with_metadata(
    schema: Mapping[str, Any],
    metadata_schema: Mapping[str, Any],
    *,
    content_key: str = WRAPPED_CONTENT_KEY,
    content_description: str | None = None,
    metadata_before_content: tuple[str, ...] = (),
) -> dict[str, Any]:
    """
    Wrap every terminal field schema (scalars/enums/const, including nullable unions and refs)
    into an object containing:
      - <content_key>: the original terminal schema
      - plus metadata fields from `metadata_schema` (default: evidence_anchor: string)

    Notes:
    - Does NOT wrap the root of $defs entries (important for shared enum defs).
    - DOES wrap terminal fields inside object definitions in $defs.
    - Returns a deep-copied dict; input is not mutated.
    - `metadata_before_content` names the metadata properties to place before `content_key`,
      in the specified order. The remaining properties follow `content_key`.
    """
    from copy import deepcopy

    root: dict[str, Any] = deepcopy(dict(schema))
    metadata_obj_schema = _normalize_metadata_schema(metadata_schema)

    def transform(node: Any, *, allow_wrap_here: bool = True) -> Any:
        if isinstance(node, list):
            return [transform(x, allow_wrap_here=True) for x in node]
        if not isinstance(node, ABCMapping):
            return node

        node_dict: dict[str, Any] = dict(node)

        if _is_metadata_wrapper(
            node_dict, metadata_obj_schema=metadata_obj_schema, content_key=content_key
        ):
            return node_dict

        if isinstance(node_dict.get("type"), list):
            raise ValueError(
                "Encountered JSON Schema 'type' as a list. "
                "This code expects Pydantic-style unions via anyOf/oneOf. "
                "Please normalize type-lists to anyOf/oneOf first or update the wrapper."
            )

        if allow_wrap_here and _schema_should_be_wrapped(root, node_dict):
            return _wrap_value_schema_with_metadata(
                node_dict,
                metadata_obj_schema=metadata_obj_schema,
                content_key=content_key,
                content_description=content_description,
                metadata_before_content=metadata_before_content,
            )

        # combinators
        for k in ("anyOf", "oneOf", "allOf"):
            v = node_dict.get(k)
            if isinstance(v, list):
                node_dict[k] = [transform(s, allow_wrap_here=True) for s in v]

        # object keywords
        props = node_dict.get("properties")
        if isinstance(props, ABCMapping):
            node_dict["properties"] = {
                name: transform(spec, allow_wrap_here=True) for name, spec in props.items()
            }

        pat_props = node_dict.get("patternProperties")
        if isinstance(pat_props, ABCMapping):
            node_dict["patternProperties"] = {
                pat: transform(spec, allow_wrap_here=True) for pat, spec in pat_props.items()
            }

        add_props = node_dict.get("additionalProperties")
        if isinstance(add_props, ABCMapping):
            node_dict["additionalProperties"] = transform(add_props, allow_wrap_here=True)

        uneval_props = node_dict.get("unevaluatedProperties")
        if isinstance(uneval_props, ABCMapping):
            node_dict["unevaluatedProperties"] = transform(uneval_props, allow_wrap_here=True)

        # array keywords
        items = node_dict.get("items")
        if isinstance(items, ABCMapping):
            node_dict["items"] = transform(items, allow_wrap_here=True)

        prefix_items = node_dict.get("prefixItems")
        if isinstance(prefix_items, list):
            node_dict["prefixItems"] = [transform(s, allow_wrap_here=True) for s in prefix_items]

        # other schema-bearing keywords (common)
        for k in ("not", "if", "then", "else", "contains", "propertyNames", "dependentSchemas"):
            v = node_dict.get(k)
            if isinstance(v, ABCMapping):
                node_dict[k] = transform(v, allow_wrap_here=True)
            elif isinstance(v, list):
                node_dict[k] = [transform(x, allow_wrap_here=True) for x in v]

        # defs: don't wrap the *root* of each def, but do transform inside it
        for defs_key in ("$defs", "definitions"):
            defs = node_dict.get(defs_key)
            if isinstance(defs, ABCMapping):
                node_dict[defs_key] = {
                    n: transform(s, allow_wrap_here=False) for n, s in defs.items()
                }

        return node_dict

    return transform(root, allow_wrap_here=True)


def _dereference(node: Mapping[str, Any], *, root: Mapping[str, Any]) -> Mapping[str, Any]:
    """Follow local `$ref`s until reaching a schema node without one.

    Args:
        node: The schema node, possibly a `$ref`.
        root: The root schema to resolve the references against.

    Returns:
        The referenced schema node (or `node` itself if it has no `$ref`).

    Raises:
        ValueError: If a reference cannot be resolved.
    """
    while "$ref" in node:
        resolved = _resolve_ref(root, node["$ref"])
        if resolved is None:
            raise ValueError(f"Cannot resolve schema reference {node['$ref']!r}.")
        node = resolved
    return node


def _matches_json_type(value: Any, node: Mapping[str, Any]) -> bool:
    """Check whether a value fits the (resolved) `type` of a schema node.

    Args:
        value: The value to check.
        node: A schema node without `$ref`.

    Returns:
        True if the node has no `type` or the value matches one of its types.
    """
    json_type = node.get("type")
    if json_type is None:
        return True
    types = json_type if isinstance(json_type, list) else [json_type]
    for t in types:
        if t == "null" and value is None:
            return True
        if t == "array" and isinstance(value, list):
            return True
        if t == "object" and isinstance(value, Mapping):
            return True
        if t == "string" and isinstance(value, str):
            return True
        if t == "boolean" and isinstance(value, bool):
            return True
        if (
            t in ("integer", "number")
            and isinstance(value, (int, float))
            and not isinstance(value, bool)
        ):
            return True
    return False


def conform_to_schema(
    value: Any, schema: Mapping[str, Any], *, root: Mapping[str, Any] | None = None
) -> Any:
    """Adjust a value to the structure of a JSON schema, without changing its content.

    This is meant to turn reference annotations (e.g. from the Faktencheck DB) into values that look
    like what an LLM would generate under guided decoding with that schema:

    - `None` becomes `[]` where the schema expects a non-nullable array,
    - object keys that the schema does not define are dropped if `additionalProperties` is false,
    - missing required object keys are added (as `[]` or `None`, see above),
    - object keys are ordered as in the schema's `properties`.

    Values are never invented or changed otherwise, so the result may still violate the schema
    (e.g. a value outside an enum). Validate it afterwards if needed.

    Args:
        value: The value to adjust.
        schema: The (sub)schema the value should conform to.
        root: The root schema to resolve local `$ref`s against. Defaults to `schema`.

    Returns:
        The adjusted value (a new object, the input is not modified).

    Raises:
        ValueError: If a `$ref` cannot be resolved.
    """
    root = schema if root is None else root
    node = _dereference(schema, root=root)

    for combinator in ("anyOf", "oneOf"):
        if combinator in node:
            resolved_branches = [
                _dereference(branch, root=root)
                for branch in node[combinator]
                if isinstance(branch, Mapping)
            ]
            matching = [b for b in resolved_branches if _matches_json_type(value, b)]
            if value is None and not matching:
                # no nullable branch: conform None to the first branch (e.g. to get an empty array)
                matching = resolved_branches[:1]
            if not matching:
                return value
            return conform_to_schema(value, matching[0], root=root)

    json_type = node.get("type")
    types = json_type if isinstance(json_type, list) else [json_type]

    if value is None:
        if "null" not in types and "array" in types:
            return []
        return None

    if isinstance(value, list) and "array" in types:
        items = node.get("items")
        if not isinstance(items, Mapping):
            return list(value)
        return [conform_to_schema(item, items, root=root) for item in value]

    if isinstance(value, Mapping) and "object" in types:
        properties = node.get("properties", {})
        required = set(node.get("required", []))
        result: dict[str, Any] = {}
        for key, property_schema in properties.items():
            if key in value:
                result[key] = conform_to_schema(value[key], property_schema, root=root)
            elif key in required:
                result[key] = conform_to_schema(None, property_schema, root=root)
        if node.get("additionalProperties", True) is not False:
            for key, item in value.items():
                if key not in properties:
                    result[key] = item
        return result

    return value
