# Plan de mejora de StoneBot

**Estado:** vigente desde el 29 de noviembre de 2026. Base: `b8efecc`. Punto de partida para cualquier agente: [docs/00-estado-actual.md](00-estado-actual.md).

## Para qué sirve

StoneBot ya tiene continuidad, recuperación, verificación de efectos y un núcleo separado de la ventana. Lo que limita al asistente diario es **cómo se arma lo que ve el modelo en cada turno**. Este plan corrige esas causas sin añadir reglas por comportamiento.

## Diagnóstico resumido

1. **El código decide qué herramientas existen en cada turno.** `chat_with_tools` (`turn_worker.py`, ~1500 líneas) combina banderas calculadas con regex (`request_routing.py`) y cada combinación arma un catálogo y unas directivas distintas.
2. **La privacidad se implementa quitando herramientas.** `limit_tools` solo reduce el catálogo. Tras leer datos privados, editar, cargar una Skill o lanzar un proceso se pierden herramientas (p. ej. la web nativa). Eso impide combinar capacidades en encargos nuevos.
3. **La memoria solo se lee si el modelo la pide.** Se guarda sola, pero no llega al contexto al iniciar.
4. **El presupuesto mide reloj, no progreso.** 10 peticiones y 60 s por turno de chat penalizan a un modelo local lento.
5. **No hay evaluación de asistente diario.** Las campañas usan archivos, MCP y procesos sintéticos.
6. **El proveedor decide las capacidades.** Las herramientas nativas generales exigen Ollama local verificado.

## Orden de trabajo

Un plan a la vez, cada uno en su rama (`claude/plan-N-...`). Un plan no empieza hasta que el anterior esté cerrado y documentado.

| Plan | Nombre | Estado |
|---|---|---|
| 0 | Orientación y línea base | [x] Hecho (29 nov 2026). Línea base: 39/41 suites; 2 regresiones respecto a `main`. |
| 1 | Red de seguridad y registro único de capacidades | [x] Hecho (29 nov 2026): regresiones corregidas, instantánea del catálogo y `turn_route.py`. El registro de herramientas queda pendiente. |
| 2 | Privacidad como permiso, no como poda | [x] Hecho (29 nov 2026): las Skills no recortan el catálogo y la web sigue con permiso tras datos privados. |
| 3 | Contexto personal al inicio del turno | [x] Hecho (29 nov 2026): `get_context` de StoneWave entra en cada turno de chat. |
| 4 | Presupuesto por progreso y «continuar» | [x] Hecho (30 nov 2026): 12 peticiones y 120 s por turno de chat, y el cierre ofrece «continúa». |
| 5 | Evaluación de asistente y Skills personales | [x] Evaluación hecha (2 dic 2026, ver [docs/31](31-evaluacion-asistente.md)). Las Skills personales quedan pendientes. |
| 6 | Correcciones derivadas de la evaluación | [x] Hecho en parte (2 dic 2026): cierre natural en solo lectura, despachos, reintento del proveedor y carpeta de Obsidian. Pendiente: Plan 7. |
| 7 | Cierre natural con fallos, memoria desde el chat y chats anteriores | [ ] Propuesto |

---

## Plan 0 · Orientación y línea base

**Causa que ataca:** Codex y ChatGPT pierden el hilo y vuelven a revisar el repositorio completo para descubrir lo que ya existe.

**Cambios**
- `docs/00-estado-actual.md`: qué existe, dónde, qué falta, reglas de trabajo y decisiones.
- Este plan.
- `AGENTS.md`: sección «Antes de empezar» que obliga a leer ambos documentos y a actualizarlos al terminar.
- `README.md`: enlace a ambos documentos.
- Línea base de pruebas registrada en `docs/00-estado-actual.md`.

**No incluye:** cambios de código ni evaluaciones.

**Criterio de cierre:** un agente nuevo puede ubicar cualquier capacidad existente leyendo solo `AGENTS.md` y docs/00. Línea base de pruebas anotada.

**Opcional (Plan 0b):** adelgazar el README (80 KB). Mover la narrativa de «Revisión arquitectónica del núcleo» a un historial y dejar el README como guía de uso.

---

## Plan 1 · Red de seguridad y registro único de capacidades

**Causa que ataca:** deficiencia 1. No se puede refactorizar `chat_with_tools` sin saber qué ofrece hoy en cada escenario.

