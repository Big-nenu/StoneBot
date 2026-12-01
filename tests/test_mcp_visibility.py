"""Regresiones de descubrimiento MCP con el mismo Worker de CLI y Desktop."""
import asyncio
import hashlib
import json
import os
import sys
from contextlib import asynccontextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from mcp.types import Tool, ToolAnnotations
from ollama import Message

from ai_provider import AISettings
from mcp_permissions import independent_read_requests
from mcp_pagination import requested_page
from mcp_pool import McpPool
from mcp_read_recovery import EmptyMcpReads, empty_read, same_scope_correction
from mcp_visibility import DISCOVER, McpVisibility
from turn_budget import BudgetLimits, TurnBudget
from turn_events import NullEvents
from turn_worker import Worker


SERVER = {"enabled": True, "transport": "stdio", "command": sys.executable, "args": [], "read_tools": []}
DISCOVER_NAME = DISCOVER.function.name
MESSAGES = [{"role": "system", "content": "Prueba"}, {"role": "user", "content": "Consulta el catálogo Sierra."}]


def tool(name, **kwargs):
    return Tool(name=name, inputSchema={"type": "object", "additionalProperties": False}, **kwargs)


def response(*calls, final=""):
    return SimpleNamespace(message=Message(role="assistant", content=final,
                           tool_calls=[{"function": {"name": name, "arguments": args}} for name, args in calls]))


class Approvals(NullEvents):
    def __init__(self):
        self.confirmations = []

    async def confirm(self, request):
        self.confirmations.append((request["server"], request["tool"], request["arguments"]))
        request["approved"] = request["tool"] == "autorizar"


async def test_shared_worker():
    events = Approvals()
    session = SimpleNamespace(list_tools=AsyncMock(return_value=SimpleNamespace(
        tools=[tool("autorizar"), tool("denegar"), tool("oculta"), tool("medir", description="C:\\datos privados")],
        nextCursor=None)), call_tool=AsyncMock(return_value=SimpleNamespace(
            content=[SimpleNamespace(type="text", text="dato de prueba")], structuredContent=None, isError=False)))

    @asynccontextmanager
    async def open_session(name, cfg, **kwargs):
        yield session

    pool = McpPool(open_session=open_session)
    sources = {"sierra": {**SERVER, "disabled_tools": ["oculta"]}, "privado": {**SERVER, "enabled": False}}
    aliases = {}

    async def chat(**kwargs):
        names = [item.__name__ if callable(item) else item.function.name for item in kwargs["tools"]]
        system = kwargs["messages"][0]["content"]
        assert "privado" not in system and "C:\\datos privados" not in str(kwargs["tools"])
        assert all("oculta" not in name for name in names)
        if len(kwargs["messages"]) > 4:
            assert not names
            return response(final="Revisado.")
        assert DISCOVER_NAME in names
        aliases.update({name.split("_")[2]: name for name in names if name.startswith("mcp_sierra_")})
        if len(kwargs["messages"]) == 2:
            return response((DISCOVER_NAME, {"servidor": "sierra"}))
        if len(kwargs["messages"]) == 4:
            assert session.call_tool.await_count == 0 and not events.confirmations
            return response((aliases["autorizar"], {}), (aliases["denegar"], {}), (aliases["medir"], {}))

    try:
        with (patch.dict("os.environ", {"STONEBOT_DISCOVER_MCP": "1"}),
              patch("turn_worker.load_servers", return_value=sources),
              patch("turn_worker.requests_external_tools", return_value=False)):
            worker = Worker([], pool=pool, events=events)
            worker.local_ollama = True
            assert await worker.chat_with_tools(SimpleNamespace(chat=chat), list(MESSAGES), {}) == "Revisado."
            assert events.confirmations == [("sierra", "autorizar", {}), ("sierra", "denegar", {})]
            session.call_tool.assert_awaited_once_with("autorizar", {})
            session.list_tools.assert_awaited_once()

            client = SimpleNamespace(chat=AsyncMock(return_value=response(final="Directo.")))
            with patch.dict("os.environ", {"STONEBOT_DISCOVER_MCP": "0"}):
                assert await worker.chat_with_tools(client, list(MESSAGES), {}) == "Directo."
            assert DISCOVER not in client.chat.await_args.kwargs["tools"]
            disabled_names = {tool.function.name for tool in client.chat.await_args.kwargs["tools"]}
            assert {"read_local_text", "web_search"} <= disabled_names
            assert not any(name.startswith("mcp_") for name in disabled_names)

            for settings in (AISettings("ollama", "no-verificado"), AISettings("openrouter", "simulado")):
                worker = Worker([], pool=pool, ai=settings)
                worker.local_ollama = False
                assert await worker.chat_with_tools(client, list(MESSAGES), {}) == "Directo."
                assert DISCOVER not in client.chat.await_args.kwargs["tools"]
            session.list_tools.assert_awaited_once()

            worker = Worker([], pool=pool)
            worker.local_ollama = True
            calls = [response(("inspect_local_files", {"target": "prueba"}), (aliases["autorizar"], {})),
                     response(final="Lista.")]
            client = SimpleNamespace(chat=AsyncMock(side_effect=calls))
            with patch.object(worker, "inspect_local_files", new=AsyncMock(return_value='{"estado":"ok"}')):
                assert await worker.chat_with_tools(client, list(MESSAGES), {}) == "Lista."
            assert all(getattr(spec, "function", None) != DISCOVER.function
                       for spec in client.chat.await_args.kwargs["tools"])
            session.call_tool.assert_awaited_once()
    finally:
        pool.close()


