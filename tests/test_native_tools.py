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
        _, events, _ = run(root, pool, "¿Qué novedades hay?", call("web_search", query="noticias"), reply("Encontré Ejemplo."))
        search.assert_called_once_with("noticias")
        assert "Ejemplo" in events.result.text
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
            test_powershell(root)
            print("PASS PowerShell real con alias y directorio por defecto")
    finally:
        pool.close()
