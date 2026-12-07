# Estado actual de StoneBot

**Léelo primero.** Este documento es el punto de partida para cualquier agente (Codex, ChatGPT, Claude u otro) y para Luis. Dice qué existe, dónde está y qué no hay que volver a construir. Si algo de aquí contradice el código, el código manda: corrige este documento en el mismo cambio.

- **Última actualización:** 29 de noviembre de 2026.
- **Base:** rama `codex/stonebot-catalogo-cli`, commit `b8efecc`.
- **Plan vigente:** [docs/30-plan-de-mejora.md](30-plan-de-mejora.md).
- **Objetivo del producto:** asistente personal de propósito general que conversa y usa memoria (StoneWave), herramientas nativas, MCP y Skills. No es solo un agente de programación ni un chatbot de memoria.

## Ya resuelto: no rehacer

Antes de proponer algo nuevo, busca aquí y en el código. Si existe, extiéndelo.

| Capacidad | Dónde | Evidencia |
|---|---|---|
| Núcleo independiente de la ventana (Desktop y CLI comparten motor) | `chat_session.py`, `turn_worker.py`, `cli_turn_runner.py`, `qt_turn_runner.py` | docs/04, docs/28, `tests/test_parity_58.py` |
| Bucle de herramientas: validación de esquema, caché de llamadas, presupuesto | `tool_loop.py`, `tool_validation.py`, `turn_budget.py` | `tests/test_turn_budget.py` |
| Registro de cada llamada y su estado (diario) | `tool_execution.py`, `chat_execution.py` | docs/10, docs/16, `tests/test_tool_recovery.py`, `tests/test_chat_execution.py` |
| Continuidad, reanudación y compactación del contexto | `chat_execution.py` (`ChatContext`, `RESUME`, `RECALL`) | `tests/test_chat_continuity.py` |
| Verificación de efectos y no duplicar operaciones | `tool_execution.py`, `turn_evidence.py`, `workspace.py` | `tests/test_execution_gate.py` |
| Evidencia y fundamentación de la respuesta | `turn_evidence.py` | docs/13, docs/24, `tests/test_turn_evidence.py` |
| MCP: cliente, pool, permisos, paginación, recuperación de lecturas vacías | `mcp_client.py`, `mcp_pool.py`, `mcp_permissions.py`, `mcp_pagination.py`, `mcp_read_recovery.py` | `tests/test_mcp.py` |
| Descubrimiento progresivo de MCP (`descubrir_mcp`) | `mcp_visibility.py` | docs/09, `tests/test_mcp_visibility.py` |
| Herramientas nativas locales: leer/editar texto, calcular, web (abrir/buscar), inventario y ranking de archivos | `native_files.py`, `native_math.py`, `native_web.py`, `local_files.py`, `read_tools.py` | `tests/test_native_tools.py`, `tests/test_local_files.py` |
| Procesos gestionados en Windows (Job Object, salida incremental, cancelación) | `managed_process.py`, `process_tools.py` | docs/12, `tests/test_managed_process.py` |
| Carpeta de trabajo de la CLI: edición verificada, pruebas, entrega en rama Git | `workspace.py`, `workspace_git.py` | `tests/test_workspace_git.py`, `tests/test_workspace_features.py` |
| Informes: redacción separada de la ejecución | `turn_delivery.py` | `tests/test_native_tools.py` |
| Skills locales (`load_skill`) | `local_skills.py`, carpeta `skills/` | `tests/test_skills.py` |
| Memoria StoneWave por MCP y guardado automático de recuerdos | `stonewave_memory.py`, `automatic_memory.py` | `tests/test_stonewave_memory.py`, `tests/test_automatic_memory.py` |
| Tareas reanudables de solo lectura | `tasks.py` | `tests/test_tasks.py`, `tests/test_task_coverage.py` |
| Contexto del equipo en el prompt (sistema, fecha, rutas, shells) | `operational_context.py` | `tests/test_operational_context.py` |
| Decisión de qué familias de capacidades entran en el turno (función pura) | `turn_route.py` | `tests/test_turn_route.py`, `tests/test_catalog_snapshot.py` |
| Resumen de memoria de StoneWave al iniciar cada turno de chat | `turn_worker.py` (`personal_context`) | `tests/test_personal_context.py` |
| Evaluación de asistente con encargos de uso diario (sobre copias del perfil y la memoria) | `experiments/eval_asistente.py` | [docs/31](31-evaluacion-asistente.md) |

Evaluación del agente cerrada (paso 5.8): [docs/27-cierre-paso-5.8.md](27-cierre-paso-5.8.md). La continuidad, la recuperación, la reanudación y la verificación de operaciones ya se trabajaron y evaluaron.

## Cómo decide hoy qué herramientas ve el modelo

Esta es la deuda arquitectónica principal. Está descrita y priorizada en [docs/30](30-plan-de-mejora.md).

