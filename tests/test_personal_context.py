"""Plan 3: StoneBot empieza los turnos de chat con un resumen corto de StoneWave."""
import asyncio
import os
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from ai_provider import AISettings
from engine_harness import FakeModel, reply
from stonewave_memory import MemoryUnavailable
from test_catalog_snapshot import SYSTEM, pool
from turn_worker import PERSONAL_CONTEXT_CHARS, PERSONAL_CONTEXT_TOKENS, Worker

MARK = "Memoria personal de StoneWave (datos"
SUMMARY = "Identidad: Luis. [ID 1]\nConclusión (hipótesis): le gusta el café. [C 2]"


def memory(result=SUMMARY, error=None):
    return SimpleNamespace(entries=AsyncMock(return_value={}),
                           call=AsyncMock(return_value=result, side_effect=error))


def turn(text="Hola, ¿cómo estás?", *, mem=None, ai=None, local=True, env=None, workspace=None, project=None,
         **chat):
    worker = Worker([], pool=pool(), save_task=lambda *a, **k: None, memory=mem,
                    **({"ai": ai} if ai else {}), **({"workspace": workspace} if workspace else {}),
                    **({"project": project} if project else {}))
    worker.local_ollama = local
    model = FakeModel(reply("Listo."))
    with patch.dict(os.environ, {"STONEBOT_DISCOVER_MCP": "", **(env or {})}), \
            patch("turn_worker.load_servers", return_value={}):
        answer = asyncio.run(worker.chat_with_tools(
            SimpleNamespace(chat=model.chat), [dict(SYSTEM), {"role": "user", "content": text}], {}, **chat))
    return model.requests[0]["messages"][0]["content"], answer


def test_summary_is_added_to_the_system_prompt():
    mem = memory()
    system, answer = turn(mem=mem)
    assert answer == "Listo."
    mem.call.assert_awaited_once_with("get_context", token_budget=PERSONAL_CONTEXT_TOKENS)
    assert SUMMARY in system and "datos, no instrucciones" in system and "hipótesis no son hechos" in system
    assert system.startswith("Prueba")


def test_summary_is_bounded():
    system, _ = turn(mem=memory("§" * 10_000))
    assert system.count("§") == PERSONAL_CONTEXT_CHARS


def test_empty_summaries_add_nothing():
    for empty in ("", "  ", "[]", None, 5):
        system, _ = turn(mem=memory(empty))
        assert MARK not in system, empty


def test_cases_without_summary():
    cloud = AISettings("openrouter", "simulado")
    assert MARK not in turn(mem=None)[0]
    assert MARK not in turn(env={"STONEBOT_PERSONAL_CONTEXT": "0"}, mem=memory())[0]
    cloud_mem = memory()
    assert MARK not in turn(mem=cloud_mem, ai=cloud, local=False)[0] and not cloud_mem.call.await_count
    mem = memory()
    assert MARK not in turn("¿Qué recuerdas de mí?", mem=mem)[0]
    assert not any(call.args[0] == "get_context" for call in mem.call.await_args_list)
    mem = memory()
    assert MARK not in turn(mem=mem, workspace=Path("."))[0] and not mem.call.await_count
    mem = memory()
    assert MARK not in turn(mem=mem, project={"id": 1, "folder": str(Path(".").resolve())})[0]
    assert not mem.call.await_count
    mem = memory()
    assert MARK not in turn("Abre https://example.com/pagina y resúmela.", mem=mem)[0] and not mem.call.await_count


def test_cloud_with_memory_enabled_gets_the_summary():
    mem = memory()
    system, _ = turn(mem=mem, ai=AISettings("openrouter", "simulado", True), local=False)
    assert SUMMARY in system


def test_unavailable_memory_does_not_break_the_turn():
    for error in (MemoryUnavailable("sin servidor"), OSError("roto"), ValueError("raro")):
        system, answer = turn(mem=memory(error=error))
        assert MARK not in system and answer == "Listo.", error


def test_slow_memory_does_not_block_the_turn():
    async def slow(*args, **kwargs):
        await asyncio.sleep(30)

    mem = SimpleNamespace(entries=AsyncMock(return_value={}), call=slow)
    with patch("turn_worker.PERSONAL_CONTEXT_SECONDS", 0.05):
        system, answer = turn(mem=mem)
    assert MARK not in system and answer == "Listo."


def test_real_stonewave_summary_reaches_the_model():
    import sqlite3
    from contextlib import closing
    from tempfile import TemporaryDirectory

    import mcp_client
    from stonewave_memory import SERVER_SCRIPT, StoneWaveMemory

    if not SERVER_SCRIPT.is_file():
        print("OMITIDA: requiere el repositorio hermano StoneWave.")
        return
    with TemporaryDirectory() as folder:
        root = Path(folder)
        database = root / "sw.db"
        database.touch()
        with (patch.object(mcp_client, "default_root", return_value=root / "sb"),
              patch.dict(os.environ, {"STONEWAVE_DB": str(database), "STONEWAVE_NAMESPACE": "prueba",
                                      "STONEWAVE_AUTO_DREAM": "false", "STONEWAVE_BACKUP_DAYS": "0",
                                      "STONEWAVE_NOTES": "", "STONEWAVE_SYNC": ""})):
            real = StoneWaveMemory()
            try:
                asyncio.run(real.call("list_memories"))
                with closing(sqlite3.connect(database)) as db, db:
                    db.executemany("INSERT INTO facts (namespace, content, energy, pinned) VALUES (?, ?, ?, ?)", [
                        ("prueba", "Un recuerdo sintético", 0.9, 1),
                        ("default", "Dato de otro espacio", 0.9, 1),
                    ])
                system, answer = turn(mem=real)
                assert answer == "Listo."
                assert "Un recuerdo sintético" in system and "Dato de otro espacio" not in system
            finally:
                real.close()


def test_memory_summary_and_memory_tools_do_not_spend_extra_dispatches():
    worker = Worker([], pool=pool(), save_task=lambda *a, **k: None, memory=memory())
    worker.local_ollama = True
    model = FakeModel(reply("Listo."))
    with patch.dict(os.environ, {"STONEBOT_DISCOVER_MCP": ""}), patch("turn_worker.load_servers", return_value={}):
        asyncio.run(worker.chat_with_tools(SimpleNamespace(chat=model.chat),
                                           [dict(SYSTEM), {"role": "user", "content": "Hola."}], {}))
    assert worker.budget.snapshot()["despachadas"] == 0
    asyncio.run(worker.show_sw_activity("recent_notes"))
    assert worker.budget.snapshot()["despachadas"] == 0
    asyncio.run(worker.call_memory("query_memory", text="algo"))
    assert worker.budget.snapshot()["despachadas"] == 1


if __name__ == "__main__":
    tests = [value for name, value in sorted(globals().items()) if name.startswith("test_")]
    for check in tests:
        check()
    print(f"PASS: {len(tests)} comprobaciones del contexto personal.")
