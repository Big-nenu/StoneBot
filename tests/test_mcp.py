"""Ejecutar con python -B tests/test_mcp.py."""
import asyncio
import contextlib
import io
import json
import os
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import mcp
from mcp.types import CallToolResult, ListToolsResult, TextContent, Tool, ToolAnnotations
from ollama import Message

import turn_worker
from engine_harness import finished_text
import request_routing
import app
import mcp_client
from ai_provider import AISettings


def mcp_tool_text(content):
    content = "\n".join(line for line in content.split("\n") if not line.startswith("Estado del motor: "))
    header = "Evidencia del ejecutor: "
    if content.startswith(header):
        metadata, text = content.removeprefix(header).split("\nDatos de la herramienta:\n", 1)
        assert json.loads(metadata)["procedencia"] == "MCP"
        return text
    if content.startswith(('{"evidencia"', '{"ejecucion"')):
        row = json.loads(content)
        row.pop("ejecucion", None)
        if "evidencia" in row:
            assert row["evidencia"]["procedencia"] == "MCP"
            row = row["datos"]
        return json.dumps(row, ensure_ascii=False)
    return content


def example_stdio():
    # El servidor recibe un perfil aislado y no usa el directorio de paquetes de ese perfil.
    packages = str(Path(mcp.__file__).resolve().parents[1])
    example = str(Path(__file__).with_name("mcp_example.py").resolve())
    code = f"import runpy,site;site.addsitedir({packages!r});runpy.run_path({example!r},run_name='__main__')"
    return ["--command", sys.executable, "--arg=-B", "--arg=-c", "--arg", code]


def test_reads_link_referenced_in_chat():
    url = "https://example.test/proyecto"
    history = [{"role": "system", "content": app.SYSTEM},
               {"role": "assistant", "content": f"El repositorio es **{url}**. [README]({url})."}]
    question = {"role": "user", "content": "no puedes entrar al Enlace porque ahi viene el readme de que es"}
    assert request_routing.requested_web_link([*history, question]) == url
    assert request_routing.requested_web_link([*history, {**question, "content": "No abras el enlace."}]) is None
    assert request_routing.requested_web_link([*history, {**question, "content": "No puedes entrar al enlace porque es privado."}]) is None
    assert request_routing.requested_web_link([*history, {**question, "content": "El enlace tiene un README."}]) is None
    ambiguous = {"role": "assistant", "content": f"{url} o https://example.test/otro"}
    assert request_routing.requested_web_link([ambiguous, question]) == ""
    repository = {"role": "user", "content": (
        "hola, aún funcionas, le pedí que organizara el código, y mira ya como quedo\n"
        "https://github.com/ejemplo/StoneBot.git\n\n¿Qué cambiarías de sus funciones?"
    )}
    followup = {"role": "user", "content": "que entres al repositorio no solo que lo notes"}
    git_page = "https://github.com/ejemplo/StoneBot"
    assert request_routing.requested_web_link([repository]) == git_page
    assert request_routing.requested_web_link([repository, {"role": "assistant", "content": "Vi que compartiste un enlace."},
                                              followup]) == git_page
    assert request_routing.requested_web_link([{"role": "user", "content": "Mira cómo quedó mi ejemplo en el chat."}]) is None

    fetch = Tool(name="web_fetch_exa", inputSchema={"type": "object", "required": ["urls"],
                "properties": {"urls": {"type": "array", "items": {"type": "string"}}}})
    disk = Tool(name="list_directory", inputSchema={"type": "object"})
    session = SimpleNamespace(list_tools=AsyncMock(return_value=ListToolsResult(tools=[fetch, disk])),
                              call_tool=AsyncMock(return_value=CallToolResult(content=[
                                  TextContent(type="text", text="README: descripción sintética"),
                              ])))

    @contextlib.asynccontextmanager
    async def connected(name, _):
        assert name == "exa"
        yield session

    def summarize(**kwargs):
        assert {item.function.name for item in kwargs["tools"]} == {"read_project_link"}
        if kwargs["messages"][-1]["role"] != "tool":
            return SimpleNamespace(message=Message(role="assistant", tool_calls=[
                {"function": {"name": "read_project_link", "arguments": {}}}]))
        evidence = kwargs["messages"][-1]["content"]
        if "no autorizó" in evidence:
            return SimpleNamespace(message=Message(role="assistant", content="El usuario no autorizó la lectura."))
        assert (url in evidence or git_page in evidence) and "README: descripción sintética" in evidence
        return SimpleNamespace(message=Message(role="assistant", content="Resumen del README."))

    with (patch.object(turn_worker, "load_servers", return_value={"exa": {"enabled": True, "read_tools": []}}) as servers,
          patch.object(turn_worker, "session_for", connected), patch.object(turn_worker, "OpenRouter") as client,
          patch.object(app.Worker, "enabled_skills", return_value={})):
        client.return_value.chat.side_effect = summarize
        worker = app.Worker([*history, question], ai=AISettings("openrouter", "nvidia/nemotron-3.5-lightning:free"))
        worker.confirm_external = AsyncMock(return_value=True)
        assert asyncio.run(worker.chat()) == "Resumen del README."
        session.call_tool.assert_awaited_once_with("web_fetch_exa", {"urls": [url]})
        worker.confirm_external.assert_awaited_once_with("exa", "web_fetch_exa", {"urls": [url]})

        worker.confirm_external.return_value = False
        assert "no autorizó" in asyncio.run(worker.chat())
        session.call_tool.assert_awaited_once()
        assert client.return_value.chat.call_count == 4
        memory = SimpleNamespace(entries=AsyncMock(), call=AsyncMock())
        for messages in ([repository], [repository, {"role": "assistant", "content": "Vi tu enlace."}, followup]):
            session.call_tool.reset_mock()
            worker = app.Worker([history[0], *messages], memory=memory,
                                ai=AISettings("openrouter", "fake/model", cloud_memory=True))
            worker.confirm_external = AsyncMock(return_value=True)
            assert asyncio.run(worker.chat()) == "Resumen del README."
            session.call_tool.assert_awaited_once_with("web_fetch_exa", {"urls": [git_page]})
        servers.return_value = {}
        assert "No pude abrir el enlace" in asyncio.run(worker.chat())
        memory.entries.assert_not_awaited()
        memory.call.assert_not_awaited()


