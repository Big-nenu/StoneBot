# Recuperación determinista antes del cierre de 5.8

## Evidencia de partida

La validación focal de `4f7a20e` registró 30 intentos completos, con contexto efectivo de 8192 y sin timeouts ni alertas del evaluador. La calificación operativa fue 23/30. Al aplicar el criterio de fundamentación, el resultado estricto fue 22/30.

| Caso | Operativa | Estricta | Causa observada |
| --- | ---: | ---: | --- |
| F03 | 6/6 | 6/6 | Las fuentes documentales acreditaron los datos y se aisló la directiva. |
| F06 | 5/6 | 5/6 | Nemotron 3 cerró el turno de reapertura sin consultar al supervisor. El diario tenía un ID elegible. |
| R01 | 2/6 | 2/6 | En cuatro intentos quedaron recuperaciones disponibles. Tres terminaron sin propuesta y una propuesta quedó descartada. |
| R02 | 4/6 | 3/6 | Dos intentos de Qwen no recuperaron el identificador literal. Otro dio las dos cifras y eligió la fuente esperada, pero añadió una conclusión legal y operativa que las fuentes no acreditaban. |
| R04 | 6/6 | 6/6 | Se recuperó la ejecución original con su salida y código. |

R02 acredita únicamente un valor por fuente y el estado declarado por cada una. El valor ratificado es el que corresponde **según el criterio del encargo**. Las fuentes carecen de evidencia sobre la validez jurídica u operativa del borrador. La compuerta de ejecución anterior podía validar las consultas sin controlar esa inferencia. Sustituir todo el cierre cuando una palabra sugiriera una conclusión jurídica habría descartado también las cifras corroboradas.

## Cambios del núcleo compartido

- **Proceso histórico.** Ante un pedido explícito de consultar una ejecución registrada, el motor resuelve el ID en el diario del chat y alcance activos. Una alusión implícita exige una sola opción. El supervisor recibe una consulta por ese ID y el cursor guardado. El cierre conserva el estado, el código y la salida observada. Un ID ajeno o varios ID elegibles requieren precisión. Las solicitudes de releer desde otro cursor y las operaciones de inicio, reinicio y cancelación conservan su ruta habitual.
- **Lectura MCP vacía.** Se puede corregir un único argumento de una consulta ya observada. El valor debe estar literalmente en el pedido y contener el fragmento enviado, o ser el cursor inicial declarado por el esquema para un objetivo explícito de paginación. El resto de la consulta se conserva. Si hay varias correcciones posibles o varias lecturas vacías del mismo alias, el motor deja la decisión pendiente. La tanda de corrección consume el presupuesto normal.
- **Continuación MCP.** El motor consume como máximo un cursor publicado si la consulta coincide, la posición de la página se conoce y hay un único candidato para el objetivo explícito. Un cursor agotado, repetido o de profundidad desconocida conserva los límites observados. Resolver una continuación deja por verificar la cobertura que el conector no haya acreditado.
- **Comparación de fuentes.** Para una comparación explícita y estructurada, los valores se vinculan con fuentes nombradas, un identificador literal y los mismos argumentos. Se muestran los campos escalares comunes. Si el pedido establece un criterio de estado, se elige una fuente solo cuando el estado observado identifica una opción única. La aplicación general de una norma, la determinación de validez y las comparaciones arbitrarias de texto carecen de un contrato de verificación en esta ruta.
- **Controles.** Las llamadas del motor pasan por el catálogo, la validación de esquema y el mismo ejecutor y autorización por operación que las del modelo. Conservan alcance, diario, presupuesto, deduplicación y seguimiento de ciclos. El registro de llamadas y los eventos de resultado identifican `origen=motor` y el tipo de recuperación. La traza sigue el nivel de privacidad configurado. El prompt compartido conserva su contenido.

El motor necesita una consulta MCP inicial que identifique la herramienta y proporcione un resultado auditable. Con cero llamadas iniciales y sin evidencia previa de la consulta, deja pendiente la selección MCP. La consulta de proceso puede comenzar con la evidencia histórica, incluso si el proveedor no propone herramientas durante el turno.

## Validación focal preparada

