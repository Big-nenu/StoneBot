"""Decisión explícita de qué capacidades ofrece un turno de chat.

Antes, estas decisiones estaban mezcladas con la construcción del catálogo
dentro de ``Worker.chat_with_tools``. Aquí son una función pura sobre hechos
ya calculados, así que se pueden leer, probar en tabla y cambiar en un solo
lugar. No decide cuáles herramientas existen: solo qué familias entran en el turno.
"""
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, replace


@dataclass(frozen=True)
class RouteFacts:
    """Hechos del turno. Todos se calculan antes; ninguno hace consultas externas."""
    ordinary_turn: bool          # chat normal: sin tarea, /aprender, guardado ni adjuntos
    source: str | None           # fuente elegida: web, mcp, memoria, archivos, enlace…
    workspace: bool              # carpeta de trabajo de la CLI
    cloud: bool                  # proveedor en la nube
    mcp_pool: bool               # el pool es un McpPool
    project_scoped: bool         # proyecto con carpeta o continuidad
    private_state: bool          # ya se leyeron datos privados o actividad de StoneWave
    protected_resume: bool       # reanudación de un encargo protegido
    local_read: bool             # petición de lectura local con MCP
    web_link: bool               # el turno trae un enlace web
    mentions_mcp: bool           # el texto menciona MCP o una fuente MCP
    asks_memory: bool            # el texto pide memoria
    asks_external_tools: bool    # el texto pide herramientas externas
    has_task: bool               # hay una tarea guardada en curso
    task_mentions_mcp: bool      # el objetivo de la tarea menciona MCP
    learn: bool                  # /aprender
    attachment_context: bool     # turno con adjuntos
    save_markdown_target: bool   # guardado en Markdown con ruta indicada
    discovery_setting: str | None  # STONEBOT_DISCOVER_MCP


@dataclass(frozen=True)
class Route:
    web_tools_only: bool
    ordinary_local: bool
    general_local: bool
    offer_local_files: bool
    external_requested: bool
    memory_requested: bool
    can_select_source: bool

    def with_external(self, external_requested):
        return replace(self, external_requested=external_requested)


async def decide(facts: RouteFacts, verify_local: Callable[[], Awaitable[bool]]) -> Route:
    """``verify_local`` solo se consulta si el resto de condiciones ya se cumple."""
    f = facts
    web_tools_only = f.web_link or f.source == "web"
    explicit_memory = f.ordinary_turn and f.asks_memory
    ordinary_local = (f.ordinary_turn and f.source is None and not f.cloud and f.mcp_pool
                      and (f.workspace or not (f.local_read or explicit_memory or f.mentions_mcp))
                      and not f.project_scoped and not f.private_state and not f.protected_resume
                      and await verify_local())
    general_local = ordinary_local and not web_tools_only
    task_files = f.has_task and not f.task_mentions_mcp
    offer_local_files = not f.cloud and (f.attachment_context or task_files or (
        f.ordinary_turn and not web_tools_only and f.source in (None, "memoria", "archivos")
        and (f.workspace or not f.mentions_mcp)))
    external_requested = not f.workspace and (
        f.web_link or f.has_task or f.learn or f.save_markdown_target or f.local_read
        or f.source in ("web", "mcp")
        or (f.ordinary_turn and f.source is None and not general_local and f.asks_external_tools))
    memory_requested = (not f.workspace and f.ordinary_turn and not external_requested
                        and (f.source == "memoria" or f.asks_memory))
    can_select_source = (not f.workspace and f.ordinary_turn and f.source is None and not general_local
                         and not external_requested and not memory_requested)
    return Route(web_tools_only, ordinary_local, general_local, offer_local_files, external_requested,
                 memory_requested, can_select_source)


def can_start_task(facts: RouteFacts, route: Route, can_save_task: bool) -> bool:
    """Un encargo largo de solo lectura puede convertirse en tarea guardada."""
    return (facts.ordinary_turn and not route.web_tools_only and not facts.local_read
            and (route.external_requested or route.general_local) and can_save_task)


def discover_mcp(facts: RouteFacts, route: Route) -> bool:
    """El modelo puede descubrir servidores MCP bajo demanda."""
    setting = facts.discovery_setting
    return (not facts.workspace and facts.ordinary_turn
            and (setting == "1" or (route.general_local and setting != "0"))
            and not facts.cloud and not facts.private_state and not facts.local_read
            and not route.web_tools_only and not route.memory_requested
            and not facts.project_scoped and not facts.protected_resume
            and facts.source in (None, "mcp") and facts.mcp_pool)