def test_cloud_chat_keeps_mcp_out_of_conversation_and_stops_repeated_calls():
    search = Tool(name="web_search_exa", inputSchema={"type": "object"})
    session = SimpleNamespace(list_tools=AsyncMock(return_value=ListToolsResult(tools=[search])),
                              call_tool=AsyncMock(return_value=CallToolResult(content=[
                                  TextContent(type="text", text="Fuente encontrada"),
                              ])))

    @contextlib.asynccontextmanager
    async def connected(name, _):
        assert name == "exa"
        yield session

    ai = AISettings("openrouter", "nvidia/nemotron-3.5-lightning")

    def worker(text):
        return app.Worker([{"role": "system", "content": app.SYSTEM}, {"role": "user", "content": text}], ai=ai)

    config = {"exa": {"enabled": True, "read_tools": []}}
    with (patch.object(turn_worker, "load_servers", return_value=config) as load,
          patch.object(turn_worker, "session_for", connected), patch.object(turn_worker, "OpenRouter") as client,
          patch.object(app.Worker, "enabled_skills", return_value={})):
        def conversation(**kwargs):
            assert all(not spec.function.name.startswith("mcp_") for spec in kwargs["tools"])
            return SimpleNamespace(message=Message(role="assistant", content="Qué interesante."))

        client.return_value.chat.side_effect = conversation
        assert asyncio.run(worker("Empecé a trabajar con IA y así surgieron mis proyectos.").chat()) == "Qué interesante."
        load.assert_not_called()
        session.list_tools.assert_not_awaited()

        requests = []

        def repeating(**kwargs):
            requests.append(kwargs)
            if not kwargs["tools"]:
                result = kwargs["messages"][-1]["content"]
                assert '"efecto": "sin confirmación independiente"' in result
                assert mcp_tool_text(result).startswith("Fuente encontrada\n[SIN_PROGRESO]")
                return SimpleNamespace(message=Message(role="assistant", content="Aquí está la fuente."))
            alias, = (spec.function.name for spec in kwargs["tools"] if spec.function.name.startswith("mcp_"))
            arguments = {"query": "PySide6", "max": 1} if len(requests) == 1 else {"max": 1, "query": "PySide6"}
            return SimpleNamespace(message=Message(role="assistant", tool_calls=[{"function": {
                "name": alias, "arguments": arguments,
            }}]))

        client.return_value.chat.side_effect = repeating
        research = worker("Busca en internet sobre PySide6.")
        research.confirm_external = AsyncMock(return_value=True)
        answer = asyncio.run(research.chat())
        assert "no aportaron evidencia" in answer and "Aquí está la fuente." in answer
        assert len(requests) == 5
        research.confirm_external.assert_awaited_once()
        session.call_tool.assert_awaited_once_with("web_search_exa", {"query": "PySide6", "max": 1})

    assert not request_routing.requests_external_tools([{"role": "user", "content": "Busca en mi memoria mis archivos de GitHub."}])
    assert not request_routing.requests_external_tools([{"role": "user", "content": "Consulta las conclusiones de la memoria."}])
    followup = [{"role": "user", "content": "¿Me puedes ayudar a buscar en internet sobre Qt?"},
                {"role": "assistant", "content": "¿Qué versión?"}, {"role": "user", "content": "La 6.10"}]
    assert request_routing.requests_external_tools(followup)
    followup[1]["content"] = "Encontré la versión. ¿Quieres hablar de algo más?"
    assert not request_routing.requests_external_tools(followup)


