"""Fija qué herramientas y directivas recibe el modelo en cada escenario.

Es la red de seguridad del Plan 1: el armado del catálogo puede reorganizarse
sin que cambie, en silencio, lo que ve el modelo. Para aceptar un cambio
deliberado: STONEBOT_UPDATE_SNAPSHOT=1 python tests/test_catalog_snapshot.py
y revisa el diff de tests/snapshots/catalogo.json.
"""
import asyncio
import json
import os
import re
import sys
import tempfile
from contextlib import asynccontextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from mcp.types import Tool as McpTool

from ai_provider import AISettings
from local_files import FileSettings
from engine_harness import FakeModel, call, reply
from local_skills import LOAD_SKILL, Skill
from mcp_pool import McpPool
from turn_worker import Worker

SNAPSHOT = ROOT / "tests" / "snapshots" / "catalogo.json"
SERVER = {"enabled": True, "transport": "stdio", "command": sys.executable, "args": [], "read_tools": []}
SYSTEM = {"role": "system", "content": "Prueba"}
MARKERS = {
    "iniciar_tarea": "iniciar_tarea",
    "elegir_fuente": "elegir_fuente",
    "memoria_desactivada": "memoria personal está desactivada",
    "memoria": "StoneWave",
    "contexto_personal": "Memoria personal de StoneWave (datos",
}


def pool():
    session = SimpleNamespace(
        list_tools=AsyncMock(return_value=SimpleNamespace(
            tools=[McpTool(name="consultar", inputSchema={"type": "object", "additionalProperties": False})],
            nextCursor=None)),
        call_tool=AsyncMock(return_value=SimpleNamespace(
            content=[SimpleNamespace(type="text", text="dato")], structuredContent=None, isError=False)))

    @asynccontextmanager
    async def open_session(name, cfg, **kwargs):
        yield session

    return McpPool(open_session=open_session)


def names(tools):
    return [re.sub(r"^(mcp_[^_]+_[^_]+)_[0-9a-f]+$", r"\1_#", name) for name in tools]


def directives(request):
    system = request["messages"][0]["content"]
    return sorted(key for key, text in MARKERS.items() if text in system)


def make_worker(*, with_pool=True, memory=False, **kwargs):
    return Worker([], pool=pool() if with_pool else None, save_task=lambda *a, **k: None,
                  memory=SimpleNamespace(entries=AsyncMock(return_value={}),
                                         call=AsyncMock(return_value="Identidad: Luis. [ID 1]")) if memory else None,
                  **kwargs)


async def observe(text, *, worker=None, local=True, env=None, skills=None, servers=None, script=(), **turn):
    worker = worker or make_worker()
    worker.local_ollama = local
    model = FakeModel(*script, reply("Listo."))
    with (patch.dict(os.environ, env or {"STONEBOT_DISCOVER_MCP": ""}, clear=False),
          patch("turn_worker.load_file_settings", return_value=FileSettings({"read": "allow"})),
          patch("turn_worker.load_servers", return_value=servers if servers is not None else {"sierra": SERVER})):
        await worker.chat_with_tools(SimpleNamespace(chat=model.chat), [dict(SYSTEM), {"role": "user", "content": text}],
                                     skills or {}, **turn)
    return {"rondas": [{"herramientas": names(request["tools"]), "directivas": directives(request)}
                       for request in model.requests]}


async def scenarios(tmp):
    skill_file = tmp / "SKILL.md"
    skill_file.write_text("---\nname: demo\ndescription: Demo\n---\nCuerpo de la Skill.", encoding="utf-8")
    skills = {"demo": Skill("demo", "Demo", skill_file)}
    note = tmp / "nota.txt"
    note.write_text("Nota privada.", encoding="utf-8")
    cloud = AISettings("openrouter", "simulado")
    private = make_worker()
    private.private_read = True
    out = {}

    async def run(name, *args, **kw):
        out[name] = await observe(*args, **kw)

    hello = "Hola, ¿cómo estás?"
    await run("local_simple", hello)
    await run("local_simple_con_memoria", hello, worker=make_worker(memory=True))
    await run("local_con_memoria_sin_contexto_personal", hello, worker=make_worker(memory=True),
              env={"STONEBOT_DISCOVER_MCP": "", "STONEBOT_PERSONAL_CONTEXT": "0"})
    await run("local_sin_pool", hello, worker=make_worker(with_pool=False))
    await run("local_sin_descubrimiento", hello, env={"STONEBOT_DISCOVER_MCP": "0"})
    await run("local_sin_verificar", hello, local=False)
    await run("nube", hello, local=False, worker=make_worker(ai=cloud))
    await run("local_con_skills", hello, skills=skills)
    await run("local_proyecto_con_carpeta", hello, worker=make_worker(project={"id": 1, "folder": str(tmp)}))
    await run("local_carpeta_de_trabajo", hello, worker=make_worker(workspace=tmp))
    await run("local_lectura_privada_previa", hello, worker=private)
    await run("enlace_web", "Abre https://example.com/pagina y resume su contenido.")
    await run("peticion_memoria", "¿Qué recuerdas de mis proyectos?", worker=make_worker(memory=True))
    await run("peticion_memoria_nube", "¿Qué recuerdas de mis proyectos?", local=False,
              worker=make_worker(memory=True, ai=cloud))
    await run("mcp_nombrado", "Usa Desktop Commander para listar la carpeta C:\\datos.")
    await run("lectura_local_mcp", "Lee el archivo C:\\datos\\nota.txt con Desktop Commander.")
    await run("fuente_web", "Busca noticias de hoy.", source="web")
    await run("fuente_mcp", "Consulta el catálogo.", source="mcp")
    await run("fuente_memoria", "Qué sabes de mí.", source="memoria", worker=make_worker(memory=True))
    await run("fuente_archivos", "Revisa mis archivos.", source="archivos")
    await run("aprender", "Usa echo del servidor demo.", learn=True)
    await run("tras_leer_datos_privados", "Lee mi nota y busca contexto.",
              script=[call("read_local_text", path=str(note))])
    await run("tras_cargar_skill", "Aplica la Skill demo.", skills=skills, script=[call(LOAD_SKILL, name="demo")])
    return out


def main():
    with tempfile.TemporaryDirectory() as raw:
        current = asyncio.run(scenarios(Path(raw)))
    if os.getenv("STONEBOT_UPDATE_SNAPSHOT") == "1" or not SNAPSHOT.exists():
        SNAPSHOT.parent.mkdir(exist_ok=True)
        SNAPSHOT.write_text(json.dumps(current, ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8")
        print(f"Instantánea escrita: {len(current)} escenarios.")
        return
    expected = json.loads(SNAPSHOT.read_text(encoding="utf-8"))
    changed = [name for name in sorted(set(expected) | set(current)) if expected.get(name) != current.get(name)]
    for name in changed:
        print(f"CAMBIÓ {name}\n  antes:  {json.dumps(expected.get(name), ensure_ascii=False)}\n"
              f"  ahora:  {json.dumps(current.get(name), ensure_ascii=False)}")
    assert not changed, f"Cambió el catálogo en: {', '.join(changed)}"
    print(f"PASS: catálogo estable en {len(current)} escenarios.")


if __name__ == "__main__":
    main()