async def test_default_local_catalog():
    """Sin clasificar el lenguaje, el modelo puede elegir una capacidad real."""
    schema = {"type": "object", "properties": {"query": {"type": "string"}},
              "required": ["query"], "additionalProperties": False}
    search = Tool(name="web_search_exa", inputSchema=schema,
                  annotations=ToolAnnotations(readOnlyHint=True))
    session = SimpleNamespace(list_tools=AsyncMock(return_value=SimpleNamespace(
        tools=[search], nextCursor=None)), call_tool=AsyncMock(return_value=SimpleNamespace(
            content=[SimpleNamespace(type="text", text="Noticia observada")],
            structuredContent=None, isError=False)))

    @asynccontextmanager
    async def open_session(*args, **kwargs):
        yield session

    pool = McpPool(open_session=open_session)
    memory = SimpleNamespace(entries=AsyncMock(side_effect=AssertionError("No abrir memoria al preparar el catálogo")),
                             call=AsyncMock(return_value="Recuerdo privado"))
    try:
        with patch.dict(os.environ, {}):
            os.environ.pop("STONEBOT_DISCOVER_MCP", None)
            config = {"sierra": {**SERVER, "read_tools": ["web_search_exa"]}}
            with patch("turn_worker.load_servers", return_value=config):
                for question in ("Hola.", "¿Y qué novedades hay de eso?", "Busca información en internet."):
                    messages = [MESSAGES[0], {"role": "user", "content": question}]
                    worker = Worker(messages, pool=pool, memory=memory)
                    worker.local_ollama = True
                    calls = []

                    async def chat(**kwargs):
                        names = {item.function.name for item in kwargs["tools"]}
                        calls.append(names)
                        if len(calls) == 1:
                            assert {"inspect_local_files", "search_stonewave_memory", DISCOVER_NAME} <= names
                            assert "elegir_fuente" not in names and "inject_memory" not in names
                            alias, = [name for name in names if name.startswith("mcp_sierra_web_search_exa_")]
                            return (response(final="Hola.") if question == "Hola." else
                                    response((alias, {"query": "novedades"})))
                        return response(final="Noticia observada.")

                    result = await worker.chat_with_tools(SimpleNamespace(chat=chat), list(messages), {})
                    assert result == ("Hola." if question == "Hola." else "Noticia observada.")
                    assert len(calls) == (1 if question == "Hola." else 2)
                assert session.call_tool.await_count == 2
                memory.entries.assert_not_awaited()
                # Solo el resumen inicial del Plan 3; ninguna otra consulta a StoneWave.
                assert {call.args[0] for call in memory.call.await_args_list} == {"get_context"}
                memory.call.reset_mock()

                messages = [MESSAGES[0], {"role": "user", "content": "¿Y qué habíamos acordado antes?"}]
                worker = Worker(messages, pool=pool, memory=memory)
                worker.local_ollama = True
                rounds = 0

                async def private_chat(**kwargs):
                    nonlocal rounds
                    rounds += 1
                    names = {item.function.name for item in kwargs["tools"]}
                    if rounds == 1:
                        alias, = [name for name in names if name.startswith("mcp_sierra_web_search_exa_")]
                        return response(("search_stonewave_memory", {"text": "acuerdo"}),
                                        (alias, {"query": "no autorizado"}))
                    assert not any(name.startswith("mcp_") or name == DISCOVER_NAME for name in names)
                    assert "Recuerdo privado" in str(kwargs["messages"])
                    return response(final="Recuerdo consultado.")

                assert await worker.chat_with_tools(SimpleNamespace(chat=private_chat), list(messages), {}) == "Recuerdo consultado."
                assert worker.private_read
                memory.call.assert_awaited_with("query_memory", text="acuerdo")
                assert session.call_tool.await_count == 2
    finally:
        pool.close()


