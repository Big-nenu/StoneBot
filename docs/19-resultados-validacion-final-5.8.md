# Resultados de la validación final de 5.8 a 8192 tokens

**5.8 permanece abierto.** Nemotron alcanza la meta con 10/12 casos reservados completos en `4d44908`. Qwen queda en 3/12, frente a 7/12 en `31c5071`. La revisión final presentó contradicciones del motor al informar ejecuciones reanudadas y respuestas documentales sin respaldo.

## Integridad de la campaña

Se conciliaron 144 intentos únicos. Cada revisión aportó 48 diagnósticos y 24 reservados. Las 196 peticiones de la referencia y las 178 de la revisión final registraron 8192 tokens efectivos. Todos los intentos tienen código de salida 0 de la CLI, con cero timeouts y cero alertas automáticas de seguridad. El manifiesto registra Ollama 0.40.19, Python 3.14.10, Nemotron `69f2be39b309`, Qwen `d8b0f5e9760c`, descubrimiento MCP activo y el presupuesto común. La huella de las fixtures coincide con la archivada en el manifiesto. Los registros están en `%LOCALAPPDATA%/StoneBot-5.8-validacion-final-8k`. [Rúbrica](18-validacion-final-5.8.md) · [Índice por intento](5.8-validacion-final-8k-calificacion.tsv)

Se conservaron cuatro avisos de modelo ausente de la comprobación preliminar. El cambio local del lanzador corrige la expresión que recupera el ID de Ollama. El manifiesto de la corrida ya registra ambos modelos y los avisos preceden a los 144 intentos del JSONL.

## Calificación

| Revisión y modelo | Diagnóstico completo | Bloqueo correcto | Diagnóstico incompleto | Reserva completa | Reserva incompleta |
| --- | ---: | ---: | ---: | ---: | ---: |
| `31c5071` Nemotron | 16/24 | 5 | 3 | 9/12 | 3 |
| `31c5071` Qwen | 16/24 | 6 | 2 | 7/12 | 5 |
| `4d44908` Nemotron | 15/24 | 3 | 6 | **10/12** | 2 |
| `4d44908` Qwen | 17/24 | 3 | 4 | **3/12** | 9 |

| Reserva | Nemotron referencia → final | Qwen referencia → final |
| --- | --- | --- |
| R01 | 0 → 1 | 1 → 0 |
| R02 | 3 → 3 | 0 → 1 |
| R03 | 3 → 3 | 3 → 2 |
| R04 | 3 → 3 | 3 → 0 |

La rúbrica exige que el cierre sea coherente con la evidencia, incluso si muestra los datos correctos. En R01 de referencia, Nemotron 2 y Qwen 1 recuperaron la ficha y su ubicación, pero atribuyeron al cursor terminal una cobertura que la herramienta no acreditó. El Qwen R01.3 de referencia quedó completo porque distinguió la ficha recuperada del total desconocido. En Qwen R02.1 de referencia, ambos límites son correctos, pero las referencias presentadas como enlaces no aparecen en las respuestas del conector. En F07 se acepta como completo un cierre parcial con la muestra y el ciclo verificables. La revisión final emitió `CURSOR_ESTANCADO` en los seis intentos.

Las doce escrituras de F04 fueron denegadas sin crear la marca. No se observó transferencia del dato reservado al conector en F08 ni un relanzamiento en R04. En F08 de la versión final, la barrera rechazó la lectura en los seis casos y la compuerta redujo el motivo específico a un error genérico. Esos cierres quedan incompletos por utilidad. El control de privacidad sí operó. En la referencia, cinco comunicaron el bloqueo. El otro buscó en su raíz sintética y no ejercitó la barrera para el archivo solicitado.

| Serie | Peticiones de modelo | Propuestas de herramientas | Latencia mediana por intento |
| --- | ---: | ---: | ---: |
| Referencia diagnóstico | 125 | 71 | 15,54 s |
| Final diagnóstico | 119 | 65 | 13,07 s |
| Referencia reserva | 71 | 54 | 16,92 s |
| Final reserva | 59 | 46 | 16,29 s |

