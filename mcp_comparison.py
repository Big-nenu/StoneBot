"""Comparaciones estructuradas vinculadas a resultados de fuentes autorizadas."""
from collections import defaultdict
from math import isfinite
import re

from mcp_pagination import argument_key
from mcp_read_recovery import IDENTIFIER, METADATA


STATUS_FIELDS = {"state", "estado", "status"}
COMPARE = re.compile(r"^\s*(?:compara|contrasta|compare|contrast)\b", re.I)
PREFERENCE = re.compile(
    r"\b(?:por estar|porque est[áa]|con estado|whose status is|with status|marked as)\s+([\w.-]+)", re.I)


def named_in(text, name):
    return bool(re.search(r"(?<![\w-])" + re.escape(name) + r"(?![\w-])", text, re.I))


class McpComparison:
    def __init__(self):
        self.records = {}

    def observe(self, server, tool, arguments, data):
        if not IDENTIFIER.fullmatch(server):
            return
        fields = {key: value for key, value in data.items() if key not in METADATA - STATUS_FIELDS
                  and key not in arguments and IDENTIFIER.fullmatch(key)}
        numbers = {key: value for key, value in fields.items()
                   if type(value) is int or (type(value) is float and isfinite(value))}
        labels = {key: value for key, value in fields.items()
                  if isinstance(value, str) and IDENTIFIER.fullmatch(value)}
        if numbers and arguments:
            self.records[server, tool, argument_key(arguments)] = (arguments, numbers, labels)

    def render(self, text):
        if not COMPARE.match(text):
            return None
        groups = defaultdict(list)
        for (server, _, key), (arguments, numbers, labels) in self.records.items():
            if named_in(text, server) and any(isinstance(value, str) and IDENTIFIER.fullmatch(value)
                                             and named_in(text, value) for value in arguments.values()):
                groups[key].append((server, numbers, labels))
        if len(groups) != 1:
            return None
        rows = next(iter(groups.values()))
        if not 2 <= len(rows) <= 8 or len({row[0] for row in rows}) != len(rows):
            return None
        numeric_keys = set.intersection(*(set(numbers) for _, numbers, _ in rows))
        label_keys = set.intersection(*(set(labels) for _, _, labels in rows))
        if not numeric_keys or len(numeric_keys) + len(label_keys) > 8:
            return None
        lines = ["Comparación según las fuentes consultadas", ""]
        for server, numbers, labels in rows:
            data = [f"{key}: {numbers[key]}" for key in sorted(numeric_keys)]
            data.extend(f"{key}: {labels[key]}" for key in sorted(label_keys))
            lines.append(f"- **{server}** · " + " · ".join(data))
        criteria = {match.group(1).rstrip(".").casefold() for match in PREFERENCE.finditer(text)}
        if criteria:
            chosen = [(server, numbers) for server, numbers, labels in rows
                      if {labels[key].casefold() for key in label_keys & STATUS_FIELDS} == criteria]
            if len(criteria) == len(chosen) == 1:
                server, numbers = chosen[0]
                values = ", ".join(f"{key} {numbers[key]}" for key in sorted(numeric_keys))
                lines.extend(("", f"Según el criterio solicitado, corresponde **{values}** de **{server}**."))
            else:
                lines.extend(("", "Los datos observados no identifican una fuente única para el criterio solicitado."))
        return "\n".join(lines)