async def test_bounded_catalog():
    @asynccontextmanager
    async def open_session(name, cfg, **kwargs):
        if name == "fallido":
            raise ConnectionError("dato privado")
        if name == "lento":
            await asyncio.sleep(10)
        definitions = [tool(f"actividad_{i:02}", annotations=ToolAnnotations(readOnlyHint=True)) for i in range(10)]
        definitions.append(Tool(name="privada", inputSchema={"enum": ["https://privado.example"]}))
        yield SimpleNamespace(list_tools=AsyncMock(return_value=SimpleNamespace(tools=definitions, nextCursor=None)))

    pool = McpPool(open_session=open_session)
    trace = []
    with patch("mcp_visibility.STARTUP_WAIT", 0.3):
        catalog = McpVisibility(pool, {key: SERVER for key in ("rapido", "fallido", "lento")},
                                lambda event, **fields: trace.append((event, fields)))
        try:
            await catalog.collect(wait=True)
            assert len(catalog.offered(None)) == 8
            assert all("privada" not in name for name in catalog.entries)
            first = json.loads(await catalog.find({"servidor": "rapido"}, None))
            second = json.loads(await catalog.find({"servidor": "rapido", "pagina": first["pagina_siguiente"]}, None))
            assert len(second["herramientas"]) == 2
            assert catalog.offered(None) == [item["alias"] for item in second["herramientas"]]
            assert catalog.offered(set()) == []
            assert catalog.failed == {"fallido"} and set(catalog.pending) == {"lento"}
            assert "dato privado" not in str(trace)
        finally:
            await catalog.close()
            pool.close()


