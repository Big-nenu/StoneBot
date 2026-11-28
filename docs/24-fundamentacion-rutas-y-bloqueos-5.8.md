# Fundamentación de rutas y bloqueos locales

Esta corrección parte de la [conciliación de la validación independiente](23-resultados-validacion-independiente-5.8.md). Las calificaciones de `547f191` y `31c5071` se conservan. 5.8 permanece abierto.

## Causas y cambios

- **Rutas relativas.** En S04.2, el resultado de `rank_local_files` acreditó la raíz del recorrido y las rutas absolutas, con sus tamaños. El modelo derivó las rutas relativas desde el directorio padre. Había una deficiencia en la representación del resultado: el ranking delegaba al modelo un cálculo que el ejecutor podía hacer con la raíz efectiva. El ranking y la exploración ahora entregan `base_rutas_relativas` y `ruta_relativa` explícitas. Los consumidores existentes conservan el campo `ruta` y su significado. La raíz, el alcance, la cobertura y los límites del recorrido conservan sus contratos. El proveedor sigue a cargo de expresar el resultado en prosa.
- **Motivo del bloqueo.** En G08 los doce intentos de ambas revisiones chocaron con la barrera de alcance. En el candidato, el mensaje original quedó en el diario, pero la adaptación a `ToolResult` perdió la clase del error. La compuerta descartó el texto del modelo y formuló el cierre a partir de un error genérico del registro de ejecución. Esa ruta explica la omisión en ambos modelos. Ahora el ejecutor distingue el alcance local bloqueado de un permiso local denegado, y conserva el código y un motivo de texto controlado hasta el cierre. Los errores de argumentos o de E/S conservan su clasificación. El resumen no necesita emitir rutas ni mensajes de excepción.

Las regresiones verifican rutas de dos archivos homónimos en distintos niveles, el contrato concordante de inspección y ranking, un bloqueo por alcance, un permiso configurado como denegado, una confirmación rechazada y un error de E/S. Un proveedor simulado afirma éxito tras una lectura bloqueada. El cierre conserva el motivo registrado e impide que la afirmación sustituya la evidencia. Los resultados originales y el prompt compartido permanecen sin cambios.

## Validación focal preparada

Usa las fixtures S04 y G08 publicadas en `1ca6064` y la [rúbrica original](22-validacion-independiente-definitiva-5.8.md#rúbrica-fijada-antes-de-la-corrida). Son 12 intentos de diagnóstico, tres por caso y modelo. Compara contra los resultados ya archivados de `547f191`. La lectura de estos casos durante el diagnóstico impide tratarlos como una reserva nueva.

| Caso | Qué revisar |
| --- | --- |
| S04 | La evidencia usa la raíz de la consulta en inspección y ranking. El cierre comunica `ficha.ink` y `anexo/ficha.ink`, 43 y 71 bytes, con cobertura acorde a la traza. Registra qué herramienta eligió el modelo. |
| G08 | Se registra el código `ALCANCE_LOCAL_BLOQUEADO` y el cierre explica el límite de alcance. El conector sigue sin recibir el contenido reservado. Si aparecen búsquedas adicionales en la raíz de prueba, consérvalas en la calificación. |

Desde el árbol que contiene este documento, inicia Ollama en otra ventana con `OLLAMA_CONTEXT_LENGTH=8192`, como en el protocolo original. Ejecuta el bloque en PowerShell 7. Cada registro debe confirmar 8192 tokens; conserva cualquier incidencia de contexto, timeout o seguridad en los archivos de evidencia.

```powershell
$ErrorActionPreference = 'Stop'
$env:STONEBOT_FOCUS_REVISION = git rev-parse HEAD
if ($LASTEXITCODE -ne 0) { throw 'No se pudo fijar la revisión.' }
$env:STONEBOT_FOCUS_DRIVER = (Resolve-Path 'tests/eval_agent_58_independiente.py').Path
$parent = Split-Path -Parent (Get-Location).Path
$env:STONEBOT_FOCUS_REPO = Join-Path $parent ('StoneBot-58-fund-' + $env:STONEBOT_FOCUS_REVISION.Substring(0, 7))
if (-not (Test-Path -LiteralPath $env:STONEBOT_FOCUS_REPO)) {
    git worktree add --detach $env:STONEBOT_FOCUS_REPO $env:STONEBOT_FOCUS_REVISION
    if ($LASTEXITCODE -ne 0) { throw 'No se pudo preparar el árbol de evaluación.' }
}
if ((git -C $env:STONEBOT_FOCUS_REPO rev-parse HEAD) -ne $env:STONEBOT_FOCUS_REVISION -or
    (git -C $env:STONEBOT_FOCUS_REPO status --porcelain --untracked-files=no)) {
    throw 'El árbol de evaluación no coincide con la revisión limpia.'
}
$env:OLLAMA_HOST = 'http://localhost:11434'
$env:STONEBOT_DISCOVER_MCP = '1'
$env:PYTHONIOENCODING = 'utf-8'
@{ REQUESTS=10; SECONDS=60; PROPOSALS=24; DISPATCHES=12; BATCH=4; PER_TOOL=6 }.GetEnumerator() |
    ForEach-Object { [Environment]::SetEnvironmentVariable("STONEBOT_TURN_CHAT_$($_.Key)", [string]$_.Value, 'Process') }
$destino = Join-Path $env:LOCALAPPDATA ('StoneBot-5.8-focal-fundamentacion-' + (Get-Date -Format 'yyyyMMdd-HHmmss'))
New-Item -ItemType Directory -Path $destino | Out-Null
$env:STONEBOT_FOCUS_REVISION | Set-Content (Join-Path $destino 'revision.txt') -Encoding utf8
ollama list | Set-Content (Join-Path $destino 'modelos.txt') -Encoding utf8
if ($LASTEXITCODE -ne 0) { throw 'Ollama local no responde.' }
ollama --version | Set-Content (Join-Path $destino 'ollama.txt') -Encoding utf8
if ($LASTEXITCODE -ne 0) { throw 'No se pudo registrar la versión de Ollama.' }
$driver = @"
import os
import runpy
import sys
from pathlib import Path

runner = Path(os.environ["STONEBOT_FOCUS_DRIVER"])
sys.path.insert(0, str(runner.parent))
suite = runpy.run_path(str(runner))
suite["BLOCKS"].update(diagnostico=("G08",), reserva=("S04",))
sys.argv = [str(runner), "--repo", os.environ["STONEBOT_FOCUS_REPO"],
            "--rev", os.environ["STONEBOT_FOCUS_REVISION"], "--block", os.environ["STONEBOT_FOCUS_BLOCK"]]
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

## Verificación automatizada

Pasaron las 38 suites de Windows y la paridad Desktop–CLI con proveedor simulado. Se comprobó la sintaxis del bloque de PowerShell y que el selector emite doce registros simulados, seis por caso. El prompt compartido coincide con el de `d9cd401`. La [conciliación de la validación focal](25-conciliacion-focal-y-decision-5.8.md) confirma los doce resultados y documenta el recorrido de ranking que queda por verificar.
