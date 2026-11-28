"""Iteración del modelo y sus herramientas dentro de un turno."""
import json
from dataclasses import dataclass, replace

from tool_execution import FAILED, LIMIT, OMITTED, REUSED, UNCONFIRMED, with_metadata
from tool_validation import InvalidToolArguments, validate_arguments
from turn_budget import INVALID_CODES, TurnLimit

@dataclass(frozen=True)
class ToolResult:
    content: str
    reuse: bool = True
    status: str = "respuesta recibida"
    code: str | None = None
    hint: str = ""
    evidence: dict | None = None
    model_content: str | None = None
    execution: dict | None = None

    def model_text(self, *, reused=False):
        notes = ([f"[{self.code}] {self.hint}".rstrip()] if self.code else [self.hint] if self.hint else [])
        if reused:
            notes.append("[SIN_PROGRESO] Se reutilizó la observación anterior. No se ejecutó otra llamada.")
        content = self.content if self.model_content is None else self.model_content
        evidence = self.evidence or {}
        plain_mcp = (evidence.get("procedencia") == "MCP" and evidence.get("estado") == "respuesta recibida"
                     and evidence.get("cobertura") == "indeterminada" and not evidence.get("efecto"))
        if evidence and not plain_mcp:
            try:
                data = json.loads(content)
            except (ValueError, RecursionError):
                data = None
            if isinstance(data, dict):
                if evidence.get("procedencia") == "MCP":
                    data = {"datos": data}
                content = json.dumps({"evidencia": evidence, **data}, ensure_ascii=False)
            else:
                header = json.dumps(evidence, ensure_ascii=False)
                content = f"Evidencia del ejecutor: {header}\nDatos de la herramienta:\n{content}"
        if self.execution:
            return with_metadata(content, self.execution, notes)
        return "\n".join([content, *notes])


@dataclass(frozen=True)
class EndTurn:
    answer: str
    execution_state: str = LIMIT


class TurnTools:
    """Catálogo de la ronda, compartido por el proveedor y el ejecutor."""

    def __init__(self, specs, aliases, contract=None):
        self.specs = list(specs)
        self.boundary = None
        self.aliases = aliases
        self.available = set()
        self.handlers = {}
        self.contract = contract
        self.schemas = {}
        self.blocked = set()

    def register(self, names, handler):
        for name in names:
            if name in self.handlers:
                raise ValueError(f"Herramienta duplicada: {name}")
            self.handlers[name] = handler

    def limit_to(self, permitted):
        """Cada fuente puede reducir los destinos del turno, incluso dentro de una tanda."""
        self.boundary = set(permitted) if self.boundary is None else self.boundary.intersection(permitted)
        self.available.intersection_update(self.boundary)

    def offer(self, *, finishing):
        return self.select([] if finishing else self.specs)

    def block(self, name):
        self.blocked.add(name)
        self.available.discard(name)

    def select(self, specs):
        selected = []
        self.available = set()
        for spec in specs:
            name = spec.function.name
            if name not in self.blocked and (self.boundary is None or name in self.boundary):
                self.available.add(name)
                parameters = spec.function.parameters
                self.schemas[name] = parameters.model_dump(by_alias=True, exclude_none=True) if parameters else {}
                selected.append(spec)
        return selected

    def permits(self, name):
        return self.aliases.get(name, name) in self.available

    def validate(self, name, arguments):
        name = self.aliases.get(name, name)
        if name not in self.available:
            offered = ", ".join(sorted(self.available))
            return ToolResult(f"Herramienta desconocida o no disponible. Usa un nombre exacto de esta lista: {offered}."
                              if offered else "No hay herramientas disponibles.",
                              reuse=False, status="sin ejecutar", code="HERRAMIENTA_NO_DISPONIBLE")
        schema, decimal_fields = self.contract(name) if self.contract else (None, ())
        try:
            return validate_arguments(self.schemas[name] if schema is None else schema, arguments,
                                      decimal_fields=decimal_fields)
        except InvalidToolArguments as exc:
            return ToolResult(str(exc), reuse=False, status="sin ejecutar",
                              code="ESQUEMA_NO_DISPONIBLE" if exc.unavailable else "ARGUMENTOS_INVALIDOS")