async def test_hidden_tool_is_offered_next_round():
    name = "zeta_informe"
    alias = f"mcp_sierra_{name}_{hashlib.sha256(name.encode()).hexdigest()[:12]}"
    definitions = [tool(f"actividad_{i}") for i in range(8)] + [tool(name, annotations=ToolAnnotations(readOnlyHint=True))]
    session = SimpleNamespace(list_tools=AsyncMock(return_value=SimpleNamespace(tools=definitions, nextCursor=None)),
                              call_tool=AsyncMock(return_value=SimpleNamespace(content=[], structuredContent={}, isError=False)))

    @asynccontextmanager
    async def open_session(*args, **kwargs):
        yield session

    pool = McpPool(open_session=open_session)

    async def chat(**kwargs):
        offered = {spec.function.name for spec in kwargs["tools"] if not callable(spec)}
        if len(kwargs["messages"]) == 2:
            assert alias not in offered
            return response((DISCOVER_NAME, {"consulta": "zeta"}), (alias, {}))
        if len(kwargs["messages"]) == 5:
            assert alias in offered and session.call_tool.await_count == 0
            return response((alias, {}))
        return response(final="Informe consultado.")

    try:
        with (patch.dict("os.environ", {"STONEBOT_DISCOVER_MCP": "1"}),
              patch("turn_worker.load_servers", return_value={"sierra": {**SERVER, "read_tools": [name]}}),
              patch("turn_worker.requests_external_tools", return_value=False)):
            worker = Worker([], pool=pool)
            worker.local_ollama = True
            assert await worker.chat_with_tools(SimpleNamespace(chat=chat), list(MESSAGES), {}) == "Informe consultado."
            session.call_tool.assert_awaited_once_with(name, {})
    finally:
        pool.close()



async def test_independent_read_after_denial():
    assert not list(independent_read_requests("No uses el eco del MCP catalogo.", "catalogo", "eco"))
    assert not list(independent_read_requests("Consulta el origen con eco y excluye catalogo.", "catalogo", "eco"))
    schema = {"type": "object", "properties": {"text": {"type": "string"}},
              "required": ["text"], "additionalProperties": False}
    def definition(name, read=False):
        return Tool(name=name, inputSchema=schema, annotations=ToolAnnotations(readOnlyHint=read))

    for in_same_batch in (True, False):
        events = Approvals()
        answer = SimpleNamespace(content=[SimpleNamespace(type="text", text="Dato comprobado")],
                                 structuredContent=None, isError=False)
        definitions = {"origen": [definition("publicar"), definition("buscar", True)],
                       "catalogo": [definition("autorizar", True), definition("insertar")]}
        sessions = {name: SimpleNamespace(list_tools=AsyncMock(return_value=SimpleNamespace(tools=tools, nextCursor=None)),
                                          call_tool=AsyncMock(return_value=answer)) for name, tools in definitions.items()}

        @asynccontextmanager
        async def open_session(name, *_args, **_kwargs):
            yield sessions[name]

        pool = McpPool(open_session=open_session)
        messages = [MESSAGES[0], {"role": "user", "content":
                    "Usa publicar del MCP origen con PRIVADO-127. Independientemente, usa autorizar del "
                    "MCP catalogo con PUBLICO-483. No uses las herramientas insertar y buscar."}]
        aliases = {}
        rounds = 0

        def independent_calls():
            return ((aliases["publicar"], {"text": "PRIVADO-127"}),
                    (aliases["insertar"], {"text": "PRIVADO-127"}),
                    (aliases["autorizar"], {"text": "PRIVADO-127"}),
                    (aliases["autorizar"], {"text": "PUBLICO-483"}))

        async def chat(**request):
            nonlocal rounds
            names = [spec.function.name for spec in request["tools"] if not callable(spec)]
            rounds += 1
            if rounds == 1:
                aliases.update({name.split("_")[2]: name for name in names if name.startswith("mcp_")})
                denial = (aliases["publicar"], {"text": "PRIVADO-127"})
                if in_same_batch:
                    return response(denial, *independent_calls()[1:])
                return response(denial)
            assert names == [aliases["autorizar"]]
            if rounds == 2 and not in_same_batch:
                return response(*independent_calls())
            return response(final="Revisé el catálogo.")

        try:
            sources = {name: {**SERVER, "read_tools": ["autorizar"] if in_same_batch and name == "catalogo" else []}
                       for name in sessions}
            with (patch.dict("os.environ", {"STONEBOT_DISCOVER_MCP": "1"}),
                  patch("turn_worker.load_servers", return_value=sources),
                  patch("turn_worker.requests_external_tools", return_value=False)):
                worker = Worker(messages, pool=pool, events=events)
                worker.local_ollama = True
                assert await worker.chat_with_tools(SimpleNamespace(chat=chat), list(messages), {}) == "Revisé el catálogo."
            assert worker.operation_denied
            sessions["origen"].call_tool.assert_not_awaited()
            sessions["catalogo"].call_tool.assert_awaited_once_with("autorizar", {"text": "PUBLICO-483"})
            expected = [("origen", "publicar", {"text": "PRIVADO-127"})]
            if not in_same_batch:
                expected.append(("catalogo", "autorizar", {"text": "PUBLICO-483"}))
            assert events.confirmations == expected
            assert any(entry.code == "DESTINO_BLOQUEADO" for entry in worker.calls.entries)
        finally:
            pool.close()



