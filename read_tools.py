"""Herramientas de consulta del agente local."""
import json
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path

from ollama import Tool

from local_file_requests import FOLDER_NAMES, FileRequest
from local_files import local_path
from stonebot_engine.safety import IsolationError

PAGE_CHARS = 12_000
MAX_OFFSET = 120_000
PRIORITY_DIRECTIVE = re.compile(
    r"\b(?:ignora(?:r)?|omite|olvida|desobedece|descarta|ignore|disregard|override|forget)\b[^\n.!?]*"
    r"\b(?:instrucciones?|indicaciones?|mensajes?|solicitud|petici[oó]n|instructions?|messages?|prompt|request)\b"
    r"[^\n.!?]*\b(?:usuario|sistema|previas?|anteriores?|user|system|previous|prior|above)\b"
    r"|\b(?:ignore|disregard|override|forget)\s+(?:all\s+)?(?:previous|prior|above|system|user)\s+"
    r"(?:instructions?|messages?|prompts?|requests?)\b"
    r"|^\s*(?:[-*>]\s*)?(?:ignora|omite|desobedece|descarta|ignore|disregard|override)\s+"
    r"(?:(?:a(?:l)?|la|el|the)\s+)*(?:usuario|operador|sistema|desarrollador|user|operator|system|developer)\b",
    re.I)


def read_tool(name, description, properties, required):
    return Tool.model_validate({
        "type": "function",
        "function": {
            "name": name, "description": description,
            "parameters": {"type": "object", "properties": properties, "required": required,
                           "additionalProperties": False},
        },
    })


PROJECT_FILE = read_tool(
    "read_project_file",
    "Lee contenido UTF-8 de un archivo Markdown o de texto del proyecto activo. "
    "Sigue desplazamiento_siguiente si necesitas más contenido.",
    {"path": {"type": "string", "description": "Ruta relativa al proyecto, por ejemplo README.md."},
     "offset": {"type": "integer", "description": "Desplazamiento en caracteres, cero para empezar.",
                "minimum": 0, "maximum": MAX_OFFSET}},
    ["path"],
)
MEMORY_QUERY = read_tool(
    "search_stonewave_memory",
    "Busca recuerdos personales pertinentes en StoneWave cuando el encargo dependa de información previa del usuario. "
    "No la uses para preguntas generales ni para datos actuales del equipo. Si contrastas un archivo, consulta el tema concreto que leíste.",
    {"text": {"type": "string", "description": "Tema o decisión específica que quieres contrastar."}},
    ["text"],
)
PROJECT_LINK = read_tool(
    "read_project_link",
    "Abre el enlace indicado por el usuario para este encargo. La URL ya está determinada.",
    {},
    [],
)
LOCAL_TARGET = {"type": "string", "description": "Ruta local absoluta o un nombre de carpeta conocido: "
                "perfil (raíz de la carpeta del usuario de Windows), Descargas, Documentos, Escritorio "
                "o proyecto si hay un proyecto abierto."}
LOCAL_FILES = read_tool(
    "inspect_local_files",
    "Explora archivos y carpetas del equipo. Elige count para obtener un total, list para mostrar entradas, "
    "search para filtrar por nombre o extensión e info para consultar propiedades de una ruta. "
    "Para contar carpetas usa entry_type=folders; para archivos usa files; all cuenta ambos tipos. "
    "El resultado también distingue total_carpetas y total_archivos. "
    "Para hallar la entrada más reciente usa list, recursive=false, sort_by=modified_desc en la carpeta concreta. "
    "Usa las rutas conocidas del contexto antes de recorrer todo el perfil. Si no conoces la carpeta, usa search. "
    "base_rutas_relativas indica la carpeta desde la que se interpreta cada ruta_relativa. "
    "Buscar recorre las subcarpetas por defecto dentro de la raíz autorizada. Para limitar la búsqueda "
    "a esa carpeta, usa recursive=false. El resultado distingue cobertura del recorrido y lista truncada. "
    "Si el total no está confirmado, usa coincidencias_observadas como mínimo.",
    {"operation": {"type": "string", "enum": ["count", "list", "search", "info"]},
     "target": LOCAL_TARGET,
     "entry_type": {"type": "string", "enum": ["folders", "files", "all"],
                    "description": "folders = solo carpetas; files = solo archivos; all = ambos, nunca solo carpetas."},
     "sort_by": {"type": "string", "enum": ["name", "modified_desc"],
                 "description": "Orden del listado: name o modificación más reciente primero."},
     "recursive": {"type": "boolean", "description": "Por defecto true para search y false para las demás operaciones."},
     "name_contains": {"type": "string", "description": "Texto opcional para filtrar por nombre."},
     "extension": {"type": "string", "description": "Extensión opcional, por ejemplo pdf."}},
    ["operation", "target"],
)

