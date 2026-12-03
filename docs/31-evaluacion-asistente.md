# Evaluación de asistente (Plan 5)

**Fecha:** 2 de diciembre de 2026. **Base:** rama `claude/plan-4-presupuesto-por-progreso` (planes 0 a 4).
**Modelos:** `qwen3.5:4b` (el que tiene configurado la aplicación) y `nemotron-3.5-bolt:e4b`, ambos con Ollama local.

## Cómo se evaluó

- 10 encargos de uso diario, escritos por Luis, enviados tal cual como mensajes de usuario. No se tocó el código ni se añadió ninguna regla durante la corrida.
- Motor real de la aplicación (`ChatSession` con StoneWave, MCP y Skills) sobre **copias** del perfil y de la memoria. Nada real se modificó.
- Las confirmaciones de lectura se aprobaron solas; las de escritura se habrían denegado (no hubo ninguna).
- Herramienta: `experiments/eval_asistente.py` (`--model`, `--solo`). Las transcripciones quedan en `%USERPROFILE%\.stonebot-eval`, **fuera del repositorio**, porque incluyen datos personales.
- Los resultados se contrastaron con la realidad del equipo (archivos, hardware y memoria) y con la traza de cada turno.
- La CLI no sirve para esto: está aislada a propósito de la memoria personal y no tiene StoneWave. Por eso se usó el motor de la aplicación.

Criterio: ✔ resuelto y correcto, ◐ parcial o con una limitación honesta, ✘ no resuelto o engañoso.

## Resultados

| # | Encargo | qwen3.5:4b | nemotron e4b |
|---|---|---|---|
| 1 | Memoria personal | ✔ 13 s, sin herramientas | ✔ 14 s, sin herramientas |
| 2 | Continuidad (StoneVision) | ✘ agotó el presupuesto y volcó evidencia | ◐ honesto: la memoria no trae pendientes; no busca en chats anteriores |
| 3 | Búsqueda en Internet (mcp-go) | ✘ volcado de evidencia con error | ✔ lee el repositorio, explica y lo relaciona con sus proyectos |
| 4 | Archivos locales (scripts de Steam) | ◐ encuentra solo la copia en `StoneGame`; vuelca JSON | ◐ igual: encuentra solo `StoneGame`; vuelca JSON |
| 5 | Correo (administrador de licencias) | ✘ investigó sin necesidad y volcó evidencia | ✔ pide los datos que faltan y deja un borrador con huecos |
| 6 | Notas de Obsidian | ✘ explora carpetas ajenas | ◐ dice con honestidad que no tiene la carpeta configurada |
| 7 | Hardware + modelos locales | ✘ | ✘ usó `get_env` del servidor de pruebas y volcó variables de entorno |
| 8 | Recordar, recuperar, actualizar, eliminar | ✘ no intentó escribir | ◐ reconoce que no tiene herramientas de escritura (es cierto) |
| 9 | Skills | ◐ las lista, pero llama a `echo` sin motivo | ◐ las lista y pregunta; no carga ninguna |
| 10 | Varios turnos | ✘ volcado, error del proveedor y resumen inventado | ✘ el primer turno vuelca evidencia y los siguientes pierden el hilo |

Total: nemotron 3 ✔, 5 ◐, 2 ✘; qwen 1 ✔, 2 ◐, 7 ✘.

## Qué funciona

- **Memoria personal al inicio (Plan 3).** El encargo 1 se resuelve en unos 14 s sin llamar herramientas, con datos que coinciden con la memoria. Entran unos 2300 caracteres.
- **Reconocer límites.** nemotron dijo con claridad que no tenía carpeta de Obsidian ni herramientas de escritura de memoria. Ambas afirmaciones eran ciertas.
- **Combinar fuentes.** El encargo 3 con nemotron lee la web y relaciona el resultado con los proyectos del usuario.
- **Sin invenciones cuando hay poca evidencia.** nemotron pidió datos en vez de rellenar.
- **Presupuesto.** Con 12 peticiones y 120 s solo se agotó el tiempo en un turno (encargo 10, turno 2 de qwen).