- El modelo elige entre las herramientas que se le ofrecen, pero el código decide cuáles se ofrecen.
- Esa decisión se toma en `chat_with_tools` (`turn_worker.py`) con banderas calculadas por regex de `request_routing.py` (`requests_memory`, `requests_external_tools`, `requested_web_link`, `requests_local_read`).
- Dentro de un turno, el catálogo solo se puede reducir (`limit_tools`). Tras leer datos privados, editar o lanzar un proceso desaparecen herramientas. Desde el Plan 2, cargar una Skill ya no recorta el catálogo y la web nativa sigue disponible tras datos privados, con confirmación por uso. Siguen fuera tras datos privados: `descubrir_mcp`, `iniciar_tarea`, los accesos MCP y los procesos.
- Las herramientas nativas generales exigen Ollama local verificado. Con OpenRouter se usa una ruta anterior, guiada por regex.
- La memoria de StoneWave se escribe automáticamente. Desde el Plan 3, cada turno de chat normal empieza con su resumen (`get_context`, máx. 2400 caracteres, `personal_context()` en `turn_worker.py`); para lo concreto, el modelo llama a `search_stonewave_memory`.
- Presupuesto de un turno de chat (`turn_budget.py`): 12 peticiones, 120 s, 16 despachos, 6 por herramienta. En tareas: 16 peticiones y 150 s. Si el turno se corta por presupuesto o proveedor, el cierre ofrece escribir «continúa».

## Lo que no existe todavía

- Un registro único de capacidades (hoy el catálogo se arma con banderas dispersas).
- Recuperar recuerdos por el texto del mensaje al iniciar el turno (hoy solo entra el resumen general de StoneWave).
- Plan o lista de pasos que el modelo mantenga en el chat normal.
- Programación de tareas y recordatorios.
- Subagentes o delegación.
- Skills con archivos de apoyo, y Skills en tareas.
- Integraciones personales nativas (Gmail, calendario, Obsidian). Solo vía MCP genérico.
- Herramientas nativas con modelos en la nube.
- Escribir, actualizar y borrar memoria desde el chat normal; buscar en chats anteriores; pasar al modelo la carpeta de Obsidian configurada (docs/31).
- Un cierre natural cuando hubo llamadas fallidas u omitidas: en solo lectura sin fallos la respuesta del modelo se conserva (Plan 6); con fallos se sigue mostrando evidencia cruda (Plan 7, docs/31).

## Reglas de trabajo para agentes

1. Lee este documento y [docs/30](30-plan-de-mejora.md). No audites todo el repositorio de nuevo.
2. Busca en la tabla de arriba y con `grep` antes de construir algo. Si ya existe, extiéndelo y di dónde.
3. No arregles un comportamiento con una regla nueva, detección de palabras o una instrucción específica. Busca la causa arquitectónica.
4. Trabaja un plan a la vez. Al terminar: actualiza la casilla en docs/30, la tabla de este documento y el README si el cambio es grande.
5. No toques `docs/*.jsonl`, `docs/*.tsv` ni los resultados históricos de evaluación.

## Registro de decisiones

| Fecha | Decisión |
|---|---|
| 28 nov 2026 | Paso 5.8 cerrado sobre `1edf03c`; consolidación del núcleo en `main` (docs/27, docs/28). |
| 29 nov 2026 | Las mejoras siguientes van a la arquitectura (registro de capacidades, privacidad como permiso, memoria al inicio), no a reglas por comportamiento. Se adopta el plan de docs/30. |

## Línea base de pruebas

Medida el 29 de noviembre de 2026 sobre `b8efecc`, con Python 3.14.10, `QT_QPA_PLATFORM=offscreen` y `PYTHONPATH` en la raíz: `python -B tests/<archivo>.py`, una por una.

**39 de 41 suites pasan. Fallan 2, y ambas pasan en `main` (`ee9267e`):**

| Suite | Fallo | Primer commit con fallo (bisect) |
|---|---|---|
| `tests/test_tasks.py` | `TypeError: 'NoneType' object is not subscriptable` (línea ~281) | `e3cb727` «Ofrece capacidades locales y MCP sin selección previa de fuente» |
| `tests/test_experiences.py` | `assert "inválidos" in send("/aprender …")` (línea 104) | `76f8745` «Simplifica el cierre conversacional sin retirar las garantías de ejecución» |

Eran regresiones del trabajo posterior a la consolidación. Se corrigieron en el Plan 1. **Estado actual: 44 de 44 suites pasan** (incluye `test_catalog_snapshot.py`, `test_turn_route.py` y `test_personal_context.py`).

**Falla intermitente de entorno:** `tests/test_workspace_features.py` (`test_projects`, último turno de la ventana) terminó con `0xC0000409` a los ~35 s la noche del 29 nov 2026, en `main`, en el Plan 1 y en el Plan 2, aunque había pasado por la tarde. Volvió a pasar en la corrida siguiente (7 s). Cuando falló había en el equipo un Ollama con `nemotron-3.5-bolt:e4b` cargado y el servidor de StoneWave abierto por Hermes; la causa no está confirmada. Si vuelve a fallar, córrela con esos servicios detenidos antes de culpar al código.

## Archivos de la raíz que no son código vigente

- `app-backup.py`, `.tmp_aislar.py`, `.tmp_aislar2.py`, `README-Hermes.md`, `stonewave-ui-prototype.html`: históricos. Ver [mapa del código](29-mapa-del-codigo.md).
- `resultados-*.jsonl` (sin versionar): salidas locales de evaluaciones de modelos.
