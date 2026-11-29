"""Arma el catálogo inicial del turno a partir de las capacidades aplicables."""

import native_files
from native_math import CALCULATE
import native_web
import process_tools
from mcp_permissions import safe_read
from read_tools import MEMORY_QUERY, ReadTool
from tool_loop import TurnTools


def native_tools(*, general_local, selected_web, exact_web, edit, read_text, read_memory=None):
    """Reúne las herramientas nativas y los lectores que registra el turno."""
    web_specs = ([native_web.FETCH] if exact_web else
                 [native_web.FETCH, native_web.SEARCH] if general_local or selected_web else [])
    specs = list(web_specs)
    reads = {}
    if general_local:
        specs.append(CALCULATE)
        reads[native_files.READ.function.name] = ReadTool(native_files.READ, read_text)
    if edit:
        specs.append(native_files.EDIT)
    if general_local and read_memory is not None:
        reads[MEMORY_QUERY.function.name] = ReadTool(MEMORY_QUERY, read_memory)
    return specs, reads, {tool.function.name for tool in web_specs}


def build_turn_catalog(specs, aliases, *, external, memory_tools):
    """Conserva la validación del esquema original de cada fuente MCP."""
    def contract(name):
        entry = external.get(name) or memory_tools.get(name)
        if entry:
            tool = entry[2]
            return tool.inputSchema, ("cursor",) if name in external and safe_read(tool) else ()
        return None, ("cursor",) if name == process_tools.MANAGE else ()

    return TurnTools(specs, aliases, contract)
