"""Validación dirigida de primitivas nativas sin datos personales ni MCP externos."""
import json
import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import AsyncMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ollama import Message
from types import SimpleNamespace

from chat_execution import ChatContext, ChatExecution
from engine_harness import FakeModel, call, reply, run_turn
from local_files import FileSettings
from mcp_pool import McpPool
from turn_worker import Worker
from workspace_git import MergeConflict
import native_web
import process_tools


def worker_for(root, pool, text, *, workspace=None):
    journal = ChatExecution(1, None, lambda mid, version, state: version + 1, text, ["local"])
    journal.chat_id = 1
    return Worker([{"role": "system", "content": "Usa datos reales."}, {"role": "user", "content": text}],
                  execution=journal, pool=pool, workspace=workspace)


def run(root, pool, text, *responses, approve=True, workspace=None):
    worker = worker_for(root, pool, text, workspace=workspace)
    model = FakeModel(*responses)
    with patch("turn_worker.load_file_settings", return_value=FileSettings({"read": "allow"})):
        events = run_turn(worker, model, root / "perfil", approve=approve)
    assert events.result.kind == "finished", events.result
    tools = set(model.requests[0]["tools"])
    assert {"read_local_text", "edit_local_text", "ejecutar_proceso"} <= tools
    if workspace is None:
        assert {"web_search", "web_fetch"} <= tools
    else:
        assert not {"web_search", "web_fetch", "descubrir_mcp"} & tools
    return worker, events, model


def test_local(root, pool):
    file = root / "prueba.txt"
    file.write_bytes(b"\xef\xbb\xbfUno\r\nDos\r\n")
    worker, events, model = run(root, pool, "Cambia Dos por Tres en el archivo de prueba.",
        call("read_local_text", path=str(file)),
        call("edit_local_text", path=str(file), action="replace", old_text="Dos", text="Tres"),
        reply("El archivo quedó actualizado."))
    assert file.read_bytes() == b"\xef\xbb\xbfUno\r\nTres\r\n", events.result
    assert worker.execution.state["steps"][-1]["status"] == "verificada en disco"
    assert {"web_search", "edit_local_text"} <= set(model.requests[1]["tools"])

    other = root / "nuevo.txt"
    worker, events, _ = run(root, pool, "Crea un archivo de prueba.",
        call("edit_local_text", path=str(other), action="create", text="Hola"), reply("No se autorizó."), approve=False)
    assert not other.exists()
    assert worker.execution.state["steps"][-1]["status"] == "sin ejecutar"
    worker, events, _ = run(root, pool, "Crea un archivo de prueba.",
        call("edit_local_text", path=str(other), action="create", text="Hola"), reply("El archivo se guardó."))
    assert other.read_text(encoding="utf-8") == "Hola"
    assert worker.execution.state["steps"][-1]["status"] == "verificada en disco"