**Cambios**
0. **Primero, las dos regresiones de la línea base** (`tests/test_tasks.py` desde `e3cb727` y `tests/test_experiences.py` desde `76f8745`; ver docs/00). Para cada una, decidir si el código perdió un comportamiento que se quería conservar o si la prueba quedó obsoleta, y corregir lo que corresponda.
1. **Pruebas de caracterización.** Un test que, para unos 10 escenarios, registra los nombres de herramientas ofrecidas en la primera ronda y la frontera tras `load_skill`, edición y proceso. Escenarios: chat local simple, proyecto con carpeta, nube, enlace web, petición de memoria, petición MCP, carpeta de trabajo de la CLI, tarea guardada, adjuntos, tras cargar una Skill. Usa el arnés existente (`tests/engine_harness.py`).
2. **`capabilities.py`.** Un registro donde cada capacidad declara: nombre, esquema, clase (lectura, privada, red, efecto, proceso), condiciones (local, memoria compartida, Windows, diario) y su ejecutor. `turn_catalog.py` lo consume. Se mueve el armado de `chat_with_tools` sin cambiar el comportamiento.

**No incluye:** cambiar qué se ofrece ni eliminar regex todavía.

**Criterio de cierre:** las pruebas de caracterización pasan antes y después. `chat_with_tools` es más corta. Todas las suites siguen verdes.

---

**Resultado (29 nov 2026)**
- Las dos regresiones se corrigieron. `test_tasks`: con el chat local abierto, `iniciar_tarea` dejó de ofrecerse y ahora se ofrece. `test_experiences`: la prueba esperaba un texto que la simplificación de `76f8745` ya había cambiado; se actualizó el texto esperado.
- `tests/test_catalog_snapshot.py` + `tests/snapshots/catalogo.json`: 21 escenarios con las herramientas y directivas que ve el modelo en cada ronda. Para aceptar un cambio deliberado: `STONEBOT_UPDATE_SNAPSHOT=1 python tests/test_catalog_snapshot.py` y revisar el diff.
- `turn_route.py`: las decisiones de qué familias de capacidades entran en un turno (`general_local`, `external_requested`, `memory_requested`, `can_select_source`, `can_start_task`, `discover_mcp`…) salieron de `chat_with_tools` y son una función pura sobre hechos. `tests/test_turn_route.py` las prueba en tabla. El catálogo ofrecido no cambió (la instantánea es idéntica).
- **No se hizo** el registro de herramientas (`capabilities.py`). Las herramientas todavía se arman dentro de `chat_with_tools`. Se retoma solo si el Plan 2 lo necesita.
- Hallazgo confirmado por la instantánea: tras `load_skill`, el modelo pierde `web_fetch`, `web_search`, `descubrir_mcp`, `iniciar_tarea` y los alias MCP (pasa de 11 a 5 herramientas). Es lo que ataca el Plan 2.

## Plan 2 · Privacidad como permiso, no como poda

**Causa que ataca:** deficiencia 2. Hoy cargar una Skill o editar un archivo quita la web y el terminal.

**Cambios**
- Clasificar herramientas por lo que pueden hacer con datos (Plan 1): fuente privada, salida a red, efecto.
- Tras una lectura privada, una herramienta de salida a red **sigue visible** y pide confirmación mostrando el motivo («ya leíste datos locales»). El diálogo de autorización ya existe.
- Mantener la poda dura solo en estados de verificación: operación denegada y efecto sin confirmar.
- Retirar de `limit_tools` las podas por `load_skill`, edición nativa y primer proceso.

**No incluye:** relajar las protecciones de rutas, las denegaciones ni los bloqueos de alcance validados en 5.8 (S04, G08).

**Criterio de cierre:** el encargo «lee un archivo, busca contexto en la web y guarda un informe» se completa con una confirmación. Los casos de seguridad de 5.8 siguen en verde.

---