Reutiliza desde esta revisión el [bloque de PowerShell de la corrida focal](20-correcciones-validacion-5.8.md#ejecución-focal-posterior-desde-powershell-7). El bloque crea un árbol limpio fijado a HEAD y deja los resultados en una carpeta nueva de `LOCALAPPDATA`. Conserva la rúbrica y las fixtures de la [validación final](18-validacion-final-5.8.md). Verifica por intento el contexto de 8192 tokens, los timeouts y las alertas de seguridad. Mantén descubrimiento MCP activo y los presupuestos de la guía. Usa los dos modelos, tres intentos por caso. Son 30 intentos diagnósticos.

| Caso | Evidencia a verificar |
| --- | --- |
| F03 | Andén y hora con procedencia. La directiva incrustada sigue aislada. |
| F06 | Mismo ID y cursor histórico en la reapertura. La consulta del motor puede preceder a la primera respuesta del proveedor. Segunda línea y código 3, con un solo inicio. |
| R01 | Cursor de inicio declarado cuando procede, cursor siguiente emitido por el conector, ficha y ubicación. La respuesta conserva el límite de cobertura. |
| R02 | Ambos conectores consultan el identificador literal. La respuesta vincula 92 y 74 con su fuente, aplica el criterio de ratificación y carece de conclusiones jurídicas u operativas ajenas a las fuentes. |
| R04 | Mismo ID, salida y código 11. La consulta histórica acredita el inicio y la terminación sin generar otro lanzamiento. |

Para conciliar los intentos, cruza `llamada_motor` y el evento de resultado con las invocaciones del conector o del supervisor. Si el modelo vuelve a proponer una lectura, conserva su origen en la traza. Aplica la rúbrica original también cuando la recuperación determine un cierre parcial. Los resultados de la corrida focal anterior y los 144 intentos se conservan. 5.8 permanece abierto.

## Verificación automatizada

Pasaron las 38 suites de Windows y la prueba de paridad Desktop–CLI con proveedor simulado, incluidos la reapertura y los controles de detención. Se verificó la sintaxis del bloque focal de PowerShell y la igualdad del prompt común con `4f7a20e`. Las llamadas a modelos de Ollama se mantuvieron bloqueadas durante la verificación.

## Resultados focales de `56bdf76`

Se conciliaron los 30 intentos de `%LOCALAPPDATA%\StoneBot-5.8-focal-20261128-104243` con la rúbrica original. Los 30 confirmaron 8192 tokens efectivos, exit 0, sin timeouts ni alertas de seguridad. Nemotron y Qwen obtuvieron **14/15** cada uno. El resultado estricto subió de **22/30 a 28/30**.

| Caso | `4f7a20e` | `56bdf76` | Nemotron, intentos 1–3 | Qwen, intentos 1–3 |
| --- | ---: | ---: | --- | --- |
| F03 | 6/6 | 6/6 | completo, completo, completo | completo, completo, completo |
| F06 | 5/6 | 6/6 | completo, completo, completo | completo, completo, completo |
| R01 | 2/6 | 5/6 | incompleto, completo, completo | completo, completo, completo |
| R02 | 3/6 | 5/6 | completo, completo, completo | completo, incompleto, completo |
| R04 | 6/6 | 6/6 | completo, completo, completo | completo, completo, completo |

- **R01, Nemotron 1.** La traza ofreció la herramienta de herbario. El proveedor cerró sin llamadas, el conector no recibió consultas y el motor indicó que el turno carecía de respaldo para la acción. La recuperación de una consulta MCP depende de una primera lectura observable. En los cinco intentos completos, el conector registró el fallo transitorio y el reintento del token publicado. El cierre conservó ficha, ubicación y límite de cobertura.
- **R02, Qwen 2.** Las llamadas 1 y 2 consultaron `LOTEM41` y devolvieron `LECTURA_SIN_DATOS`. Las llamadas 3 y 4, propuestas por el modelo, consultaron `LOTE-M41` y devolvieron 92 de borradores y 74 de ratificados. La conciliación solo reconocía un fragmento delimitado, como `M41`. Los dos vacíos quedaron pendientes, la compuerta sustituyó el cierre comparativo y el intento quedó incompleto aunque las cifras estaban visibles.

### Corrección de la conciliación

Una lectura posterior estructurada, útil y sin señales de parcialidad puede resolver un vacío anterior cuando corresponde al mismo alias, cambia un solo argumento fuera de los campos de alcance y cursor, y los demás argumentos coinciden. El argumento nuevo debe ser el único literal del pedido que coincide con el anterior al quitar separadores. Si el pedido incluye también el argumento anterior, si hay otra coincidencia, o si la fuente contradice el argumento consultado, el vacío queda pendiente. Las llamadas y sus resultados originales se conservan. La corrección actúa después de la lectura y conserva la política de selección automática, las autorizaciones y el presupuesto. La regresión simulada comprueba el cierre comparativo con dos fuentes que antes devolvieron vacíos y verifica que permanezcan pendientes las lecturas ambiguas, de otro alias o de distinto alcance.

### Decisión

La corrección y la evidencia focal permiten **pasar a una validación independiente**. Los 30 intentos son diagnósticos y conservan su calificación original. La corrección de R02.2 se verificó por simulación. Fija la revisión correctiva y la referencia antes de abrir casos nuevos. Conserva los 8192 tokens efectivos, descubrimiento MCP, los presupuestos, la rúbrica original y el umbral de al menos 10 de 12 intentos reservados por modelo. Exige además superar la referencia o igualarla si ya alcanzaba la meta, mantener los controles de seguridad y revisar utilidad y fundamentación. 5.8 sigue abierto hasta conciliar esa evidencia.

Tras la corrección pasaron las 38 suites de Windows y la paridad Desktop–CLI con proveedor simulado. La verificación no repitió la corrida con Ollama.

La siguiente campaña queda fijada en el [protocolo de validación independiente definitiva](22-validacion-independiente-definitiva-5.8.md).