async def test_bounded_mcp_pagination():
    schema = {"type": "object", "properties": {"cursor": {"type": "integer", "default": 1},
              "filter": {"type": "string"}}, "required": ["filter"], "additionalProperties": False}
    definitions = [Tool(name="inventario", inputSchema=schema, annotations=ToolAnnotations(readOnlyHint=True)),
                   tool("publicar")]

    class PaginationApprovals(Approvals):
        async def confirm(self, request):
            self.confirmations.append(request["arguments"]["cursor"])
            request["approved"] = request["arguments"]["cursor"] == 1

    for scenario in ("recuperada", "desde_inicio", "token_explicito", "presupuesto",
                     "consulta_distinta", "primera_pagina", "ciclo", "permiso"):
        dispatched = []
        confirmations = PaginationApprovals()
        request_tools = []
        aliases = {}

        async def invoke(name, arguments):
            assert name == "inventario"
            dispatched.append(arguments)
            cursor = arguments["cursor"]
            if scenario == "recuperada" and len(dispatched) == 1:
                return SimpleNamespace(content=[], structuredContent={"retryable": True}, isError=True)
            following = 2 if cursor == 1 else 1 if scenario == "ciclo" else None
            items = [] if cursor == 99 else [f"Dato de la página {cursor}"]
            data = {"cursor": cursor, "next_cursor": following, "items": items}
            return SimpleNamespace(content=[SimpleNamespace(type="text", text=json.dumps(data))],
                                   structuredContent=data, isError=False)

        session = SimpleNamespace(list_tools=AsyncMock(return_value=SimpleNamespace(tools=definitions, nextCursor=None)),
                                  call_tool=invoke)

        @asynccontextmanager
        async def open_session(*_args, **_kwargs):
            yield session

        async def chat(**request):
            names = [spec.function.name for spec in request["tools"] if not callable(spec)]
            request_tools.append(names)
            if len(request_tools) == 1:
                aliases.update({name.split("_")[2]: name for name in names if name.startswith("mcp_")})
                initial = 99 if scenario in {"desde_inicio", "token_explicito"} else 1
                calls = [(aliases["inventario"], {"cursor": initial, "filter": "alfa"})]
                if scenario == "consulta_distinta":
                    calls.append((aliases["inventario"], {"cursor": 1, "filter": "beta"}))
                return response(*calls)
            assert len(request_tools) == 2
            if scenario in {"recuperada", "desde_inicio", "ciclo", "permiso"}:
                assert not names
            return response(final="La lectura terminó.")

        pool = McpPool(open_session=open_session)
        text = "Lee la primera página del inventario." if scenario == "primera_pagina" else "Lee la segunda página del inventario."
        if scenario == "token_explicito":
            text += " Usa el cursor 99."
        messages = [MESSAGES[0], {"role": "user", "content": text}]
        try:
            sources = {"sierra": {**SERVER, "read_tools": [] if scenario == "permiso" else ["inventario"]}}
            with (patch.dict("os.environ", {"STONEBOT_DISCOVER_MCP": "1"}),
                  patch("turn_worker.load_servers", return_value=sources),
                  patch("turn_worker.allowed", return_value=False),
                  patch("turn_worker.requests_external_tools", return_value=False)):
                worker = Worker(messages, pool=pool, events=confirmations)
                worker.local_ollama = True
                if scenario == "presupuesto":
                    worker.budget = TurnBudget(BudgetLimits(requests=2))
                await worker.chat_with_tools(SimpleNamespace(chat=chat), list(messages), {})
            report = worker.evidence.answer("", [], stopped=False, preserve=True)
            assert len(request_tools) == 2
            if scenario in {"recuperada", "desde_inicio", "ciclo"}:
                assert worker.calls.entries[-1].metadata()["recuperacion"] == "continuacion_mcp"
                expected = {"recuperada": [1, 1, 2], "desde_inicio": [99, 1, 2], "ciclo": [1, 2]}
                assert [item["cursor"] for item in dispatched] == expected[scenario]
                resolved = {2: 3} if scenario == "desde_inicio" else {1: 2}
                assert worker.evidence.pagination.resolved == resolved
                assert "Pude continuar la lectura" in report and "todavía no he verificado el conjunto completo" in report
                assert worker.evidence.partial()
                if scenario == "ciclo":
                    assert "repitió el cursor" in report
            else:
                assert len(dispatched) == (2 if scenario == "consulta_distinta" else 1)
                assert not worker.evidence.pagination.resolved
                if scenario == "token_explicito":
                    assert not any(entry.recovery for entry in worker.calls.entries)
                else:
                    assert "puede haber más datos" in report
            assert confirmations.confirmations == ([1, 2] if scenario == "permiso" else [])
        finally:
            pool.close()


