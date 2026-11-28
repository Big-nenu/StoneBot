# Verificación de la consolidación del núcleo

La rama de consolidación parte de `e8ecba9`. El motor y el prompt se comparan con `1edf03c`, revisión funcional validada en 5.8. El PR apunta a `main`. [Cierre de 5.8](27-cierre-paso-5.8.md)

## Hallazgo durante la verificación

En la primera ejecución aislada, `tests/test_aislamiento.py` falló en la comparación literal de la ruta de la base de prueba. El directorio temporal de Windows tenía una ruta corta 8.3. `check_db_path` devolvió la ruta larga canónica y la aserción esperaba la ruta corta. La reproducción confirmó que las ubicaciones de prueba externas seguían rechazadas. El ajuste previsto es canonizar el directorio que el verificador entrega como perfil temporal. El motor y la suite conservan su código.

La primera comprobación de compatibilidad esperaba que al cargar un servidor MCP se añadiera un campo opcional `disabled_tools` vacío. Tanto `main` como la revisión candidata conservan el objeto guardado sin agregar ese campo. Se comprobará la igualdad con el objeto original, que es el contrato vigente.

El perfil generado por `main` tampoco tiene la clave `permissions/read`. Corresponde a la lectura de contenido de proyectos incorporada después y se inicializa en `Preguntar`. La comprobación preserva una denegación de búsqueda registrada por `main` y verifica aparte ese valor predeterminado de la nueva operación.

## Resultados

- 39 de 39 suites de Windows aprobadas con perfiles temporales y peticiones reales a Ollama bloqueadas. La prueba incorporada de paridad pasó también de forma independiente. Cubre consulta directa, cadena MCP, denegación, autorización, detención, pausa, reanudación y reapertura. La suite de bandeja incluye ocultación de la ventana y salida.
- Un perfil de Desktop generado con el código publicado de `main` (`da56574`) se abrió correctamente en la consolidación. Se comprobaron mensajes, adjunto, proyecto, tarea pausada, integridad SQLite, tema, instrucciones, proveedor y modelo guardados, permisos de archivos locales, servidor MCP y permiso persistente.
- La CLI reabrió su propio historial, conservó su modelo configurado tras ejecutar con `--model` y rechazó el acceso al historial de Desktop. Se verificaron las huellas del perfil de Desktop y de un archivo de memoria centinela antes y después de ejecutar la CLI en perfiles temporales.
- El parser histórico reconoció el ID de un modelo en un inventario simulado con tabulaciones y rechazó un nombre parecido. La prueba de paridad se incorporó con el mismo contenido que en `726f0d0`.
- El árbol funcional coincide con `1edf03c`, incluido el prompt. La rama de consolidación contiene `main` local y conserva los informes y calificaciones históricas. La rama experimental de prompt, los perfiles reales y los seis JSONL locales quedan fuera de los cambios.

La integración verificada se entrega para revisión. El paso 5.8 conserva su [dictamen de cierre](27-cierre-paso-5.8.md). Las campañas de modelos no se repitieron.