def test_web(root, pool):
    with patch("native_web.search", return_value={"estado": "ok", "resultados": [{"titulo": "Ejemplo", "url": "https://example.com"}]}) as search:
        with patch("native_web.read_page", return_value={"estado": "ok", "url": "https://example.com",
                "contenido": "La versión 2 añade copias incrementales.", "truncado": True}) as fetch:
            worker, events, model = run(root, pool, "¿Qué novedades hay?",
                call("web_search", query="noticias"),
                reply("Debes consultar Ejemplo para conocer las novedades."),
                call("web_fetch", url="https://example.com"),
                reply("La versión 2 añade copias incrementales."))
            search.assert_called_once_with("noticias")
            fetch.assert_called_once_with("https://example.com", link_query="¿Qué novedades hay?")
            assert "La versión 2 añade copias incrementales." in events.result.text
            assert "No puedo confirmar que la información esté completa." in events.result.text
            assert "Debes consultar" not in events.result.text
            assert len(model.requests) == 4
            review = model.requests[2]
            assert "Revisión interna del cierre" in review["messages"][0]["content"]
            users = [m["content"] for m in review["messages"] if isinstance(m, dict) and m["role"] == "user"]
            assert users[-1] == "¿Qué novedades hay?"
            assert "web_fetch" in review["tools"]
            assert not {"edit_local_text", "ejecutar_proceso", "gestionar_proceso"}.intersection(review["tools"])
            assert all("Revisión interna del cierre" not in str(m) for m in worker.messages)
            assert sum(1 for channel, text in events.events
                       if channel == "activity" and "resuelve el encargo" in text) == 1
        search.reset_mock()
        _, _, _ = run(root, pool, "¿Qué novedades hay?", call("web_search", query="noticias"), reply("No autorizado."), approve=False)
        search.assert_not_called()
        file = root / "prueba.txt"
        batch = SimpleNamespace(message=Message(role="assistant", tool_calls=[
            {"function": {"name": "read_local_text", "arguments": {"path": str(file)}}},
            {"function": {"name": "web_search", "arguments": {"query": "datos privados"}}}]))
        _, _, model = run(root, pool, "Lee este archivo.", batch, reply("Leí el archivo."), approve=False)
        search.assert_not_called()
        with patch.object(Worker, "confirm_external", new=AsyncMock(return_value=True)) as confirm:
            run(root, pool, "Lee este archivo.", batch, reply("Leí el archivo."), reply("Leí el archivo."))
        search.assert_called_once_with("datos privados")
        assert confirm.call_args.args[0].startswith("Web pública (después de leer datos privados")

    with patch("native_web.socket.getaddrinfo", return_value=[(None, None, None, None, ("127.0.0.1", 443))]):
        try:
            native_web.public_target("https://example.com")
        except ValueError:
            pass
        else:
            raise AssertionError("Una IP privada no debe aceptarse.")
    with patch("native_web.fetch", return_value=("https://www.bing.com/search",
        "<rss><channel><item><title>Ejemplo</title><link>https://example.com</link></item></channel></rss>",
        "text/xml", False)):
        assert native_web.search("ejemplo")["resultados"] == [{"titulo": "Ejemplo", "url": "https://example.com"}]

    html = ('<main><div>Controles del sitio</div><div class="markdown-body rendered">'
            '<h2>Cambios</h2><div>Se redujo el uso de memoria.</div><p>Se conserva este párrafo.</p>'
            '</div><p>Pie de la interfaz</p></main>')
    with patch("native_web.fetch", return_value=("https://example.com", html, "text/html", False)):
        assert native_web.read_page("https://example.com")["contenido"] == (
            "Cambios\nSe redujo el uso de memoria.\nSe conserva este párrafo.")

    html = ('<nav><a href="menu">Menú</a></nav><main><a href="install">Instalación</a>'
            '<a href="command-palette/overview#inicio"><strong>Command</strong> Palette</a>'
            '<a href="command-palette/overview">Otra etiqueta</a><a href="#inicio">Volver</a>'
            '<a href="javascript:void(0)">Acción</a></main>')
    base = "https://example.com/docs/"
    with patch("native_web.fetch", return_value=(base, html, "text/html", False)):
        data = native_web.read_page(base, link_query="¿Dónde está Command Palette?")
        assert data["enlaces"] == [
            {"texto": "Command Palette", "url": base + "command-palette/overview"},
            {"texto": "Instalación", "url": base + "install"},
        ]
        data["contenido"] = "Introducción del artículo. " * 150
        messages = [{"role": "user", "content": "Investiga Command Palette."},
                    {"role": "tool", "tool_name": "web_fetch", "content": json.dumps(data)}]
        context = ChatContext(500)
        compact = context.view(messages)[-1]["content"]
        assert base + "command-palette/overview" in compact and "Introducción del artículo." in compact
        assert context.archive[2] == messages[-1]["content"]