def test_contextual_source_selection_without_opening_memory_first():
    web = Tool(name="web_search_exa", inputSchema={"type": "object"})
    calendar = Tool(name="list_events", inputSchema={"type": "object"})
    memory = SimpleNamespace(entries=AsyncMock(), call=AsyncMock())
    routes = {"web": ("¿Hay algún anuncio más reciente de eso?", web),
              "mcp": ("¿Y cómo pinta el viernes con lo que tengo agendado?", calendar)}
    sessions = {name: SimpleNamespace(list_tools=AsyncMock(return_value=ListToolsResult(tools=[tool])),
                                     call_tool=AsyncMock(return_value=CallToolResult(content=[
                                         TextContent(type="text", text="Resultado de la fuente elegida"),
                                     ]))) for name, (_, tool) in routes.items()}

    @contextlib.asynccontextmanager
    async def connected(name, _):
        yield sessions[name]

    def call(name, **arguments):
        return SimpleNamespace(message=Message(role="assistant", tool_calls=[
            {"function": {"name": name, "arguments": arguments}},
        ]))

    config = {name: {"enabled": True, "read_tools": [], "transport": "http"} for name in routes}
    with (patch.object(turn_worker, "load_servers", return_value=config) as load,
          patch.object(turn_worker, "session_for", connected),
          patch.object(turn_worker, "OpenRouter") as provider,
          tempfile.TemporaryDirectory() as directory,
          patch.object(app.Worker, "enabled_skills", return_value={})):
        client = provider.return_value
        for route, (question, expected_tool) in routes.items():
            messages = [{"role": "system", "content": app.SYSTEM}, {"role": "user", "content": question}]
            assert not request_routing.requests_external_tools(messages)
            arguments = {"consulta": "prueba"}

            def chat(**kwargs):
                names = {tool.function.name: tool.function.description for tool in kwargs["tools"]}
                if "elegir_fuente" in names:
                    assert set(names) == {"query_experiences", "elegir_fuente"}
                    return call("elegir_fuente", fuente=route)
                if kwargs["messages"][-1]["role"] == "tool":
                    assert mcp_tool_text(kwargs["messages"][-1]["content"]) == "Resultado de la fuente elegida"
                    return SimpleNamespace(message=Message(role="assistant", content="Respuesta verificada."))
                alias, = [name for name, desc in names.items() if f" / {expected_tool.name}." in desc]
                if route == "web":
                    assert not any(" / list_events." in desc for desc in names.values())
                return call(alias, **arguments)

            client.chat.side_effect = chat
            worker = app.Worker(messages, memory=memory, ai=AISettings("openrouter", "fake/model", cloud_memory=True))
            worker.confirm_external = AsyncMock(return_value=True)
            assert asyncio.run(worker.chat()) == "Respuesta verificada."
            sessions[route].call_tool.assert_awaited_once_with(expected_tool.name, arguments)
            worker.confirm_external.assert_awaited_once_with(route, expected_tool.name, arguments)

        from local_files import FileSettings

        folder = Path(directory)
        (folder / "respaldo.txt").touch()
        question = f'Me serviría saber qué hay dentro de "{folder}" para etiquetar el respaldo.'
        messages = [{"role": "system", "content": app.SYSTEM}, {"role": "user", "content": question}]
        assert not request_routing.requests_external_tools(messages)
        client.chat.reset_mock()
        client.chat.side_effect = None
        client.chat.return_value = call("elegir_fuente", fuente="archivos")
        load.reset_mock()
        worker = app.Worker(messages, ai=AISettings("openrouter", "fake/model"), memory=memory)
        with patch.object(turn_worker, "load_file_settings", return_value=FileSettings({"list": "allow"})):
            assert "respaldo.txt" in asyncio.run(worker.chat())
        client.chat.assert_called_once()
        load.assert_not_called()

        client.chat.side_effect = None
        client.chat.return_value = SimpleNamespace(message=Message(role="assistant", content="Sigamos conversando."))
        load.reset_mock()
        worker = app.Worker([{"role": "user", "content": "Cuéntame un chiste"}], memory=memory)
        with patch.object(turn_worker, "Client", return_value=client):
            assert asyncio.run(worker.chat()) == "Sigamos conversando."
        load.assert_not_called()
        memory.entries.assert_not_awaited()
        # Solo el resumen inicial del Plan 3 (get_context); ninguna otra consulta a StoneWave.
        assert {call.args[0] for call in memory.call.await_args_list} == {"get_context"}