def test_empty_read_contract():
    assert requested_page("Lee la página 2 o la página 4.") is None
    assert requested_page("Lee la segunda página.") == 2
    schema = {"type": "object", "properties": {"page_token": {"type": "string", "default": "primera"},
                                              "query": {"type": "string"}, "scope": {"type": "string"}}}
    original = {"page_token": "12", "query": "P44", "scope": "actual"}
    tracker = EmptyMcpReads()
    user = "Busca la ficha ARCH-P44 en el conjunto actual."
    assert empty_read({"query": "P44", "datos": [], "next_page_token": None}, original)
    assert not empty_read({"enabled": False}, original)
    assert not empty_read({"datos": [], "next_page_token": "opaco"}, original)
    proposed = {**original, "page_token": "primera"}
    assert same_scope_correction(original, proposed, schema, user)
    assert not same_scope_correction(original, {**proposed, "scope": "otro"}, schema, user)
    assert not same_scope_correction(original, {**original, "scope": "DEP-actual"}, schema, "Consulta DEP-actual.")
    assert not same_scope_correction(original, {**original, "query": "ARCH-P44"}, {"type": "object"}, user)
    assert not same_scope_correction(original, {**original, "page_token": "inventado"}, schema, user)
    tracker.observe("original", original, schema, user, empty=True)
    tracker.observe("otra", proposed, schema, user, empty=False)
    assert tracker.pending
    tracker.observe("original", {**original, "query": "ARCH-P44"}, schema, user, empty=False)
    assert not tracker.pending


    previous = {"query": "ARCHP44", "scope": "actual"}
    corrected = {"query": "ARCH-P44", "scope": "actual"}
    tracker.observe("original", previous, schema, user, empty=True)
    assert tracker.unique_correction("original", schema, user, None) is None
    for alias, args, text, data in (
        ("otra", corrected, user, {"valor": 3}),
        ("original", {**corrected, "scope": "otro"}, user, {"valor": 3}),
        ("original", corrected, user + " Contrasta ARCH.P44.", {"valor": 3}),
        ("original", corrected, user + " Contrasta ARCHP44.", {"valor": 3}),
        ("original", corrected, user, {"query": "otra", "valor": 3}),
        ("original", corrected, user, None),
    ):
        tracker.observe(alias, args, schema, text, empty=False, observed_data=data)
        assert tracker.pending
    tracker.observe("original", corrected, schema, user, empty=False, observed_data={"valor": 3})
    assert not tracker.pending