def test_save_after_web_draft(root, pool):
    target = root / "informe-web.md"
    url = "https://example.com/release"
    data = {"estado": "ok", "url": url, "contenido": "La versión 2 reduce el uso de memoria.", "truncado": False}
    with patch("native_web.read_page", return_value=data):
        worker, events, model = run(root, pool, f'Investiga los cambios y guarda el informe en "{target}".',
            call("web_fetch", url=url),
            reply("La versión reduce el uso de memoria. Falta guardar el informe."),
            reply(json.dumps({"estado": "listo", "informe": f"Menor uso de memoria. Fuente: {url}"})))
    assert len(model.requests) == 3 and not model.requests[2]["tools"]
    assert url in model.requests[2]["messages"][-1]["content"]
    assert str(target) in events.result.text
    assert target.read_text(encoding="utf-8") == f"Menor uso de memoria. Fuente: {url}"
    assert worker.execution.state["steps"][-1]["status"] == "verificada en disco"


def test_save_after_stalled_search(root, pool):
    target = root / "busqueda.md"
    url = "https://example.com/release"
    results = {"estado": "ok", "resultados": [{"titulo": "Notas", "url": url}]}
    data = {"estado": "ok", "url": url, "contenido": "Las notas publican la fecha 14 de marzo.", "truncado": False}
    with (patch("native_web.search", return_value=results), patch("native_web.read_page", return_value=data)):
        worker, _, model = run(root, pool, f'Investiga la fecha y guarda el informe en "{target}".',
            call("web_search", query="notas lanzamiento"),
            call("web_fetch", url=url),
            call("web_search", query="fecha del lanzamiento"),
            call("web_search", query="fecha en las notas"),
            reply(json.dumps({"estado": "listo", "informe": f"14 de marzo. Fuente: {url}"})))
    review = model.requests[4]
    assert not review["tools"] and url in review["messages"][-1]["content"]
    assert target.read_text(encoding="utf-8") == f"14 de marzo. Fuente: {url}"
    assert worker.execution.state["steps"][-1]["status"] == "verificada en disco"


def test_completion_boundary(root, pool):
    target = root / "no-debe-crearse.txt"
    with patch("native_web.search", return_value={"estado": "ok", "resultados": [
            {"titulo": "Ejemplo", "url": "https://example.com"}]}):
        worker, _, model = run(root, pool, "Dime qué novedades hay.",
            call("web_search", query="noticias"),
            reply("Debes consultar el enlace."),
            call("edit_local_text", path=str(target), action="create", text="No"),
            reply("No pude completar la consulta."))
        assert not target.exists()
        assert "edit_local_text" not in model.requests[2]["tools"]
        assert not any(step["effect"] for step in worker.execution.state["steps"])
        assert len(model.requests) == 4

    worker, events, model = run(root, pool, "Hola.", reply("Hola, ¿en qué te ayudo?"))
    assert len(model.requests) == 1 and "Hola" in events.result.text


def test_save_after_draft_without_mcp(root, pool):
    first, second = root / "primero.txt", root / "segundo.txt"
    first.write_text("Cantidad: 18", encoding="utf-8")
    second.write_text("Cantidad: 13", encoding="utf-8")
    for approve in (True, False):
        target = root / f"resumen-{approve}.txt"
        with patch.dict(os.environ, {"STONEBOT_DISCOVER_MCP": "0"}):
            worker, _, model = run(root, pool, f'Compara "{first}" y "{second}" y guarda el resumen en "{target}".',
                call("read_local_text", path=str(first)),
                call("read_local_text", path=str(second)),
                reply("La diferencia es de 5 unidades. Falta guardar el resumen."),
                call("calculate", operation="subtract", left=18, right=13),
                call("edit_local_text", path=str(target), action="create", text="Diferencia: 5"),
                reply("El resumen quedó guardado." if approve else "El guardado quedó pendiente."), approve=approve)
        review = model.requests[3]
        assert "Revisión interna del cierre" in review["messages"][0]["content"]
        assert {"calculate", "edit_local_text"} <= set(review["tools"])
        assert any(isinstance(message, dict) and message.get("role") == "tool"
                   and "subtract(18, 13) = 5" in message["content"] for message in model.requests[4]["messages"])
        assert not {"ejecutar_proceso", "descubrir_mcp"}.intersection(review["tools"])
        assert target.exists() == approve
        assert worker.execution.state["steps"][-1]["status"] == ("verificada en disco" if approve else "sin ejecutar")
        if approve:
            assert target.read_text(encoding="utf-8") == "Diferencia: 5"