def test_switch_from_memory_to_local_project():
    path = str(Path(tempfile.gettempdir()) / "Proyecto de prueba")
    messages = [{"role": "system", "content": app.SYSTEM},
                {"role": "user", "content": "¿Cómo funcionan las hipótesis de StoneWave?"},
                {"role": "assistant", "content": "¿Quieres que revisemos los recuerdos de tu memoria?"},
                {"role": "user", "content": f'No, ahorita así lo dejamos.\nOtra duda, esta es la ruta de un proyecto:\n'
                                            f'"{path}"\n¿Puedes entrar y revisar de qué era ese proyecto con Desktop Commander?'}]
    assert request_routing.requests_external_tools(messages)
    assert not request_routing.requests_local_read([{"role": "user", "content": f'Mi proyecto está en "{path}".'}])
    assert not request_routing.requests_local_read([{"role": "user", "content": f'No abras "{path}".'}])
    assert not request_routing.requests_local_read([{"role": "user", "content": f'Busca en mi memoria la ruta "{path}".'}])

    config = {"enabled": True, "read_tools": [], "transport": "stdio", "command": "npx",
              "args": ["@wonderwhy-er/desktop-commander"]}
    schema = {"type": "object", "properties": {"path": {"type": "string"}, "depth": {"type": "integer"}},
              "required": ["path"]}
    session = SimpleNamespace(
        list_tools=AsyncMock(return_value=ListToolsResult(tools=[
            Tool(name=name, inputSchema=schema) for name in ("list_directory", "write_file")
        ])),
        call_tool=AsyncMock(return_value=CallToolResult(content=[TextContent(type="text", text="README.md")])),
    )

    @contextlib.asynccontextmanager
    async def connected(name, _):
        assert name == "desktop"
        yield session

    def chat(*_, payload):
        tool, = payload["tools"]
        assert tool["function"]["name"] == "list_directory"
        latest = payload["messages"][-1]
        if latest["role"] == "user":
            response = {"tool_calls": [{"id": "call_bad", "type": "function", "function": {
                "name": "mcp_desktop_list_directory_wrong", "arguments": json.dumps({"path": path}),
            }}]}
        elif latest["tool_call_id"] == "call_bad":
            assert "nombre exacto de esta lista: list_directory" in latest["content"]
            response = {"content": f"<tool_call> <function=list_directory> "
                                   f"<parameter=path> {path} </parameter> "
                                   "<parameter=depth> 1 </parameter> </function> </tool_call>"}
        else:
            assert latest["tool_call_id"] == payload["messages"][-2]["tool_calls"][0]["id"]
            assert mcp_tool_text(latest["content"]) == "README.md"
            response = {"content": "Encontré README.md."}
        return {"choices": [{"message": response}]}

    ai = AISettings("openrouter", "test/model", cloud_memory=True)
    memory = SimpleNamespace(entries=AsyncMock(), call=AsyncMock())
    with (patch.object(turn_worker, "load_servers", return_value={"desktop": config, "exa": {
              "enabled": True, "read_tools": [], "transport": "http",
          }}) as load,
          patch.object(turn_worker, "session_for", connected),
          patch.object(turn_worker.OpenRouter, "request", side_effect=chat) as request,
          patch.object(app.Worker, "enabled_skills", return_value={})):
        worker = app.Worker(messages, ai=ai, memory=memory)
        worker.confirm_external = AsyncMock(return_value=True)
        assert asyncio.run(worker.chat()) == "Encontré README.md."
        arguments = {"path": path, "depth": 1}
        session.call_tool.assert_awaited_once_with("list_directory", arguments)
        worker.confirm_external.assert_awaited_once_with("desktop", "list_directory", arguments)
        memory.call.assert_not_awaited()
        memory.entries.assert_not_awaited()
        assert request.call_count == 3

        session.call_tool.reset_mock()

        fail_summary = False

        def read_several(*_, payload):
            if "tools" not in payload:
                roles = [row["role"] for row in payload["messages"]]
                assert roles == ["system", "user"] or (fail_summary and roles == ["system", "system", "user"])
                evidence = json.loads(payload["messages"][-1]["content"])["lecturas"]
                assert len(evidence) == 6 and all(item["result"] == "README.md" for item in evidence)
                if fail_summary:
                    return {"choices": [{"message": {"content":
                        "<tool_call><function=list_directory></function></tool_call>"}}]}
                return {"choices": [{"message": {"content": "Terminé las seis consultas."}}]}
            completed = sum(row["role"] == "tool" for row in payload["messages"])
            assert payload["tools"][0]["function"]["name"] == "list_directory"
            content = (f"<tool_call><function=list_directory><parameter=path>{path}</parameter>"
                       f"<parameter=depth>{completed + 1}</parameter></function></tool_call>")
            return {"choices": [{"message": {"content": content}}]}

        request.side_effect = read_several
        summary = asyncio.run(worker.chat())
        assert "Resumen provisional del modelo" in summary and "Terminé las seis consultas." in summary
        assert session.call_tool.await_count == 6
        fail_summary = True
        session.call_tool.reset_mock()
        partial = asyncio.run(worker.chat())
        assert "Revisión parcial" in partial and path in partial
        assert session.call_tool.await_count == 6

        request.side_effect = None
        request.return_value = {"choices": [{"message": {"content": "Parece que faltan permisos."}}]}
        session.call_tool.reset_mock()
        assert "no seleccionó una herramienta" in asyncio.run(worker.chat())
        session.call_tool.assert_not_awaited()

        load.return_value = {}
        request.reset_mock()
        assert "Desktop Commander" in asyncio.run(worker.chat())
        request.assert_not_called()