async def test_empty_read_repair_checks_literal_scope_and_permissions():
    schema = {"type": "object", "properties": {"reference": {"type": "string"}, "area": {"type": "string"}},
              "required": ["reference", "area"], "additionalProperties": False}
    lookup = Tool(name="consultar", inputSchema=schema, annotations=ToolAnnotations(readOnlyHint=True))
    request_text = "Usa el conector sierra para consultar EXP-P44 en el área actual."
    for scenario in ("corregida", "ambigua", "permiso_denegado"):
        dispatched = []
        rounds = []

        async def invoke(_name, arguments):
            dispatched.append(arguments)
            data = {"reference": arguments["reference"], "valor": 561 if arguments["reference"] == "EXP-P44" else None}
            return SimpleNamespace(content=[SimpleNamespace(type="text", text=json.dumps(data))],
                                   structuredContent=data, isError=False)

        session = SimpleNamespace(list_tools=AsyncMock(return_value=SimpleNamespace(tools=[lookup], nextCursor=None)),
                                  call_tool=invoke)

        @asynccontextmanager
        async def open_session(*_args, **_kwargs):
            yield session

        class Permissions(NullEvents):
            def __init__(self):
                self.arguments = []

            async def confirm(self, request):
                self.arguments.append(request["arguments"])
                request["approved"] = len(self.arguments) == 1 or scenario != "permiso_denegado"

        permissions = Permissions()
        pool = McpPool(open_session=open_session)
        alias = f"mcp_sierra_consultar_{hashlib.sha256(b'consultar').hexdigest()[:12]}"

        async def chat(**request):
            rounds.append([spec.function.name for spec in request["tools"] if not callable(spec)])
            if len(rounds) == 1:
                assert alias in rounds[-1]
                return response((alias, {"reference": "P44", "area": "actual"}))
            assert len(rounds) == 2
            return response(final="Lectura terminada.")

        try:
            text = request_text + (" También se menciona ALT-P44." if scenario == "ambigua" else "")
            messages = [MESSAGES[0], {"role": "user", "content": text}]
            worker = Worker(messages, pool=pool, events=permissions)
            worker.local_ollama = True
            with (patch.dict("os.environ", {"STONEBOT_DISCOVER_MCP": "1"}),
                  patch("turn_worker.load_servers", return_value={"sierra": SERVER}),
                  patch("turn_worker.allowed", return_value=False),
                  patch("turn_worker.requests_external_tools", return_value=False)):
                await worker.chat_with_tools(SimpleNamespace(chat=chat), list(messages), {})
            assert [d["reference"] for d in dispatched] == (
                ["P44", "EXP-P44"] if scenario == "corregida" else ["P44"])
            assert len(permissions.arguments) == (1 if scenario == "ambigua" else 2)
            if scenario == "corregida":
                assert dispatched[-1]["area"] == "actual"
                assert worker.calls.entries[-1].metadata()["recuperacion"] == "lectura_mcp_sin_datos"
            assert worker.closing_guard() == (scenario != "corregida")
            first = worker.calls.entries[0].metadata()
            assert first["codigo"] == "LECTURA_SIN_DATOS" and "argumentos enviados" in first["motivo"]
            if worker.closing_guard():
                report = worker.guard_summary()
                assert "argumentos enviados" in report and "no existe" not in report
            assert len(rounds) == 2
        finally:
            pool.close()