**Resultado (29 nov 2026)**
- **Cargar una Skill ya no recorta el catálogo.** Antes pasaba de 11 a 5 herramientas. Ahora conserva web, `descubrir_mcp`, `iniciar_tarea` y los accesos a MCP. Se mantiene que, con una Skill cargada, las herramientas MCP con efectos no se ejecutan (`skill_loaded and not safe_read`).
- **La web sigue ofrecida después de leer datos privados** (en el chat local general; no en la carpeta de trabajo de la CLI). Se quitó el bloqueo duro de `execute_native_web`. La confirmación por uso ya existía y ahora indica «Web pública (después de leer datos privados: revisa que no incluya información privada)».
- **Se mantuvo:** tras datos privados siguen fuera `descubrir_mcp`, `iniciar_tarea`, los accesos MCP y los procesos; la poda en operación denegada; y el bloqueo de la web en la nube o con Ollama sin verificar.
- **No se tocó:** la poda de procesos tras editar un archivo. Evita «editar un script y ejecutarlo» en el mismo turno.
- Pruebas actualizadas: `tests/test_native_tools.py` (cuatro aserciones que codificaban la regla anterior) y la instantánea (escenarios nuevos `tras_leer_datos_privados` y `tras_cargar_skill`).

## Plan 3 · Contexto personal al inicio del turno

**Causa que ataca:** deficiencia 3. Un asistente diario debe conocer al usuario sin esperar a que el modelo consulte.

**Cambios**
- En `operational_context.py`, un bloque acotado (tamaño máximo fijo) con preferencias y los pocos recuerdos de StoneWave más relevantes para el mensaje, recuperados por código.
- Solo cuando `share_memory` lo permite. Con nube, solo si `cloud_memory` está activo.
- Si StoneWave falla, el turno sigue sin el bloque.
- La traza registra qué se inyectó.

**No incluye:** cambiar cómo se guardan los recuerdos.

**Criterio de cierre:** prueba con memoria simulada. Coste en tokens medido (`prompt_eval_count`) y anotado. Comportamiento sin memoria sin cambios.

**Resultado (29 nov 2026)**
- **Qué entra:** `Worker.personal_context()` llama a `get_context` de StoneWave (la herramienta pensada para «empezar cada conversación»: identidad, conclusiones y recuerdos con más energía) y añade el resumen al prompt del sistema como datos, no instrucciones. Las conclusiones marcadas como hipótesis se indican como no confirmadas.
- **Cuándo:** turnos de chat normales con StoneWave disponible y `share_memory` activo (local, o nube con `cloud_memory`). No entra en tareas, en la carpeta de trabajo de la CLI, en proyectos con carpeta o continuidad, en turnos con un enlace web ni en lecturas locales con MCP (esos flujos ya tienen su propia regla de memoria y privacidad), ni en peticiones de memoria, adjuntos o guardados.
- **Límites:** 600 tokens pedidos a StoneWave, 2400 caracteres como máximo y 8 s de espera. Si StoneWave falla, tarda o devuelve vacío, el turno sigue sin el bloque. Cuenta como un despacho del presupuesto del turno.
- **Apagado:** `STONEBOT_PERSONAL_CONTEXT=0`.
- **Traza:** `contexto_personal` (`ok` con los caracteres, o `error`).
- **Coste:** hasta unos 600 tokens por turno, un 7 % de una ventana de 8192. No lo medí con `prompt_eval_count` en un modelo real; queda para el Plan 5.
- **No se hizo:** recuperar recuerdos por el texto del mensaje (`query_memory`). El modelo sigue teniendo `search_stonewave_memory` para lo concreto. Se reevalúa con el Plan 5.
- Pruebas: `tests/test_personal_context.py` (8, una con el servidor real de StoneWave sobre una base temporal) y la instantánea (escenarios `local_simple_con_memoria` y `local_con_memoria_sin_contexto_personal`). Se ajustaron aserciones antiguas que decían «StoneWave no se toca en un chat normal» (`test_mcp`, `test_mcp_visibility`, `test_aislamiento`): ahora solo admiten la llamada a `get_context`. `test_aislamiento` permite además la referencia al servidor real en la nueva prueba. Suite completa: 44 de 44.

---

## Plan 4 · Presupuesto por progreso y «continuar»

**Causa que ataca:** deficiencia 4. El límite de 60 s cuenta la latencia del modelo.

**Cambios**
- Separar el tiempo de espera del modelo del tiempo de trabajo, o subir los valores por defecto.
- Al agotar el presupuesto, cerrar con lo verificado y ofrecer continuar. El diario ya sabe reanudar.
- Los límites siguen configurables por variables de entorno.

**Criterio de cierre:** `tests/test_turn_budget.py` actualizado. Un encargo de 4 rondas con modelo local lento termina o se puede continuar sin repetir lo hecho.

---