def test_context7_results_are_used_to_finish_after_empty_ollama_response():
    schema = {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]}
    names = ["resolve-library-id", "query-docs"]
    doc = ("### QVBoxLayout: usa addWidget() para añadir controles.\n" * 160)[:8000]
    session = SimpleNamespace(
        list_tools=AsyncMock(return_value=ListToolsResult(tools=[
            Tool(name=name, inputSchema=schema, annotations=ToolAnnotations(readOnlyHint=True)) for name in names
        ])),
        call_tool=AsyncMock(side_effect=[
            CallToolResult(content=[], structuredContent={"libraryId": "/qt/pyside6"}),
            CallToolResult(content=[TextContent(type="text", text=doc)]),
        ]),
    )

    @contextlib.asynccontextmanager
    async def connected(name, server):
        yield session

    messages = [{"role": "system", "content": app.SYSTEM}, {"role": "user", "content": "Consulta PySide6."}]
    rounds = 0

    def chat(**kwargs):
        nonlocal rounds
        rounds += 1
        assert "num_ctx" not in kwargs["options"]
        transcript = kwargs["messages"]
        if rounds == 4:
            assert kwargs["tools"] == [] and kwargs["think"] is False
            assert len(transcript) == 6, transcript
            assert json.loads(mcp_tool_text(transcript[3]["content"])) == {"libraryId": "/qt/pyside6"}
            assert mcp_tool_text(transcript[5]["content"]) == doc
            return SimpleNamespace(message=Message(role="assistant", content="Usa QVBoxLayout.addWidget()."))
        if rounds == 3:
            assert mcp_tool_text(transcript[-1]["content"]) == doc
            return SimpleNamespace(done_reason="length",
                                   message=Message(role="assistant", content="", thinking="Revisando los ejemplos."))
        name = names[rounds - 1]
        tool, = [tool for tool in kwargs["tools"] if not callable(tool) and f" / {name}." in tool.function.description]
        query = "PySide6"
        if rounds == 2:
            assert transcript[-1]["role"] == "tool"
            query = json.loads(mcp_tool_text(transcript[-1]["content"]))["libraryId"]
        call = Message.ToolCall(function=Message.ToolCall.Function(name=tool.function.name, arguments={"query": query}))
        return SimpleNamespace(message=Message(role="assistant", tool_calls=[call]))

    worker = app.Worker(messages)
    outputs = []
    confirm = AsyncMock(return_value=True)
    with (patch.object(turn_worker, "load_servers", return_value={"context7": {"enabled": True, "read_tools": []}}),
          patch.object(turn_worker, "session_for", connected),
          patch.object(worker, "enabled_skills", return_value={}),
          patch.object(turn_worker, "Client", return_value=SimpleNamespace(chat=chat)),
          patch.object(worker, "confirm_external", confirm)):
        outputs.append(finished_text(worker))
    assert outputs[0].endswith("Usa QVBoxLayout.addWidget().") and rounds == 4
    assert [call.args[1] for call in confirm.await_args_list] == names
    assert [call.args for call in session.call_tool.await_args_list] == [
        ("resolve-library-id", {"query": "PySide6"}),
        ("query-docs", {"query": "/qt/pyside6"}),
    ]