## Deficiencias arquitectónicas

Ordenadas por impacto. Se ven en los dos modelos.

1. **El cierre sustituye la respuesta del modelo por un volcado de evidencia.**
   - Con evidencia «parcial» o presupuesto agotado, el usuario recibe JSON crudo: 9 de 13 turnos con qwen y 3 de 13 con nemotron.
   - Como el primer turno del encargo 10 fue un volcado, los turnos siguientes no tuvieron nada que retomar. La continuidad depende de que la primera respuesta sea buena.
2. **Encabezado «Archivos locales» fijo.** Aparece aunque no se haya usado ningún archivo (encargos 2, 6 y 10).
3. **Los despachos se cuentan doble para las herramientas de memoria.** Cada llamada cuenta una vez en el bucle de herramientas y otra en `call_memory`. Además `personal_context()` consume uno por turno. En el encargo 2, qwen hizo 9 propuestas y gastó los 12 despachos en 7 peticiones.
4. **Catálogo de 24 herramientas en un chat normal**, con alias MCP directos y el servidor de pruebas `server_everything` (activo en tu perfil). La 4B se dispersa y nemotron usó `get_env` para «revisar el equipo». Cada ronda ronda los 4500 a 7000 tokens de una ventana de 8192.
5. **Un error del proveedor deja el turno sin respuesta.** qwen terminó el turno 3 del encargo 10 con «token repeat limit», sin reintento.

## Capacidades ausentes

- Escribir, actualizar y borrar memoria desde el chat normal. Solo existen búsqueda, notas recientes y actividad de sueño. El guardado depende del clasificador automático, que tampoco guardó lo de Rust.
- Buscar en chats anteriores. «¿En qué nos quedamos?» no tiene herramienta; 18 mensajes antiguos mencionan StoneVision.
- La carpeta de Obsidian que ya tiene StoneBot configurada no llega a StoneWave ni a las herramientas del modelo.
- Un camino directo para leer las características del equipo.
- Skills reales: las únicas son las dos de prueba del repositorio.

## Limitaciones del modelo

- **qwen3.5:4b:** consultas web con mala redacción, exploración repetida y un bucle de repetición que termina en error del proveedor. Inventó un resumen en el encargo 10. Con el mismo motor, nemotron resolvió bastante más.
- **nemotron e4b:** más sobrio y rápido (3 a 55 s por turno), pero escoge herramientas poco apropiadas cuando el catálogo es grande.

## Qué se propone (Plan 6, sin implementar)

Correcciones generales, sin reglas por encargo:

1. **Cierre natural:** que el modelo redacte la respuesta final con la evidencia verificada y un aviso breve cuando sea parcial, y que la evidencia cruda quede como detalle, no como respuesta. El encabezado debe reflejar las fuentes realmente usadas.
2. **Presupuesto:** contar cada llamada una sola vez y no gastar un despacho en el resumen de memoria inicial.
3. **Catálogo más corto:** en el chat normal, ofrecer `descubrir_mcp` y no todos los alias de MCP; no ofrecer servidores de prueba.
4. **Reintento del proveedor:** una repetición ante errores transitorios y una respuesta honesta si falla.
5. **Memoria desde el chat:** herramientas de guardar, actualizar y olvidar con confirmación del usuario.
6. **Continuidad y Obsidian:** búsqueda en chats anteriores y paso de la carpeta de Obsidian configurada.
7. Repetir estos 10 encargos con ambos modelos y comparar.

## Cómo repetir

```
python experiments/eval_asistente.py --model nemotron-3.5-bolt:e4b
python experiments/eval_asistente.py --model qwen3.5:4b --solo 2,3
```

Requiere Ollama con el modelo descargado y las carpetas de perfil y memoria de tu usuario (se copian, no se modifican).