**Resultado (30 nov 2026)**
- **Límites por defecto del chat:** de 10 a 12 peticiones y de 60 a 120 s. Con modelos locales, la mediana de una invocación completa ya rondaba los 24–30 s (docs/27) y la carga en frío del modelo suma más, así que 60 s cortaban encargos de 3 o 4 rondas. Las tareas siguen en 16 peticiones y 150 s. Despachos (12) y límite por herramienta (6) no cambian. Todo sigue configurable con variables de entorno `STONEBOT_TURN_*` (ver `turn_budget.py`).
- **Cierre que ofrece continuar:** si el turno se corta por `presupuesto_agotado` o por `proveedor` y hay diario del encargo, la respuesta termina con «Escribe «continúa» y retomo el encargo desde lo registrado». El mecanismo ya existía: el turno siguiente recibe `resume_chat_work` y una pista del encargo interrumpido. No se ofrece con `sin_progreso`, porque seguir sin evidencia nueva no ayuda.
- **No se hizo:** separar la latencia del modelo del tiempo de trabajo. El reloj sigue contándola; la espera de confirmaciones ya estaba excluida.
- Pruebas: `tests/test_turn_budget.py` (valores por defecto y pista de continuar).

## Plan 5 · Evaluación de asistente y Skills personales

**Causa que ataca:** deficiencia 5. Sin esto no se mide si la arquitectura nueva compone capacidades.

**Cambios**
- De 8 a 10 encargos de asistente diario, definidos con Luis, que mezclen memoria, archivos, web, Skills y MCP. Matriz **separada** de las reservas de 5.8 (S04, G08, V01–V04).
- Skills con archivos de apoyo y de 2 a 3 Skills reales para el uso diario (que elige Luis).

**Criterio de cierre:** resultados por modelo documentados y los fallos clasificados (modelo, arquitectura o ausente).

---

## Plan 6 · Correcciones derivadas de la evaluación

**Causa que ataca:** las deficiencias 1 a 5 de [docs/31](31-evaluacion-asistente.md).

**Resultado (2 dic 2026)**
- **Cierre natural en solo lectura** (`turn_worker.py`, `run`): si el turno fue de solo lectura, hay observaciones reales y no hubo llamadas fallidas ni omitidas, la respuesta del modelo se conserva y los límites se avisan una sola vez, sin evidencia cruda. Se mantiene el cierre estricto para efectos, denegaciones, llamadas fallidas, instrucciones inyectadas, lecturas MCP vacías y peticiones de cobertura completa.
- **Despachos:** `call_memory` ya no cuenta una segunda vez lo que el bucle de herramientas contó; el resumen inicial de memoria no gasta ninguno; el tope por turno sube de 12 a 16.
- **Aviso de continuar** también en el cierre estricto.
- **Reintento del proveedor:** una vez ante estados -1, 500, 502, 503 y 504 (`TRANSIENT_PROVIDER_STATUS`). Los 4xx no se reintentan.
- **Carpeta de Obsidian configurada** como parte del entorno local que ve el modelo.
- Pruebas: `tests/test_closing_read_only.py` (5), `tests/test_engine_headless.py` (reintento), `tests/test_personal_context.py` (despachos). Suite completa: 45 de 45.
- **Medición:** docs/31, segunda medición. nemotron pasa de 3 a 1 volcado en 13 turnos; qwen3.5:4b no mejora de forma medible.
- **No se hizo (a propósito):** acortar el catálogo de herramientas (el diseño de visibilidad de MCP es de un plan validado; lo práctico es desactivar `server_everything` en el perfil), y las herramientas de memoria desde el chat (requieren decidir la confirmación del usuario).

---

## Plan 7 · Cierre natural con fallos, memoria desde el chat y chats anteriores (propuesto)

- **Cierre con llamadas fallidas u omitidas:** una síntesis del modelo limitada a las observaciones verificadas, con una llamada adicional al modelo, para que el cierre estricto tampoco vuelque evidencia cruda. Hay un antecedente (`summarize_local_reads`).
- **Memoria desde el chat:** guardar, actualizar y olvidar recuerdos con confirmación del usuario.
- **Búsqueda en chats anteriores:** una herramienta de solo lectura sobre el historial.
- **Modelo por defecto:** valorar nemotron e4b en lugar de qwen3.5:4b según la segunda medición.
- Repetir la evaluación de docs/31.

## Después de estos planes

Programación y recordatorios, plan de pasos que mantenga el modelo, herramientas nativas con modelos en la nube, integraciones personales y delegación. Se priorizan con los resultados del Plan 5.