class ToolLoop:
    def __init__(self, messages, *, tools, budget, cache=True, ledger=None):
        self.messages = messages
        self.tools = tools
        self.budget = budget
        self.cache = cache
        self.ledger = ledger

    async def run(self, request_round, execute_tool, *, check_pause, after_batch, activity,
                  prepare_call=None, before_call=None, after_call=None, after_tool=None, describe_result=None,
                  review_answer=None, trace=None):
        """Ejecuta rondas hasta obtener una respuesta o alcanzar el límite.

        request_round devuelve un mensaje con llamadas, texto final o None para
        continuar. execute_tool devuelve ToolResult o EndTurn. after_batch puede
        devolver la respuesta si la última operación ya completó la solicitud.
        review_answer puede solicitar otra ronda antes de aceptar un borrador; el
        presupuesto y el catálogo del turno siguen siendo los mismos.
        """
        results = {}
        budget = self.budget
        rounds = budget.limits.requests + budget.limits.dispatches
        for index in range(rounds):
            check_pause()
            finishing = budget.stop_work()
            previous = len(budget.progress)
            try:
                reply = await request_round(index, finishing)
            except TurnLimit as exc:
                if finishing:
                    raise
                budget.close_for(exc.reason)
                continue
            if reply is None:
                if finishing:
                    return None
                budget.round(previous, repair=True)
                continue
            if isinstance(reply, str):
                if not finishing and review_answer is not None and review_answer(reply):
                    continue
                activity("Respuesta preparada con los resultados disponibles." if results else "Respuesta preparada.")
                return reply

            calls = []
            for call in reply.tool_calls:
                name = call.function.name
                arguments = self.tools.validate(name, call.function.arguments)
                resolved = self.tools.aliases.get(name, name)
                if prepare_call and not isinstance(arguments, ToolResult):
                    resolved, arguments = prepare_call(resolved, arguments)
                key = ((resolved, json.dumps(arguments, sort_keys=True))
                       if self.cache and not isinstance(arguments, ToolResult) else None)
                calls.append((name, arguments, resolved, key, call))
            if calls and all(key in results for _, _, _, key, _ in calls):
                if trace:
                    trace("lote_omitido", ronda=index + 1, estado="repetido")

            self.messages.append(reply)
            repairing = False
            for position, (name, arguments, resolved, key, call) in enumerate(calls):
                check_pause()
                receipt = self.ledger.take(call, trusted_name=resolved if self.tools.permits(name) else None) if self.ledger else None
                step = None
                disposition = "ejecutada"
                if receipt and self.tools.permits(name):
                    receipt.tool = resolved
                if not self.tools.permits(name):
                    disposition = "no_disponible"
                    result = self.tools.validate(name, {})
                elif isinstance(arguments, ToolResult):
                    disposition = "sin_ejecutar"
                    result = arguments
                elif key in results:
                    disposition = "reutilizada"
                    result = results[key]
                elif not budget.dispatch(resolved):
                    disposition = "limite_de_llamadas"
                    result = ToolResult("No queda margen para ejecutar esta herramienta en el turno.",
                                        reuse=False, status="sin ejecutar", code="LIMITE_HERRAMIENTA")
                else:
                    handler = self.tools.handlers.get(resolved, execute_tool)
                    who = "El motor" if receipt and receipt.recovery else "El modelo"
                    activity(f"{who} solicitó {resolved}.")
                    if before_call:
                        remaining = [item[2] for item in calls[position + 1:]
                                     if self.tools.permits(item[0]) and not isinstance(item[1], ToolResult)]
                        step = before_call(resolved, arguments, remaining)
                    if isinstance(step, ToolResult):
                        disposition = "omitida"
                        result = step
                    else:
                        if receipt:
                            receipt.state, receipt.kind = UNCONFIRMED, "operacion"
                        try:
                            result = await handler(resolved, arguments)
                        except TurnLimit as exc:
                            budget.close_for(exc.reason)
                            sent = step is not None and step.get("effect") and step.get("status") == "sin confirmar"
                            result = ToolResult("Se agotó el presupuesto antes de completar la llamada.",
                                                reuse=False, status="sin confirmar" if sent else "sin ejecutar",
                                                code="PRESUPUESTO_AGOTADO")
                        except BaseException:
                            if receipt and step and step["status"] == "sin ejecutar":
                                receipt.state = OMITTED
                            raise
                        if describe_result and isinstance(result, ToolResult):
                            evidence = describe_result(resolved, arguments, result, step)
                            if evidence:
                                result = replace(result, evidence=evidence)
                        if step is not None:
                            after_call(step, result.answer if isinstance(result, EndTurn) else result.content,
                                       result.status if isinstance(result, ToolResult) else "respuesta recibida",
                                       result.evidence if isinstance(result, ToolResult) else None)
                        if after_tool:
                            after_tool(resolved, result)
                    if isinstance(result, ToolResult):
                        if disposition == "omitida" or result.status == "sin ejecutar":
                            budget.refund_dispatch(resolved)
                        else:
                            budget.observe(resolved, result, arguments)
                if receipt:
                    if isinstance(result, EndTurn):
                        receipt.state, receipt.kind = result.execution_state, "operacion"
                    else:
                        origin = result.execution
                        if disposition == "reutilizada" and origin:
                            receipt.state, receipt.reused_from = REUSED, origin["llamada"]
                            receipt.kind, receipt.coverage = origin["clase"], origin["cobertura"]
                        else:
                            self.ledger.finish(receipt, resolved, arguments, result, disposition, step)
                        result = replace(result, execution=receipt.metadata())
                if trace:
                    if isinstance(result, ToolResult) and result.status == "sin ejecutar" and disposition == "ejecutada":
                        disposition = "sin_ejecutar"
                    trace("resultado", ronda=index + 1, posicion=position + 1,
                          herramienta=resolved if disposition != "no_disponible" else "(no disponible)",
                          estado=disposition, estado_ejecutor=result.status if isinstance(result, ToolResult) else "cierre",
                          codigo=result.code if isinstance(result, ToolResult) else None,
                          llamada=receipt.number if receipt else None,
                          estado_motor=receipt.state if receipt else None,
                          **({"origen": "motor", "recuperacion": receipt.recovery} if receipt and receipt.recovery else {}),
                          evidencia_observada=result.evidence if isinstance(result, ToolResult) else None,
                          resultado=result.answer if isinstance(result, EndTurn) else result.content)
                if isinstance(result, EndTurn):
                    return result.answer
                retryable_read = receipt and receipt.state == FAILED and receipt.kind == "operacion"
                if key is not None and result.reuse and not retryable_read and disposition != "reutilizada":
                    results[key] = result
                repairing |= result.code in INVALID_CODES
                self.messages.append({"role": "tool", "tool_name": name,
                                      "content": result.model_text(reused=disposition == "reutilizada")})
            answer = after_batch()
            if answer is not None:
                return answer
            if finishing:
                return None
            budget.round(previous, repair=repairing)
            if self.tools.available and all(budget.per_tool[name] >= budget.limits.per_tool for name in self.tools.available):
                budget.close_for("presupuesto_agotado")
        return None
