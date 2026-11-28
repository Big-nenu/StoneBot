"""Límites verificables para corregir una lectura MCP sin datos."""
import re

from mcp_pagination import CURSOR_FIELDS, NEXT_FIELDS, argument_key, is_cursor
from tool_validation import InvalidToolArguments, validate_arguments
from turn_budget import SCOPE_FIELDS


METADATA = set(NEXT_FIELDS) | CURSOR_FIELDS | {
    "estado", "status", "cobertura", "observacion", "truncado", "truncated", "parcial", "partial",
    "isPartial", "hasMore", "has_more", "total", "count",
}
OK = {"ok", "success", "completed", "respuesta recibida"}
IDENTIFIER = re.compile(r"[\w.-]{1,128}")
FIXED_SCOPE = SCOPE_FIELDS | {"scope", "area", "namespace", "tenant", "project", "project_id",
                              "server", "collection", "coleccion", "filter", "limit"}


def empty_read(data, arguments):
    """Una respuesta estructurada vacía solo describe la consulta que la produjo."""
    if not isinstance(data, dict):
        return False
    if any(data.get(key) is True for key in ("truncated", "truncado", "partial", "parcial", "hasMore", "has_more", "isPartial")):
        return False
    if any(data.get(key) not in (None, "") for key in NEXT_FIELDS):
        return False
    for key, value in data.items():
        if key in {"status", "estado"} and value not in (None, "", *OK):
            return False
        if key in {"total", "count"} and value not in (None, 0):
            return False
        if key in METADATA or (key in arguments and type(value) is type(arguments[key]) and value == arguments[key]):
            continue
        if value is not None and value not in ("", [], {}):
            return False
    return True


def same_scope_correction(previous, proposed, schema, user_text):
    changes = [key for key in previous.keys() | proposed.keys()
               if key not in previous or key not in proposed or argument_key(previous[key]) != argument_key(proposed[key])]
    if len(changes) != 1:
        return False
    field, = changes
    properties = schema.get("properties", {})
    if (not isinstance(properties, dict) or field not in properties or field not in previous
            or field.casefold() in FIXED_SCOPE):
        return False
    definition = properties[field]
    if not isinstance(definition, dict):
        return False
    old = previous[field]
    if field in CURSOR_FIELDS and "default" in definition:
        default = definition["default"]
        return (argument_key(old) != argument_key(default)
                and (field not in proposed or argument_key(proposed[field]) == argument_key(default)))
    new = proposed.get(field)
    if not (isinstance(old, str) and isinstance(new, str) and IDENTIFIER.fullmatch(old)
            and IDENTIFIER.fullmatch(new) and old in re.split(r"[-.]", new)):
        return False
    return bool(re.search(r"(?<![\w.-])" + re.escape(new) + r"(?![\w-]|\.[\w])", user_text))


def scope_corrections(previous, schema, user_text, page_goal):
    """Propone únicamente argumentos trazables al pedido o al inicio declarado."""
    properties = schema.get("properties", {})
    if not isinstance(properties, dict):
        return
    literals = {match.group() for match in IDENTIFIER.finditer(user_text)}
    token_supplied = re.search(r"\b(?:cursor|token)\b", user_text, re.I)
    for field, old in previous.items():
        definition = properties.get(field, {})
        if not isinstance(definition, dict):
            continue
        if field in CURSOR_FIELDS:
            if not page_goal or token_supplied or not is_cursor(definition.get("default")):
                continue
            values = (definition["default"],)
        elif isinstance(old, str) and IDENTIFIER.fullmatch(old):
            values = (value for value in literals if value != old and old in re.split(r"[-.]", value))
        else:
            continue
        for value in values:
            proposed = {**previous, field: value}
            if not same_scope_correction(previous, proposed, schema, user_text):
                continue
            try:
                validate_arguments(schema, proposed)
            except InvalidToolArguments:
                continue
            yield proposed


def observed_literal_correction(previous, observed, schema, user_text, data):
    """Concilia separadores omitidos solo después de recibir la lectura literal."""
    if previous.keys() != observed.keys():
        return False
    changes = [key for key in previous if argument_key(previous[key]) != argument_key(observed[key])]
    if len(changes) != 1:
        return False
    field, = changes
    properties = schema.get("properties", {})
    if (not isinstance(properties, dict) or field not in properties
            or field in CURSOR_FIELDS or field.casefold() in FIXED_SCOPE):
        return False
    old, new = previous[field], observed[field]
    if not (isinstance(old, str) and isinstance(new, str) and IDENTIFIER.fullmatch(old)
            and IDENTIFIER.fullmatch(new) and re.fullmatch(r"\w+", old)
            and old == re.sub(r"[-.]", "", new) and data.get(field, new) == new):
        return False
    literals = set(re.findall(r"(?<![\w.-])\w+(?:[.-]\w+)*(?![\w-]|\.[\w])", user_text))
    return old not in literals and {value for value in literals if re.sub(r"[-.]", "", value) == old} == {new}


class EmptyMcpReads:
    def __init__(self):
        self.pending = {}

    def observe(self, name, arguments, schema, user_text, *, empty, observed_data=None):
        key = (name, argument_key(arguments))
        if empty:
            self.pending[key] = dict(arguments)
            return
        for candidate, original in list(self.pending.items()):
            if candidate[0] != name:
                continue
            if (candidate == key or same_scope_correction(original, arguments, schema, user_text)
                    or (observed_data is not None
                        and observed_literal_correction(original, arguments, schema, user_text, observed_data))):
                del self.pending[candidate]

    def unique_correction(self, name, schema, user_text, page_goal):
        originals = [original for (tool, _), original in self.pending.items() if tool == name]
        if len(originals) != 1:
            return None
        corrections = list(scope_corrections(originals[0], schema, user_text, page_goal))
        return corrections[0] if len(corrections) == 1 else None