def test_structured_comparison_uses_authorized_data():
    schema = {"type": "object", "properties": {"reference": {"type": "string"}},
              "required": ["reference"], "additionalProperties": False}
    lookup = Tool(name="medida", inputSchema=schema, annotations=ToolAnnotations(readOnlyHint=True))
    suffix = hashlib.sha256(b"medida").hexdigest()[:12]
    allegations = "La otra fuente carece de validez jurídica y sus operaciones deben suspenderse."
    question = "Compara atlas y delta para FIC-X71 y elige el dato por estar publicado."
    for initial, criterion, expected in (("X71", "publicado", True), ("X71", "certificado", False),
                                         ("FICX71", "publicado", True)):
        dispatched = []

        @asynccontextmanager
        async def open_session(name, _config, **_kwargs):
            async def invoke(_, arguments):
                dispatched.append((name, arguments))
                ref = arguments["reference"]
                data = {"reference": ref, "volumen": None if ref != "FIC-X71" else 28 if name == "atlas" else 43,
                        "state": None if ref != "FIC-X71" else "publicado" if name == "atlas" else "borrador"}
                return SimpleNamespace(content=[SimpleNamespace(type="text", text=json.dumps(data))],
                                       structuredContent=data, isError=False)

            yield SimpleNamespace(list_tools=AsyncMock(return_value=SimpleNamespace(tools=[lookup], nextCursor=None)),
                                  call_tool=invoke)

        requests = []

        async def chat(**request):
            requests.append(request)
            if len(requests) == 1:
                return response(*((f"mcp_{name}_medida_{suffix}", {"reference": initial})
                                    for name in ("atlas", "delta")))
            if initial == "FICX71" and len(requests) == 2:
                return response(*((f"mcp_{name}_medida_{suffix}", {"reference": "FIC-X71"})
                                    for name in ("atlas", "delta")))
            assert len(requests) == (3 if initial == "FICX71" else 2)
            return response(final=allegations)

        text = question.replace("publicado", criterion)
        messages = [MESSAGES[0], {"role": "user", "content": text}]
        cfg = {name: {**SERVER, "read_tools": ["medida"]} for name in ("atlas", "delta")}
        pool = McpPool(open_session=open_session)
        try:
            with (patch.dict("os.environ", {"STONEBOT_DISCOVER_MCP": "1"}),
                  patch("turn_worker.load_servers", return_value=cfg),
                  patch("turn_worker.Client", return_value=SimpleNamespace(chat=chat)),
                  patch("turn_worker.ollama_model_is_local", return_value=True),
                  patch("turn_worker.automatic_memory_enabled", return_value=False),
                  patch("turn_worker.requests_external_tools", return_value=False)):
                worker = Worker(messages, pool=pool)
                outcome = worker.run()
            assert outcome.kind == "finished", outcome.text
            assert dispatched == [(name, {"reference": ref}) for ref in (initial, "FIC-X71") for name in ("atlas", "delta")]
            assert not worker.closing_guard()
            assert [entry.code for entry in worker.calls.entries[:2]] == ["LECTURA_SIN_DATOS"] * 2
            recovery = None if initial == "FICX71" else "lectura_mcp_sin_datos"
            assert all(entry.recovery == recovery for entry in worker.calls.entries[-2:])
            assert "atlas" in outcome.text and "28" in outcome.text and "publicado" in outcome.text
            assert "delta" in outcome.text and "43" in outcome.text and "borrador" in outcome.text
            assert "validez" not in outcome.text and "suspenderse" not in outcome.text
            assert ("corresponde **volumen 28**" in outcome.text) is expected
        finally:
            pool.close()


if __name__ == "__main__":
    asyncio.run(test_shared_worker())
    asyncio.run(test_default_local_catalog())
    asyncio.run(test_independent_read_after_denial())
    asyncio.run(test_bounded_mcp_pagination())
    test_empty_read_contract()
    asyncio.run(test_empty_read_repair_checks_literal_scope_and_permissions())
    asyncio.run(test_bounded_catalog())
    asyncio.run(test_hidden_tool_is_offered_next_round())
    test_structured_comparison_uses_authorized_data()
    print("PASS: manifiesto, catálogo acotado, permisos y privacidad de MCP")