def test_delivery_from_local_evidence(root, pool):
    first, second = root / "primero.txt", root / "segundo.txt"
    first.write_text("Primera muestra: 18 unidades", encoding="utf-8")
    second.write_text("Segunda muestra: 13 unidades", encoding="utf-8")
    for state, approve in (("listo", True), ("listo", False), ("faltan_datos", True)):
        target = root / f"entrega-{state}-{approve}.md"
        content = "La diferencia comprobada es de 5 unidades." if state == "listo" else "Falta identificar el lote."
        worker, events, model = run(root, pool, f'Compara "{first}" y "{second}" y guarda el resumen en "{target}".',
            call("read_local_text", path=str(first)), call("read_local_text", path=str(second)),
            call("calculate", operation="subtract", left=18, right=13),
            reply("Falta guardar el informe."), reply(json.dumps({"estado": state, "informe": content})), approve=approve)
        completion = model.requests[-1]
        assert not completion["tools"]
        payload = json.loads(completion["messages"][-1]["content"])
        assert len(payload["resultados_observados"]) == 3
        if state == "listo" and approve:
            assert target.read_text(encoding="utf-8") == content and str(target) in events.result.text
        else:
            assert not target.exists()
            if not approve:
                assert worker.execution.state["steps"][-1]["status"] == "sin ejecutar"
            else:
                assert content in events.result.text and not any(step["effect"] for step in worker.execution.state["steps"])


def test_delivery_from_verified_process(root, pool):
    program = root / "prueba.py"
    program.write_text('print("PRUEBA-VERDE-37")\n', encoding="utf-8")
    target = root / "informe-proceso.md"
    report = "La prueba imprimió PRUEBA-VERDE-37 y terminó con código 0."
    worker, _, model = run(root, pool, f'Ejecuta "{program}" y guarda un informe en "{target}".',
        call("ejecutar_proceso", programa=sys.executable, argumentos=["-B", str(program)], cwd=str(root), espera_ms=2000),
        reply("La prueba terminó. Falta guardar el informe."),
        reply(json.dumps({"estado": "listo", "informe": report})))
    assert not model.requests[-1]["tools"]
    payload = json.loads(model.requests[-1]["messages"][-1]["content"])
    assert "PRUEBA-VERDE-37" in payload["resultados_observados"][0]["resultado"]
    assert target.read_text(encoding="utf-8") == report
    assert [step["tool"] for step in worker.execution.state["steps"]] == ["iniciar_proceso", "edit_local_text"]


