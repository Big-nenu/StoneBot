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
