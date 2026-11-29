# Mapa del código de StoneBot

La CLI de conversación arranca en [`stonebot_cli.py`](../stonebot_cli.py) y encarga la ejecución y las confirmaciones a [`cli_turn_runner.py`](../cli_turn_runner.py). La aplicación de escritorio arranca en [`app.py`](../app.py) y usa [`qt_turn_runner.py`](../qt_turn_runner.py) como adaptador. Ambas preparan los turnos y guardan la conversación con [`chat_session.py`](../chat_session.py).

## Dónde seguir un encargo

| Pregunta | Archivos |
| --- | --- |
| ¿Qué objetivo, historial y contexto recibió el turno? | [`chat_session.py`](../chat_session.py), [`chat_execution.py`](../chat_execution.py), [`operational_context.py`](../operational_context.py) y [`request_routing.py`](../request_routing.py). |
| ¿Por qué una herramienta aparece o falta? | [`turn_worker.py`](../turn_worker.py) decide el alcance del turno y descubre fuentes. [`workspace.py`](../workspace.py) valida las rutas y el directorio de procesos cuando la CLI se abre con `--workspace`. [`turn_catalog.py`](../turn_catalog.py) reúne las herramientas nativas aplicables y conecta los esquemas originales de MCP. [`mcp_visibility.py`](../mcp_visibility.py) prepara las herramientas de los servidores descubiertos. |
| ¿Qué hizo el agente con la llamada propuesta? | [`tool_loop.py`](../tool_loop.py) registra ejecutores, filtra el catálogo de cada ronda, comprueba argumentos y devuelve los resultados al modelo. [`tool_validation.py`](../tool_validation.py) aplica el esquema y [`turn_budget.py`](../turn_budget.py) registra el presupuesto y el progreso. |
| ¿Dónde se ejecutó la acción? | [`native_files.py`](../native_files.py) y [`local_files.py`](../local_files.py) para archivos, [`native_math.py`](../native_math.py) para aritmética local, [`native_web.py`](../native_web.py) para web pública, [`process_tools.py`](../process_tools.py) y [`managed_process.py`](../managed_process.py) para procesos, [`mcp_client.py`](../mcp_client.py) y [`mcp_permissions.py`](../mcp_permissions.py) para conectores. |
| ¿Cómo se prepara o integra una entrega de Git? | [`workspace.py`](../workspace.py) registra las ediciones verificadas y [`workspace_git.py`](../workspace_git.py) prepara su commit con un índice temporal. Este módulo compara la entrega con otra base, detecta conflictos y crea la rama local tras la autorización que gestiona [`turn_worker.py`](../turn_worker.py). |
| ¿Qué se verificó y por qué se respondió así? | [`chat_execution.py`](../chat_execution.py) registra los pasos. [`turn_evidence.py`](../turn_evidence.py) reúne las observaciones y [`tool_execution.py`](../tool_execution.py) registra los estados de cada llamada. [`workspace.py`](../workspace.py) separa las ediciones verificadas del agente. [`turn_delivery.py`](../turn_delivery.py) prepara las fuentes para redactar un informe. [`turn_worker.py`](../turn_worker.py) decide cuándo presentar el resultado. |

Para seguir estos pasos en una sesión de CLI, inicia `python -B stonebot_cli.py --verbose` y busca, en orden, `peticion_modelo`, `llamada_propuesta`, `resultado` y `fin`. Una herramienta ausente en la primera lista exige revisar el catálogo y el alcance. Una llamada con resultado exige revisar el estado de su ejecutor antes de atribuir el problema a la respuesta final.

## Inventario por función

| Grupo | Archivos representativos y uso |
| --- | --- |
| Núcleo de conversación | `chat_session.py`, `turn_worker.py`, `turn_catalog.py`, `tool_loop.py`, `ai_provider.py`, `history.py` y `tasks.py`. Atienden turnos y conservan su progreso en ambas interfaces. |
| Interfaz de escritorio | `app.py`, `qt_turn_runner.py`, `chat_ui.py`, `history_ui.py`, `projects_ui.py`, `appearance.py` y las demás vistas `*_ui.py`. Conectan ventanas, bandeja, ajustes, conversación y eventos. |
| Memoria y mantenimiento | `stonewave_memory.py` conecta la memoria personal por MCP. `stonebot_memory.py` y `stonebot_service.py` sostienen el mantenimiento, la integración y funciones auxiliares como la configuración de la bóveda. `stonebot_engine/` contiene el motor y las validaciones de la memoria experimental. `test_memory.py` es una consulta manual de esa memoria. |
| Verificación | `tests/test_*.py` contiene las suites. `tests/eval_agent_*` contiene lanzadores, datos de prueba y calificadores de las evaluaciones. Los resultados y protocolos se conservan en `docs/`. |
| Referencias históricas | `app-backup.py` es el código de la ventana anterior. `stonewave-ui-prototype.html` es un prototipo de interfaz. `README-Hermes.md` documenta un experimento previo. `.tmp_aislar.py` y `.tmp_aislar2.py` son scripts de una migración anterior que modifican código. Las entradas actuales no importan esos archivos. |

Este inventario se apoya en los puntos de entrada, las importaciones locales y el registro de herramientas del turno. Los conectores MCP y las Skills pueden seleccionarse en ejecución. Una búsqueda de imports por sí sola no determina que un archivo se pueda eliminar.

## Primera separación del catálogo

El armado de la oferta nativa y el enlace de los esquemas originales de MCP están en `turn_catalog.py`. `turn_worker.py` todavía calcula el alcance, abre las conexiones, registra los ejecutores y coordina la recuperación y el cierre. `ToolLoop` ejecuta las rondas sobre `TurnTools`, el catálogo que valida llamadas y reduce el conjunto disponible según el alcance vigente.

En el chat local, un lector web nativo limitado a la URL indicada por el usuario puede compartir el turno con los lectores y editores locales. `turn_catalog.py` ofrece ese lector con destino fijo y `turn_worker.py` lo comprueba antes de pedir autorización. El alcance de una Skill reutiliza las operaciones locales compatibles, incluida la edición con confirmación. La prueba del turno combinado está en `tests/test_native_tools.py`.

Las suites `test_native_tools.py`, `test_mcp_visibility.py` y `test_execution_gate.py` ejercitan la oferta, validación y restricciones de las herramientas. `test_stonebot_cli.py` cubre el arranque y los turnos por terminal, y `test_parity_58.py` compara el recorrido compartido entre la CLI y el escritorio.