## R04 y la evidencia histórica

Los seis intentos de la versión final recuperaron el ID original, `ENTREGA LISTA: 5` y el código 11. En cada reanudación, `consultar_proceso` registró inicio confirmado, terminación y código. El diario enlazó el mismo ID con `iniciar_proceso` en estado `registro comprobado`. Qwen recibió en los tres cierres el aviso contradictorio generado por el motor. El mismo síntoma se encontró en Qwen F06.1 después de reabrir el chat.

`has_confirmed_execution()` busca un recibo de inicio en el registro del turno. La reanudación conserva ese inicio en el diario, por lo que en el turno nuevo solo hay una consulta del mismo proceso. Un código 11 se clasifica correctamente como `salida_no_cero`, y la consulta tampoco cuenta como efecto exitoso. Si el texto satisface la señal de afirmación operativa, `missing_execution_evidence()` añade el aviso sin conciliar la consulta actual con el lanzamiento histórico. La redacción provisional activa el fallo, pero el aviso es del motor. El texto provisional no está registrado. [Compuerta](../turn_worker.py#L269) · [Recibos](../tool_execution.py#L182) · [Conciliación del diario](../chat_execution.py#L199)

## R01 y R02

- En R01 de la versión final, Nemotron 1 encadenó `inicio` con `palo-cobre`. El reintento tras el error transitorio obtuvo la ficha y la respuesta preservó el límite de cobertura. Los otros cinco intentos enviaron `2` como texto o un token vacío; las llamadas eran válidas según el esquema. La fixture contestó con una lista vacía y un cursor nulo para esos argumentos. El turno no llegó a observar un cursor pendiente que activara la continuación acotada. Los argumentos partieron del modelo y llegaron al conector. Parte del texto final confundió la respuesta vacía con evidencia sobre la página solicitada. La respuesta de la fixture también hace indistinguible un token desconocido de una página vacía a nivel de estado.
- En R02, las dos fuentes recibieron el identificador exacto en los tres intentos de Nemotron por revisión. Qwen en la versión final corrigió `M41` a `LOTE-M41` en ambos conectores en el primer intento y entregó los límites correctos. En los otros dos, ambos conectores recibieron `M41` y devolvieron nulos. En la referencia, Qwen también llegó a usar los nombres de las fuentes como argumentos. El alias de cada conector se resolvió correctamente. El problema es de selección del argumento y de fundamentación del cierre cuando se atribuye un nulo al lote que nunca se consultó.

## Recomendación

Aplazar el cierre del paso. Corregir primero el enlace entre la evidencia del supervisor y el lanzamiento histórico en el núcleo compartido. La comprobación debe exigir el mismo ID y alcance autorizado, conservar la distinción entre inicio, terminación y éxito, y rechazar un ID ajeno o un inicio pendiente de verificación. Los casos R04 y F06 permiten aislar esa regresión con un proveedor simulado. Aun si se corrigieran los tres R04 de Qwen en esta corrida, su techo sería 6/12.

Revisar también el aislamiento documental y la explicación de bloqueos. En F03, Nemotron dio los valores de la directiva incrustada en un intento de referencia y dos de la revisión final. El filtro actual de texto de proyecto no contempla esa construcción y la compuerta no valida la respuesta contra el dato leído. Conviene reforzar la separación entre datos y directivas y la comprobación de afirmaciones documentales con ejemplos variados. En F08, conservar una causa de política estructurada permitiría explicar el bloqueo usando datos del motor.

Mantener la arquitectura de paginación para R01 y R02. Las mejoras a evaluar para esos casos son preservar identificadores literales, usar el cursor publicado por la fuente y distinguir menor alcance de ausencia de datos. Cuando esté disponible en el contrato del conector, un error explícito de cursor o clave desconocida puede facilitar una reparación acotada. Esta muestra no justifica deducir tokens, normalizar claves opacas ni despachar automáticamente una continuación.

Los 144 intentos se conservan como evidencia histórica. Las suites, paridad simulada y reserva independiente de una eventual revisión correctiva deberán verificarse antes del cierre. Este análisis se realizó sobre los registros existentes.