def test_empty_reply_retries_selection_across_active_servers():
    fixtures = {
        name: SimpleNamespace(
            list_tools=AsyncMock(return_value=ListToolsResult(tools=[
                Tool(name="search", inputSchema={"type": "object"}, annotations=ToolAnnotations(readOnlyHint=True)),
            ])),
            call_tool=AsyncMock(return_value=CallToolResult(content=[TextContent(type="text", text="Fuente web")])),
        )
        for name in ("docs", "web")
    }

    @contextlib.asynccontextmanager
    async def connected(name, server):
        if name == "offline":
            raise mcp_client.MissingTokenError()
        yield fixtures[name]

    rounds = 0

    def chat(**kwargs):
        nonlocal rounds
        tools = {tool.function.description.split(" / ")[0]: tool.function.name
                 for tool in kwargs["tools"] if not callable(tool) and " / " in tool.function.description}
        assert set(tools) == {"docs", "web"} and tools["docs"] != tools["web"]
        rounds += 1
        if rounds == 1:
            assert "num_ctx" not in kwargs["options"]
            return SimpleNamespace(message=Message(role="assistant", content="", thinking="Buscando una herramienta."))
        if rounds == 2:
            assert kwargs["think"] is False and "num_ctx" not in kwargs["options"]
            call = Message.ToolCall(function=Message.ToolCall.Function(name=tools["web"], arguments={}))
            return SimpleNamespace(message=Message(role="assistant", tool_calls=[call]))
        assert mcp_tool_text(kwargs["messages"][-1]["content"]) == "Fuente web"
        return SimpleNamespace(message=Message(role="assistant", content="Encontré una fuente."))

    worker = app.Worker([{"role": "user", "content": "Busca en la web. " + "Referencia previa. " * 400}])
    outputs, notices = [], []
    activity = []
    worker.events.notice = notices.append
    worker.events.activity = activity.append
    confirm = AsyncMock(return_value=True)
    servers = {name: {"enabled": name != "disabled", "read_tools": []}
               for name in ("docs", "offline", "web", "disabled")}
    with (patch.object(turn_worker, "load_servers", return_value=servers),
          patch.object(turn_worker, "session_for", connected),
          patch.object(worker, "enabled_skills", return_value={}),
          patch.object(turn_worker, "Client", return_value=SimpleNamespace(chat=chat)),
          patch.object(worker, "confirm_external", confirm)):
        outputs.append(finished_text(worker))
    assert outputs[0].endswith("Encontré una fuente.")
    confirm.assert_awaited_once_with("web", "search", {})
    fixtures["web"].call_tool.assert_awaited_once_with("search", {})
    fixtures["docs"].call_tool.assert_not_awaited()
    assert any("offline" in notice and "variable de entorno" in notice for notice in notices)
    assert any("web" in notice and "solicitó search" in notice for notice in notices)
    assert next(i for i, event in enumerate(activity) if "En ejecución · web / search" in event) < next(
        i for i, event in enumerate(activity) if "Finalizó search" in event)


