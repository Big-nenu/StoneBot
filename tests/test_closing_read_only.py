"""Plan 6: en turnos de solo lectura, la cobertura parcial no sustituye la respuesta por evidencia cruda."""
import sys
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from engine_harness import FakeModel, call, reply
from read_tools import read_tool
from tool_execution import CallLedger
from tool_loop import ToolLoop, ToolResult, TurnTools
from turn_budget import BudgetLimits, TurnBudget
from turn_worker import EmptyMcpReads, Worker

SPEC = read_tool("operacion", "Operación sintética", {"value": {"type": "integer"}}, ["value"])
PARTIAL = "No puedo confirmar que la información esté completa."
DUMP = "Esto es lo que pude obtener"


def run(responses, handler, *, user, record=False):
    model = FakeModel(*responses)
    catalog = TurnTools([SPEC], {})
    worker = Worker([{"role": "system", "content": "Simulación"}, {"role": "user", "content": user}])
    worker.budget = TurnBudget(BudgetLimits())

    async def chat(_):
        messages = []
        loop = ToolLoop(messages, tools=catalog, budget=worker.budget, ledger=worker.calls)

        async def request(_, finishing):
            response = await worker.model_request(model, "chat", tools=catalog.offer(finishing=finishing),
                                                  messages=messages, closing=finishing)
            return response.message if response.message.tool_calls else response.message.content

        return await loop.run(request, handler, check_pause=worker.check_pause, after_batch=lambda: None,
                              activity=lambda _: None, before_call=None, after_call=lambda *_: None,
                              describe_result=worker.evidence.record if record else None)

    with patch.object(Worker, "chat", chat):
        return worker.run()


def result(text, coverage="parcial", **kwargs):
    async def handle(*_):
        return ToolResult(text, evidence={"cobertura": coverage}, **kwargs)

    return handle


def test_partial_read_keeps_the_model_answer_with_a_notice():
    answer = "Encontré tres elementos: A, B y C."
    outcome = run([call("operacion", value=1), reply(answer)], result("Hay tres elementos: A, B y C."),
                  user="Busca los elementos.")
    assert outcome.kind == "finished" and answer in outcome.text and PARTIAL in outcome.text
    assert DUMP not in outcome.text and "Hay tres elementos" not in outcome.text


def test_complete_scope_request_still_rejects_an_unsupported_claim():
    outcome = run([call("operacion", value=1), reply("Revisé todos los archivos.")], result("Solo el índice.",
                  coverage="indeterminada"), user="Consulta todos los archivos.")
    assert "Revisé todos los archivos." not in outcome.text and PARTIAL in outcome.text


def test_failed_read_does_not_reuse_the_model_answer():
    async def failing(*_):
        return ToolResult("fallo", status="error de lectura")

    outcome = run([call("operacion", value=1), reply("El dato consta en el resultado.")], failing,
                  user="Busca el dato.")
    assert "El dato consta en el resultado." not in outcome.text


def test_effect_requests_keep_the_strict_closing():
    outcome = run([call("operacion", value=1), reply("Listo, quedó guardado.")], result("Solo el índice."),
                  user="Guarda el archivo.")
    assert "Listo, quedó guardado." not in outcome.text


def test_closing_notice_offers_to_continue_only_when_it_helps():
    from types import SimpleNamespace

    worker = Worker([])
    worker.calls, worker.empty_mcp_reads = CallLedger(), EmptyMcpReads()
    worker.execution = SimpleNamespace(unconfirmed=lambda: False)
    for reason, expected in (("presupuesto_agotado", True), ("proveedor", True), ("sin_progreso", False)):
        worker.trace_reason = reason
        assert ("Escribe «continúa»" in worker.guard_summary()) is expected, reason
    worker.execution, worker.trace_reason = None, "presupuesto_agotado"
    assert "continúa" not in worker.guard_summary()


if __name__ == "__main__":
    tests = [value for name, value in sorted(globals().items()) if name.startswith("test_")]
    for check in tests:
        check()
    print(f"PASS: {len(tests)} comprobaciones del cierre en turnos de solo lectura.")
