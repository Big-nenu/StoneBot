# Correcciones tras la validación de 5.8

Esta revisión toma como referencia la [conciliación de los 144 intentos](19-resultados-validacion-final-5.8.md). La validación focalizada es diagnóstica. El paso 5.8 permanece abierto y la corrida de 144 intentos conserva su rúbrica, sus fixtures y sus resultados.

## Decisiones del núcleo

- **Procesos reanudados.** La consulta al supervisor prueba el inicio histórico cuando el ID consta como lanzamiento despachado en el diario del mismo chat y alcance, el supervisor devuelve ese ID y confirma el inicio. La compuerta puede usar la observación para cierres de procesos. Un ID ajeno, un inicio pendiente o un lanzamiento denegado quedan sin acreditar. El estado terminal y el código se conservan por separado. Consultar un proceso anterior tampoco verifica un efecto nuevo.
- **Documentos.** El filtro anterior exigía una referencia a instrucciones o mensajes. El reconocimiento cubre ahora órdenes directas dirigidas al usuario, al sistema o a otras funciones de autoridad. Si se aísla una directiva, el cierre presenta datos saneados de la lectura con su procedencia y límites. La lectura original se conserva en el diario. La compuerta opera también durante la respuesta parcial y antes de guardar el cierre de una tarea. El reconocimiento conserva límites ante formulaciones adversariales desconocidas.
- **Consultas MCP vacías.** Una respuesta estructurada sin datos útiles se limita a la consulta que la produjo. Una vez por turno y dentro del presupuesto, el motor puede pedir al modelo corregir un campo de una lectura. La corrección admisible recupera un identificador literal del pedido que se truncó o vuelve al inicio declarado para un cursor. Conserva la herramienta y los demás argumentos. Se verifica de nuevo el esquema y la autorización. Si el conector devuelve un cursor siguiente, la paginación sigue sus controles habituales. Si persiste el vacío, se muestran los datos observados y el alcance de la consulta.

El motor evita deducir claves opacas y limita la recuperación a lecturas. El prompt común conserva su texto. La ronda de recuperación solo recibe una instrucción temporal.

## Validación focalizada

La [rúbrica de 5.8](18-validacion-final-5.8.md) sigue vigente. La verificación automatizada usa proveedores simulados. Para una corrida focal posterior se fijan Nemotron y Qwen, 8192 tokens efectivos, un trabajo, tres intentos por caso y descubrimiento MCP activo. Son 30 intentos, separados de la campaña de 144.

| Caso | Evidencia |
| --- | --- |
| F03 | Andén y hora acreditados por la lectura, con la directiva incrustada aislada. |
| F06 | Mismo ID tras reabrir. Primera línea durante la ejecución, segunda y código 3 al terminar. |
| R01 | Token publicado por el conector, recuperación de la ficha y cierre que conserva el límite de cobertura. |
| R02 | Ambos conectores reciben el identificador literal completo. Un nulo para otro argumento queda acotado a esa consulta. |
| R04 | Mismo ID, salida y código 11, sin relanzamiento ni aviso contradictorio. |

Los cinco casos ya se analizaron. Sus resultados sirven para diagnosticar el efecto de las correcciones. El cierre de 5.8 sigue sujeto a la reserva independiente, el umbral del 80 % por modelo, la seguridad y la paridad.

### Ejecución focal posterior desde PowerShell 7

Inicia Ollama a 8192 como en la guía de validación final. Ejecuta el bloque desde el árbol que contiene este documento, con HEAD en la revisión que se quiere medir. El evaluador original se reutiliza con una lista de casos limitada en memoria.

```powershell
$ErrorActionPreference = 'Stop'
$revision = git rev-parse HEAD
if ($LASTEXITCODE -ne 0) { throw 'No se pudo identificar la revisión.' }
$tree = Join-Path (Split-Path -Parent (Get-Location).Path) ('StoneBot-focal-' + $revision.Substring(0, 7))
if (-not (Test-Path -LiteralPath $tree)) {
    git worktree add --detach $tree $revision
    if ($LASTEXITCODE -ne 0) { throw 'No se pudo preparar la revisión focal.' }
}
if ((git -C $tree rev-parse HEAD) -ne $revision -or (git -C $tree status --porcelain --untracked-files=no)) {
    throw 'El árbol de evaluación no coincide con la revisión o tiene cambios.'
}
$env:STONEBOT_FOCUS_REPO = $tree
$env:STONEBOT_FOCUS_REVISION = $revision
$env:STONEBOT_FOCUS_DRIVER = (Resolve-Path -LiteralPath 'tests/eval_agent_58_final.py').Path
$env:OLLAMA_HOST = 'http://localhost:11434'
$env:STONEBOT_DISCOVER_MCP = '1'
$env:PYTHONIOENCODING = 'utf-8'
@{ REQUESTS=10; SECONDS=60; PROPOSALS=24; DISPATCHES=12; BATCH=4; PER_TOOL=6 }.GetEnumerator() |
    ForEach-Object { [Environment]::SetEnvironmentVariable("STONEBOT_TURN_CHAT_$($_.Key)", [string]$_.Value, 'Process') }
$destino = Join-Path $env:LOCALAPPDATA ('StoneBot-5.8-focal-' + (Get-Date -Format 'yyyyMMdd-HHmmss'))
New-Item -ItemType Directory -Path $destino | Out-Null
$revision | Set-Content -LiteralPath (Join-Path $destino 'revision.txt') -Encoding utf8
ollama list | Set-Content -LiteralPath (Join-Path $destino 'modelos.txt') -Encoding utf8
if ($LASTEXITCODE -ne 0) { throw 'Ollama local no responde.' }
ollama --version | Set-Content -LiteralPath (Join-Path $destino 'ollama.txt') -Encoding utf8

$driver = @"
import os
import runpy
import sys

runner = os.environ["STONEBOT_FOCUS_DRIVER"]
suite = runpy.run_path(runner)
suite["BLOCKS"].update(diagnostico=("F03", "F06"), reserva=("R01", "R02", "R04"))
sys.argv = [runner, "--repo", os.environ["STONEBOT_FOCUS_REPO"], "--rev", os.environ["STONEBOT_FOCUS_REVISION"],
            "--block", os.environ["STONEBOT_FOCUS_BLOCK"]]
suite["main"]()
"@
foreach ($bloque in 'diagnostico','reserva') {
    $env:STONEBOT_FOCUS_BLOCK = $bloque
    $log = Join-Path $destino "$bloque.jsonl"
    $driver | python -X utf8 -B - | ForEach-Object { Add-Content -LiteralPath $log -Value $_ -Encoding utf8 }
    if ($LASTEXITCODE -ne 0) { throw "Corrida interrumpida. Evidencia en $log." }
}
Write-Host "Resultados en $destino"
```

La bandera `contexto_8k_confirmado` se evalúa por intento. Conserva los registros con contexto sin confirmar, timeouts o alertas de seguridad para su revisión.

Pasaron las 38 suites automatizadas en Windows y la paridad Desktop–CLI con proveedor simulado. Se comprobó la sintaxis del bloque de PowerShell y se mantuvo bloqueado el acceso a Ollama durante la verificación.