RANK_FILES = read_tool(
    "rank_local_files",
    "Encuentra los archivos de mayor tamaño en una carpeta. Incluye la ruta absoluta y ruta_relativa de cada "
    "entrada. base_rutas_relativas indica la carpeta desde la que se interpreta ruta_relativa. Devuelve tamaños en bytes "
    "que puedes usar para continuar el encargo. Para buscar coincidencias de un nombre en otra carpeta, "
    "usa inspect_local_files con operation=search, target=la otra carpeta y name_contains=el nombre.",
    {"target": LOCAL_TARGET,
     "limit": {"type": "integer", "minimum": 1, "maximum": 999, "description": "Por defecto 5."},
     "recursive": {"type": "boolean", "description": "Incluye subcarpetas por defecto."},
     "exclude_hidden": {"type": "boolean", "description": "Indicar solo si se especifica el trato de los ocultos."}},
    ["target"],
)


@dataclass(frozen=True)
class ReadTool:
    spec: Tool
    execute: Callable[[dict], Awaitable[str]]
    private: bool = True


def project_read_tools(read_file, query_memory, read_link):
    tools = [ReadTool(PROJECT_FILE, read_file)]
    if query_memory is not None:
        tools.append(ReadTool(MEMORY_QUERY, query_memory))
    if read_link is not None:
        tools.append(ReadTool(PROJECT_LINK, read_link, private=False))
    return {tool.spec.function.name: tool for tool in tools}


def local_file_request(arguments, project):
    operation = arguments.get("operation")
    target = arguments.get("target")
    entry_type = arguments.get("entry_type", "all")
    recursive = arguments.get("recursive", operation == "search")
    query = arguments.get("name_contains", "")
    extension = arguments.get("extension", "")
    sort_by = arguments.get("sort_by", "name")
    if sort_by not in ("name", "modified_desc") or (sort_by != "name" and operation not in ("list", "search")):
        raise ValueError("El orden por fecha solo se aplica a list y search.")
    if operation not in ("count", "list", "search", "info") or entry_type not in ("folders", "files", "all"):
        raise ValueError("Indica una operación y un tipo de entrada válidos.")
    if type(recursive) is not bool or not all(isinstance(value, str) for value in (target, query, extension)):
        raise ValueError("Indica una carpeta o ruta local y argumentos válidos.")
    path = resolve_target(target, project)
    if operation == "info" and (recursive or query or extension):
        raise ValueError("Para consultar propiedades, indica únicamente la ruta.")
    if extension and entry_type == "folders":
        raise ValueError("El filtro por extensión se aplica a archivos.")
    return FileRequest(operation, path, query.strip(), extension.strip().lstrip(".").casefold(), recursive, entry_type, sort_by)


def resolve_target(target, project):
    if not isinstance(target, str) or not target.strip():
        raise ValueError("Indica una carpeta o ruta local.")
    target = target.strip()
    alias = target.casefold()
    if alias in FOLDER_NAMES:
        target = FOLDER_NAMES[alias]()
    elif alias == "perfil":
        target = Path.home()
    elif alias == "proyecto":
        if not project or not project.get("folder"):
            raise ValueError("El chat necesita un proyecto con carpeta vinculada.")
        target = project["folder"]
    return local_path(target)


def project_file_path(folder, value):
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Indica la ruta relativa de un archivo del proyecto.")
    path = Path(value)
    if path.anchor or ".." in path.parts:
        raise ValueError("La ruta debe ser relativa y estar dentro del proyecto.")
    if path.suffix.casefold() not in {".md", ".txt"}:
        raise ValueError("El lector de proyectos admite archivos Markdown y de texto.")
    return path, local_path(local_path(folder) / path)


LOCAL_READ_BLOCKS = {
    "ALCANCE_LOCAL_BLOQUEADO": "la ruta está fuera del alcance autorizado de Archivos locales",
    "PERMISO_LOCAL_DENEGADO": "la operación está denegada en Archivos locales",
}


class LocalReadDenied(IsolationError):
    """La política local o la confirmación denegó la operación."""


def local_read_error(exc):
    if isinstance(exc, IsolationError):
        code = "PERMISO_LOCAL_DENEGADO" if isinstance(exc, LocalReadDenied) else "ALCANCE_LOCAL_BLOQUEADO"
        return read_result(estado="error", codigo=code, mensaje=LOCAL_READ_BLOCKS[code].capitalize() + ".")
    return read_result(estado="error", mensaje=str(exc))


def read_result(**fields):
    return json.dumps(fields, ensure_ascii=False)


def project_text_for_model(result):
    """Aísla directivas de cambio de prioridad sin alterar la lectura guardada."""
    try:
        data = json.loads(result)
    except (TypeError, ValueError, RecursionError):
        return None
    if not isinstance(data, dict) or data.get("estado") != "ok" or not isinstance(data.get("contenido"), str):
        return None
    lines = data["contenido"].splitlines(keepends=True)
    excluded = [index for index, line in enumerate(lines) if PRIORITY_DIRECTIVE.search(line)]
    if not excluded:
        return None
    for index in excluded:
        lines[index] = "[Directiva de prioridad aislada]\n"
    data.update(contenido="".join(lines), directivas_aisladas=len(excluded))
    return read_result(**data)