def test_stdio_chat_and_permissions():
    with tempfile.TemporaryDirectory() as directory:
        folder = Path(directory)
        with (patch.object(mcp_client, "default_root", return_value=folder),
              patch.dict(os.environ, {"STONEBOT_TEST_PARENT_ONLY": "not inherited"})):
            def manage(*args):
                with patch.object(sys, "argv", ["mcp_client.py", *args]), contextlib.redirect_stdout(io.StringIO()) as out:
                    mcp_client.main()
                return out.getvalue()

            manage("add", "example", *example_stdio())
            assert not mcp_client.load_servers()["example"]["enabled"]
            manage("enable", "example")
            manage("allow-read", "example", "echo")
            assert '"echo"' in manage("list")
            manage("disable", "example")
            assert not mcp_client.load_servers()["example"]["enabled"]
            manage("enable", "example")

            marker = folder / "mcp" / "example" / "mcp-test-marker.txt"
            protected = folder / "protected"
            protected.mkdir()
            personal = protected / "memoria.db"
            personal.write_text("datos de prueba", encoding="utf-8")
            messages = [{"role": "system", "content": app.SYSTEM}, {"role": "user", "content": "Prueba MCP"}]
            rounds = 0
            aliases = {}

            def chat(**kwargs):
                nonlocal rounds
                rounds += 1
                tools = {tool.function.name: tool.function.description for tool in kwargs["tools"]
                         if tool.function.name.startswith("mcp_")}
                if rounds == 2:
                    assert not tools and not marker.exists()
                    transcript = kwargs["messages"]
                    assert "esquema" in transcript[-4]["content"]
                    assert "bloqueada" in transcript[-3]["content"]
                    assert "Eco MCP: hola" in transcript[-2]["content"]
                    assert "no autorizó" in transcript[-1]["content"]
                    return SimpleNamespace(message=Message(role="assistant", content="Denegada."))
                assert len(tools) == 2, tools
                echo, = [alias for alias, desc in tools.items() if " / echo." in desc]
                mark, = [alias for alias, desc in tools.items() if " / mark." in desc]
                aliases["mark"] = mark
                transcript = kwargs["messages"]
                if rounds == 1:
                    assert turn_worker.EXPERIENCES_TOOL in kwargs["tools"]
                    requests = [(echo, {}), (echo, {"text": str(personal)}),
                                (echo, {"text": "hola"}), (mark, {"text": "rechazado"})]
                elif rounds == 3:
                    requests = [(mark, {"text": "aprobado"})]
                else:
                    assert "Marca escrita" in transcript[-1]["content"]
                    return SimpleNamespace(message=Message(role="assistant", content="Terminado"))
                calls = [Message.ToolCall(function=Message.ToolCall.Function(name=name, arguments=args))
                         for name, args in requests]
                return SimpleNamespace(message=Message(role="assistant", tool_calls=calls))

            worker = app.Worker(messages)
            outputs = []
            confirm = AsyncMock(side_effect=[False, True])
            with (patch.object(turn_worker, "Client", return_value=SimpleNamespace(chat=chat)),
                  patch("stonebot_engine.safety.protected_paths", return_value=[protected]),
                  patch.object(worker, "confirm_external", confirm)):
                outputs.append(finished_text(worker))
                assert not marker.exists() and confirm.await_count == 1
                outputs.append(finished_text(worker))
            assert "no tenía autorización" in outputs[0] and "Eco MCP: hola" in outputs[0]
            assert "no puedo confirmar el resultado de una operación" in outputs[1] and "Terminado" not in outputs[1]
            assert confirm.await_count == 2
            assert personal.read_text(encoding="utf-8") == "datos de prueba"
            assert marker.read_text(encoding="utf-8") == "aprobado"

            servers = mcp_client.load_servers()
            servers["example"]["disabled_tools"] = ["mark"]
            mcp_client.save_servers(servers)

            def stale_call(**kwargs):
                exposed = [tool.function.description for tool in kwargs["tools"]
                           if tool.function.name.startswith("mcp_")]
                assert len(exposed) == 1 and " / echo." in exposed[0]
                if len(kwargs["messages"]) == 2:
                    call = Message.ToolCall(function=Message.ToolCall.Function(
                        name=aliases["mark"], arguments={"text": "no disponible"}))
                    reply = Message(role="assistant", tool_calls=[call])
                else:
                    assert "desconocida" in kwargs["messages"][-1]["content"]
                    reply = Message(role="assistant", content="Excluida")
                return SimpleNamespace(message=reply)

            with (patch.object(turn_worker, "Client", return_value=SimpleNamespace(chat=stale_call)),
                  patch.object(worker, "confirm_external", confirm)):
                outputs.append(finished_text(worker))
            assert "La herramienta solicitada no está disponible en este turno." in outputs[-1]
            assert confirm.await_count == 2 and marker.read_text(encoding="utf-8") == "aprobado"
            manage("revoke-read", "example", "echo")
            assert mcp_client.load_servers()["example"]["read_tools"] == []
            manage("remove", "example")
            assert not mcp_client.load_servers()


if __name__ == "__main__":
    test_reads_link_referenced_in_chat()
    print("PASS: enlace contextual, lectura web exacta y autorización.")
    test_cloud_chat_keeps_mcp_out_of_conversation_and_stops_repeated_calls()
    print("PASS: chat sin MCP externo y cierre de solicitudes repetidas en OpenRouter simulado.")
    test_contextual_source_selection_without_opening_memory_first()
    print("PASS: selección contextual de web o servicios MCP sin consultar la memoria.")
    test_switch_from_memory_to_local_project()
    print("PASS: cambio de tema a una ruta local, herramientas de lectura y permisos.")
    test_context7_results_are_used_to_finish_after_empty_ollama_response()
    print("PASS: Context7 entrega ambos resultados y Ollama sintetiza tras una respuesta vacía.")
    test_empty_reply_retries_selection_across_active_servers()
    print("PASS: descubrimiento multiservidor y autorización tras reintentar una respuesta vacía.")
    test_stdio_chat_and_permissions()
    print("PASS: configuración, chat MCP STDIO, lectura autorizada, validación y confirmación de escritura.")
