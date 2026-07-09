#!/usr/bin/env python3
"""Validate ADPT v1 metadata fixtures with a small JSON Schema subset."""

from __future__ import annotations

import json
import re
import sys
from datetime import datetime
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[2]
SCHEMA_PATH = ROOT / "docs" / "adpt-v1-metadata.schema.json"
FIXTURE_DIR = ROOT / "flux" / "tests" / "fixtures" / "adapters" / "metadata"
INVALID_FIXTURES = {
    FIXTURE_DIR / "missing_required_adapter_id.metadata.json": "missing required field: adapter_id"
}
VALID_FIXTURES = sorted(
    path for path in FIXTURE_DIR.glob("*.metadata.json") if path not in INVALID_FIXTURES
)


class ValidationError(Exception):
    pass


def load_json(path: Path) -> Any:
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def json_type_name(value: Any) -> str:
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, int) and not isinstance(value, bool):
        return "integer"
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return "number"
    if isinstance(value, str):
        return "string"
    if isinstance(value, list):
        return "array"
    if isinstance(value, dict):
        return "object"
    if value is None:
        return "null"
    return type(value).__name__


def check_type(value: Any, expected: str, path: str) -> None:
    actual = json_type_name(value)
    if expected == "number" and actual == "integer":
        return
    if actual != expected:
        raise ValidationError(f"{path}: expected {expected}, got {actual}")


def validate_format(value: Any, schema: dict[str, Any], path: str) -> None:
    if schema.get("format") != "date-time":
        return
    if not isinstance(value, str):
        return
    candidate = value[:-1] + "+00:00" if value.endswith("Z") else value
    try:
        datetime.fromisoformat(candidate)
    except ValueError as exc:
        raise ValidationError(f"{path}: invalid date-time") from exc


def validate(schema: dict[str, Any], value: Any, path: str = "$") -> None:
    expected_type = schema.get("type")
    if expected_type:
        check_type(value, expected_type, path)

    if "enum" in schema and value not in schema["enum"]:
        allowed = ", ".join(str(item) for item in schema["enum"])
        raise ValidationError(f"{path}: expected one of {allowed}")

    if isinstance(value, str):
        min_length = schema.get("minLength")
        if min_length is not None and len(value) < min_length:
            raise ValidationError(f"{path}: length must be >= {min_length}")
        pattern = schema.get("pattern")
        if pattern and not re.search(pattern, value):
            raise ValidationError(f"{path}: does not match pattern {pattern}")
        validate_format(value, schema, path)

    if isinstance(value, (int, float)) and not isinstance(value, bool):
        minimum = schema.get("minimum")
        maximum = schema.get("maximum")
        if minimum is not None and value < minimum:
            raise ValidationError(f"{path}: must be >= {minimum}")
        if maximum is not None and value > maximum:
            raise ValidationError(f"{path}: must be <= {maximum}")

    if isinstance(value, list):
        min_items = schema.get("minItems")
        if min_items is not None and len(value) < min_items:
            raise ValidationError(f"{path}: item count must be >= {min_items}")
        item_schema = schema.get("items")
        if item_schema:
            for index, item in enumerate(value):
                validate(item_schema, item, f"{path}[{index}]")

    if isinstance(value, dict):
        required = schema.get("required", [])
        for key in required:
            if key not in value:
                raise ValidationError(f"{path}: missing required field: {key}")

        properties = schema.get("properties", {})
        if schema.get("additionalProperties") is False:
            for key in value:
                if key not in properties:
                    raise ValidationError(f"{path}: unexpected field: {key}")

        for key, property_schema in properties.items():
            if key in value:
                validate(property_schema, value[key], f"{path}.{key}")


def main() -> int:
    schema = load_json(SCHEMA_PATH)

    for path in VALID_FIXTURES:
        validate(schema, load_json(path))
        print(f"ok valid {path.relative_to(ROOT)}")

    for path, expected_error in INVALID_FIXTURES.items():
        try:
            validate(schema, load_json(path))
        except ValidationError as exc:
            message = str(exc)
            if expected_error not in message:
                print(
                    f"unexpected error for {path.relative_to(ROOT)}: {message}",
                    file=sys.stderr,
                )
                return 1
            print(f"ok invalid {path.relative_to(ROOT)}: {message}")
        else:
            print(f"expected invalid fixture to fail: {path.relative_to(ROOT)}", file=sys.stderr)
            return 1

    print("adpt metadata schema fixtures ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
