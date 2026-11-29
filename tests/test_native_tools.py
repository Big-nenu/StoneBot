"""Validación dirigida de primitivas nativas sin datos personales ni MCP externos."""
import json
import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ollama import Message
from types import SimpleNamespace

from chat_execution import ChatExecution
from engine_harness import FakeModel, call, reply, run_turn
from local_files import FileSettings
from mcp_pool import McpPool
from turn_worker import Worker
import native_web
import process_tools


def worker_for(root, pool, text):
    journal = ChatExecution(1, None, lambda mid, version, state: version + 1, text, ["local"])
    journal.chat_id = 1
    return Worker([{"role": "system", "content": "Usa datos reales."}, {"role": "user", "content": text}],
                  execution=journal, pool=pool)


def run(root, pool, text, *responses, approve=True):
    worker = worker_for(root, pool, text)
    model = FakeModel(*responses)
    with patch("turn_worker.load_file_settings", return_value=FileSettings({"read": "allow"})):
        events = run_turn(worker, model, root / "perfil", approve=approve)
    assert events.result.kind == "finished", events.result
    assert {"read_local_text", "edit_local_text", "web_search", "web_fetch", "ejecutar_proceso"} <= set(model.requests[0]["tools"])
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
    assert "web_search" not in model.requests[1]["tools"] and "edit_local_text" in model.requests[1]["tools"]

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
            fetch.assert_called_once_with("https://example.com")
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
        _, _, model = run(root, pool, "Lee este archivo.", batch, reply("Leí el archivo."))
        search.assert_not_called()
        assert "web_search" not in model.requests[-1]["tools"]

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


def test_save_after_web_draft(root, pool):
    target = root / "informe-web.md"
    url = "https://example.com/release"
    data = {"estado": "ok", "url": url, "contenido": "La versión 2 reduce el uso de memoria.", "truncado": False}
    with patch("native_web.read_page", return_value=data):
        worker, _, model = run(root, pool, f'Investiga los cambios y guarda el informe en "{target}".',
            call("web_fetch", url=url),
            reply("La versión reduce el uso de memoria. Falta guardar el informe."),
            call("edit_local_text", path=str(target), action="create", text=f"Menor uso de memoria. Fuente: {url}"),
            reply(f"Informe guardado en {target}."))
    assert "Revisión interna del cierre" in model.requests[2]["messages"][0]["content"]
    assert "edit_local_text" in model.requests[2]["tools"]
    assert "ejecutar_proceso" not in model.requests[2]["tools"]
    assert "web_fetch" not in model.requests[3]["tools"]
    assert target.read_text(encoding="utf-8") == f"Menor uso de memoria. Fuente: {url}"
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
        target = root / f"resumen-{approve}.md"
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
        assert not {"web_search", "ejecutar_proceso", "descubrir_mcp"}.intersection(review["tools"])
        assert target.exists() == approve
        assert worker.execution.state["steps"][-1]["status"] == ("verificada en disco" if approve else "sin ejecutar")
        if approve:
            assert target.read_text(encoding="utf-8") == "Diferencia: 5"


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
            test_completion_boundary(root, pool)
            print("PASS revisión web sin escrituras y saludos sin rondas extra")
            test_save_after_draft_without_mcp(root, pool)
            print("PASS lectura y guardado confirmado tras un borrador con MCP desactivado")
            test_powershell(root)
            print("PASS PowerShell real con alias y directorio por defecto")
    finally:
        pool.close()