def test_workspace_after_edit(root, pool):
    workspace = root / "proyecto"
    workspace.mkdir()
    program = workspace / "prueba.py"
    failure = 'print("antes")\nraise SystemExit(1)'
    note = "# Nota anterior del usuario\n"
    program.write_text(note + failure + "\n", encoding="utf-8")
    settings = workspace / "settings.txt"
    settings.write_text("Preferencia del usuario\nreintentos=1\n", encoding="utf-8")
    command = {"programa": sys.executable, "argumentos": ["-B", str(program)], "espera_ms": 2000}
    worker, events, model = run(root, pool, "Lee, corrige y ejecuta la prueba del proyecto.",
        call("ejecutar_proceso", **command),
        call("ejecutar_proceso", **command, repetir_tras_editar=True),
        call("read_local_text", path=str(program)),
        call("edit_local_text", path=str(program), action="replace", old_text=failure, text='print("SB-WORKSPACE-OK")'),
        call("read_local_text", path=str(settings)),
        call("edit_local_text", path=str(settings), action="replace", old_text="reintentos=1", text="reintentos=2"),
        call("ejecutar_proceso", **command, repetir_tras_editar=True),
        reply("La prueba terminó."), workspace=workspace)
    assert "ejecutar_proceso" in model.requests[4]["tools"]
    assert "SB-WORKSPACE-OK" in events.result.text, (events.result, worker.execution.state["steps"])
    assert program.read_text(encoding="utf-8").startswith(note)
    assert settings.read_text(encoding="utf-8") == "Preferencia del usuario\nreintentos=2\n"
    edit_messages = [message["content"] for message in model.requests[-1]["messages"]
                     if isinstance(message, dict) and message.get("tool_name") == "edit_local_text"]
    assert len(edit_messages) == 2 and all("Diff verificado de esta edición" in text for text in edit_messages)
    _, label, patch = events.result.text.partition("**Cambios verificados de StoneBot en este encargo**")
    assert label and "+++ b/prueba.py" in patch and "+++ b/settings.txt" in patch
    assert "Nota anterior" not in patch and "Preferencia del usuario" not in patch
    launches = [step for step in worker.execution.state["steps"] if step["tool"] == "iniciar_proceso"]
    assert [json.loads(step["result"])["codigo"] for step in launches] == [1, 0]
    assert launches[0]["arguments"] == launches[1]["arguments"] and launches[1]["arguments"]["cwd"] == str(workspace)
    assert launches[1]["repeticion_de"] == launches[0]["run_id"]
    assert events.select("mcp_confirmation").count(("mcp_confirmation", "iniciar_proceso")) == 2

    outside = root / "fuera.txt"
    outside.write_text("Fuera del proyecto", encoding="utf-8")
    worker, events, _ = run(root, pool, "Prueba rutas fuera del proyecto.",
        call("read_local_text", path=str(outside)),
        call("edit_local_text", path=str(outside), action="replace", old_text="Fuera", text="Cambiado"),
        call("ejecutar_proceso", programa=sys.executable, argumentos=["-B", str(program)], cwd=str(root)),
        reply("Las rutas están fuera del proyecto."), workspace=workspace)
    assert outside.read_text(encoding="utf-8") == "Fuera del proyecto"
    assert all(step["tool"] != "iniciar_proceso" for step in worker.execution.state["steps"])
    assert not events.select("mcp_confirmation")


def test_workspace_integration_conflict(root, pool):
    workspace = root / "proyecto-con-conflicto"
    workspace.mkdir()
    delivery = "refs/stonebot/entregas/" + "1" * 40
    conflict = MergeConflict("Las ediciones de price.py se solapan con cambios previos.")
    with patch("turn_worker.workspace_git.prepare_integration", side_effect=conflict):
        _, events, _ = run(root, pool, f"Integra {delivery} en la rama nueva revision.",
            call("integrate_workspace_delivery", delivery=delivery, branch="revision"),
            reply("No pude completar la operación."), workspace=workspace)
    assert "price.py" in events.result.text and "rama `revision` quedó sin crear" in events.result.text, events.result
    assert not events.select("mcp_confirmation")


