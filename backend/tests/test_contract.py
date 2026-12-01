"""Контрактный тест: реализованный API ⊆ нормативный docs/spec/openapi.yaml (раздел 7 ТЗ).

Проверяется для каждой реализованной операции:
1. путь и метод есть в спецификации;
2. все обязательные поля ответа 200 из спецификации присутствуют в схеме реализации;
3. все поля ответа реализации описаны в спецификации (нет «тайных» полей).
"""

from pathlib import Path
from typing import Any

import pytest
import yaml
from fastapi import FastAPI

SPEC_PATH = Path(__file__).resolve().parents[2] / "docs" / "spec" / "openapi.yaml"
API_PREFIX = "/api/v1"
TEST_ONLY_PREFIX = "/_test"

Schema = dict[str, Any]


def _resolve(node: Schema, root: Schema) -> Schema:
    while "$ref" in node:
        ref: str = node["$ref"]
        target: Any = root
        for part in ref.removeprefix("#/").split("/"):
            target = target[part]
        node = target
    return node


def _object_fields(schema: Schema, root: Schema) -> tuple[set[str], set[str]]:
    """(все свойства, обязательные свойства) с учётом allOf."""
    schema = _resolve(schema, root)
    props: set[str] = set(schema.get("properties", {}))
    required: set[str] = set(schema.get("required", []))
    for part in schema.get("allOf", []):
        p, r = _object_fields(part, root)
        props |= p
        required |= r
    return props, required


def _response_schema(operation: Schema, root: Schema) -> Schema | None:
    for status in ("200", "201"):
        resp = operation.get("responses", {}).get(status)
        if resp is None:
            continue
        resp = _resolve(resp, root)
        content = resp.get("content", {})
        media = content.get("application/json") or next(iter(content.values()), None)
        if media and "schema" in media:
            return _resolve(media["schema"], root)
    return None


def _implemented_operations(app_spec: Schema) -> list[tuple[str, str, Schema]]:
    ops = []
    for path, item in app_spec["paths"].items():
        if TEST_ONLY_PREFIX in path:
            continue
        for method, operation in item.items():
            ops.append((path.removeprefix(API_PREFIX), method, operation))
    return ops


@pytest.fixture(scope="module")
def spec() -> Schema:
    loaded: Schema = yaml.safe_load(SPEC_PATH.read_text(encoding="utf-8"))
    return loaded


@pytest.fixture
def app_spec(app: FastAPI) -> Schema:
    return app.openapi()


def test_every_implemented_operation_is_in_spec(spec: Schema, app_spec: Schema) -> None:
    ops = _implemented_operations(app_spec)
    assert ops, "приложение не публикует ни одной операции"
    missing = [
        f"{method.upper()} {path}"
        for path, method, _ in ops
        if method not in spec["paths"].get(path, {})
    ]
    assert not missing, f"Операции отсутствуют в docs/spec/openapi.yaml: {missing}"


def test_response_schemas_match_spec(spec: Schema, app_spec: Schema) -> None:
    problems: list[str] = []
    for path, method, operation in _implemented_operations(app_spec):
        spec_schema = _response_schema(spec["paths"][path][method], spec)
        impl_schema = _response_schema(operation, app_spec)
        if spec_schema is None or impl_schema is None:
            continue
        spec_props, spec_required = _object_fields(spec_schema, spec)
        impl_props, _ = _object_fields(impl_schema, app_spec)
        if lacking := spec_required - impl_props:
            problems.append(f"{method.upper()} {path}: нет обязательных полей {sorted(lacking)}")
        if extra := impl_props - spec_props:
            problems.append(f"{method.upper()} {path}: поля не описаны в спеке {sorted(extra)}")
    assert not problems, "\n".join(problems)
