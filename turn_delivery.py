"""Entrega local de informes a partir de resultados registrados del turno."""

import json
from pathlib import Path

from attachment_actions import parse_attachment_save
from folder_inventory import PATH
from read_tools import project_text_for_model


REPORT_FORMAT = {"type": "object", "required": ["estado", "informe"], "properties": {
    "estado": {"type": "string", "enum": ["listo", "faltan_datos", "sin_guardado"]},
    "informe": {"type": "string"},
}, "additionalProperties": False}

REPORT_SOURCES = {
    "web_fetch", "read_local_text", "read_project_file", "inspect_local_files", "rank_local_files",
    "calculate", "iniciar_proceso", "consultar_proceso",
}


def report_target(request):
    intent = parse_attachment_save(request)
    if not intent or not intent["markdown"] or intent["memory"]:
        return None
    paths = {Path(first or second) for first, second in PATH.findall(request)}
    markdown = [path for path in paths if path.is_absolute() and path.suffix.lower() == ".md"]
    return markdown[0] if len(markdown) == 1 else None


def report_evidence(steps):
    observations = {}
    for step in steps:
        name = step["tool"]
        if name not in REPORT_SOURCES or step["status"] not in {"respuesta recibida", "registro comprobado"}:
            continue
        raw = step.get("result") or ""
        if not raw.strip():
            continue
        try:
            data = json.loads(project_text_for_model(raw) or raw)
        except (ValueError, RecursionError):
            data = None
        if isinstance(data, dict) and isinstance(data.get("contenido"), str):
            source = data.get("url") or data.get("archivo")
            key = (name, source, data.get("inicio"))
            observations.pop(key, None)
            observations[key] = {"herramienta": name, "fuente": source,
                "parcial": bool(data.get("parcial") or data.get("truncado") or len(data["contenido"]) > 1600),
                "contenido": data["contenido"][:1600]}
        else:
            observations[name, raw] = {"herramienta": name, "resultado": raw[:1600], "parcial": len(raw) > 1600}
    return list(observations.values())[-4:]


def report_draft(content):
    try:
        result = json.loads(content or "")
    except (ValueError, RecursionError):
        return "", ""
    if not isinstance(result, dict) or not isinstance(result.get("informe"), str):
        return "", ""
    state, text = result.get("estado"), result["informe"].strip()
    if state not in ("listo", "faltan_datos", "sin_guardado") or not text:
        return "", ""
    return state, text
