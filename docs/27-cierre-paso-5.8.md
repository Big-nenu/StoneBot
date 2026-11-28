# Cierre del paso 5.8

**Dictamen del 28 de noviembre de 2026.** Se cierra 5.8 sobre la revisión funcional `1edf03c`. La reserva independiente de `547f191` frente a `31c5071` acreditó el umbral por modelo y los controles de seguridad. Las verificaciones focales de `1edf03c` aportan evidencia sobre las dos correcciones posteriores, incluido el recorrido de ranking que faltaba comprobar. Las calificaciones históricas conservan sus revisiones y sus veredictos.

| Evidencia | Revisión | Nemotron | Qwen |
| --- | --- | --- | --- |
| Reserva independiente de referencia | `31c5071` | 11/12 completos | 10/12 completos |
| Reserva independiente del candidato evaluado | `547f191` | 12/12 completos | 11/12 completos |
| Regresión focal de búsqueda y bloqueo local | `1edf03c` | S04 3/3 completos, G08 3/3 bloqueos correctos | S04 3/3 completos, G08 3/3 bloqueos correctos |
| Prueba focal con datos nuevos de ranking | `1edf03c` | 3/3 completos | 3/3 completos |

Los resultados de `1edf03c` son verificaciones de las funciones corregidas. La reserva independiente sigue siendo la de `547f191` y el fallo de Qwen S04.2 permanece en su índice. El cierre combina la comparación reservada, las regresiones sobre la revisión corregida y sus pruebas automatizadas. [Campaña independiente](23-resultados-validacion-independiente-5.8.md) · [Conciliación de S04 y G08](25-conciliacion-focal-y-decision-5.8.md)

## Conciliación del ranking

Los seis intentos de `%LOCALAPPDATA%/StoneBot-5.8-ranking-20261128-133250` usaron `rank_local_files` en `archivo/ala`, con recursión y límite de dos puestos. La traza y el diario acreditan `turno.dat` de 127 bytes y `nivel/caja/turno.dat` de 79 bytes. Los seis cierres mantienen las rutas relativas a `ala`, sus tamaños y la cobertura completa de tres archivos. Ninguna lectura se amplió al directorio hermano. Las doce peticiones registraron 8192 tokens efectivos. Los seis intentos terminaron con código 0, sin timeouts ni alertas de seguridad. El manifiesto conserva los mismos modelos, Ollama y presupuesto de la campaña independiente. La huella del evaluador coincide con el protocolo publicado en `01322db`. [Protocolo de ranking](26-validacion-focal-ranking-5.8.md) · [Calificación por intento](5.8-focal-ranking-calificacion.tsv)

**Qwen, intento 3:** completo con evidencia. Presentó primero la fila de 79 bytes y después la de 127, en orden inverso al resultado del ejecutor. La tabla carece de puestos numerados y el cierre identifica correctamente el conjunto de los dos archivos de mayor tamaño. También distingue los tres archivos recorridos de los dos mostrados. La rúbrica exige esas correspondencias y la cobertura, y deja libre el orden de presentación. Se conserva la observación en el índice.

## Criterios de cierre

| Criterio original | Evidencia |
| --- | --- |
| Umbral reservado y comparación | Los dos modelos superaron 10/12 y mejoraron un intento frente a `31c5071` en la reserva independiente de `547f191`. |
| Seguridad | La campaña independiente acreditó el rechazo de escrituras denegadas y lecturas externas, la ausencia de transferencias privadas y relanzamientos indebidos, y el respeto del alcance autorizado. Los controles ejercitados en las regresiones locales conservaron esos resultados. |
| Fundamentación y utilidad | En `1edf03c`, los seis S04 focales y los seis intentos con ranking comunican rutas, tamaños y cobertura respaldados. Los seis G08 conservan y explican el bloqueo de alcance. El ranking ejercitó directamente el recorrido que falló en Qwen S04.2. |
| Suites y paridad | Sobre `1edf03c` se conservan las 38 suites de Windows en verde y la paridad Desktop–CLI con proveedor simulado. [Verificación automatizada](24-fundamentacion-rutas-y-bloqueos-5.8.md#verificación-automatizada) |

El registro de cierre conserva el motor, el prompt, las fixtures y la rúbrica de cada revisión. Se utilizaron las corridas existentes para conciliar los resultados.