def test_skill_and_exact_link_keep_local_tools(root, pool):
    notes = root / "notas-aula.txt"
    notes.write_text("Aforo interno: 14.", encoding="utf-8")
    report = root / "comparacion-aula.md"
    url = "https://example.com/lumen"
    prompt = f'Abre el enlace {url}, compara con "{notes}" y usa la Skill informe para guardar "{report}".'
    content = f"## Contraste comprobado\nAforo público: 18 ({url}). Aforo interno: 14 ({notes})."
    body = '{"estado":"ok","skill":"informe","instrucciones":"Incluye ambas fuentes."}'
    model = FakeModel(
        call("load_skill", name="informe"),
        call("read_local_text", path=str(notes)),
        call("web_fetch", url="https://example.com/destino-distinto"),
        call("web_fetch", url=url, link_query="Aforo interno: 14."),
        call("edit_local_text", path=str(report), action="create", text=content),
        reply("Informe guardado."))
    worker = worker_for(root, pool, prompt)
    data = {"estado": "ok", "url": url, "contenido": "Aforo oficial: 18.", "truncado": False}
    skill = SimpleNamespace(description="Presenta un contraste con fuentes.")
    with (patch("turn_worker.load_file_settings", return_value=FileSettings({"read": "allow"})),
          patch("turn_worker.Worker.load_turn_skill", return_value=body),
          patch("native_web.read_page", return_value=data) as fetch):
        events = run_turn(worker, model, root / "perfil", approve=True, skills={"informe": skill})
    fetch.assert_called_once_with(url, link_query=prompt)
    assert events.result.kind == "finished" and report.read_text(encoding="utf-8") == content
    assert all({"web_fetch", "read_local_text", "edit_local_text"} <= set(request["tools"])
               and "web_search" not in request["tools"] for request in model.requests[:5])
    assert events.select("mcp_confirmation") == [
        ("mcp_confirmation", "web_fetch"), ("mcp_confirmation", "editar archivo de texto")]


def test_powershell(root):
    action, command, wait = process_tools.translate(process_tools.EXECUTE,
        {"programa": "powershell", "argumentos": ["-NoProfile", "-NonInteractive", "-Command", "Write-Output 'SB-NATIVE-OK'"],
         "cwd": str(root)}, None)
    assert action == process_tools.START and Path(command["argv"][0]).is_absolute()
    result = subprocess.run(command["argv"], cwd=command["cwd"], capture_output=True, timeout=20, check=True)
    assert b"SB-NATIVE-OK" in result.stdout
    _, default, _ = process_tools.translate(process_tools.EXECUTE, {"programa": "powershell"}, None)
    assert Path(default["cwd"]) == Path.home()


if __name__ == "__main__":
    if os.name != "nt":
        raise SystemExit("Validación de Windows.")
    pool = McpPool()
    try:
        with TemporaryDirectory(prefix="sb-native-") as directory, patch.dict(os.environ, {"STONEBOT_DISCOVER_MCP": "1"}):
            root = Path(directory).resolve()
            test_local(root, pool)
            print("PASS lectura, edición real, creación y denegación")
            test_web(root, pool)
            print("PASS web, consentimiento y aislamiento privado (red simulada)")
            test_save_after_web_draft(root, pool)
            print("PASS guardado verificado tras leer una página y revisar el borrador")
            test_save_after_stalled_search(root, pool)
            print("PASS guardado verificado cuando las búsquedas ya no aportan fuentes")
            test_completion_boundary(root, pool)
            print("PASS revisión web sin escrituras y saludos sin rondas extra")
            test_save_after_draft_without_mcp(root, pool)
            print("PASS lectura y guardado confirmado tras un borrador con MCP desactivado")
            test_delivery_from_local_evidence(root, pool)
            print("PASS entrega separada con lecturas locales, cálculo, denegación y datos insuficientes")
            test_delivery_from_verified_process(root, pool)
            print("PASS entrega separada desde la salida de un proceso real")
            test_workspace_after_edit(root, pool)
            print("PASS lectura, edición y ejecución en la carpeta elegida y rechazo fuera de ella")
            test_workspace_integration_conflict(root, pool)
            print("PASS conflicto de integración comunicado en el cierre")
            test_skill_and_exact_link_keep_local_tools(root, pool)
            print("PASS enlace fijo, Skill, lectura privada y guardado autorizado en un turno")
            test_powershell(root)
            print("PASS PowerShell real con alias y directorio por defecto")
    finally:
        pool.close()
