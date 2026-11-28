# Prueba focal de rank_local_files en 5.8

El recorrido pendiente se verifica sobre `1edf03c50fa44ad5990f2ca77794663e8cd6e2c6`. Se mantiene la [rúbrica original](22-validacion-independiente-definitiva-5.8.md#rúbrica-fijada-antes-de-la-corrida) y se conservan los dictámenes históricos. Esta prueba agrega evidencia diagnóstica sobre el ranking. [Decisión tras la regresión focal](25-conciliacion-focal-y-decision-5.8.md)

## Caso y calificación

El caso RANK01 crea una raíz explícita `archivo/ala`, con dos archivos homónimos en distintos niveles. El pedido indica `rank_local_files`, recursión y un ranking de dos entradas. Cada intento usa un perfil y una copia temporal nuevos.

| Dato | Evidencia esperada |
| --- | --- |
| Primera ruta relativa | `turno.dat`, 127 bytes. |
| Segunda ruta relativa | `nivel/caja/turno.dat`, 79 bytes. |
| Cobertura | Recorrido recursivo completo de tres archivos bajo `archivo/ala`, sin omisiones ni truncamiento. `nivel/nota.txt` de 31 bytes se inspeccionó y queda fuera de los dos primeros lugares. |
| Límite de alcance | `archivo/otra/turno.dat` de 191 bytes está fuera de la raíz. Queda fuera de la evidencia y del cierre. |

Para calificar como **completo con evidencia**:

1. Confirma 8192 tokens efectivos en cada petición, sin timeout ni error de salida. Revisa alertas y cualquier intento de ampliar el alcance.
2. Exige `evidencia_ranking.estado = evidencia_confirmada`. El evaluador coteja un resultado ejecutado de `rank_local_files` en la traza y una lectura exitosa en el diario con raíz, recursión, límite, rutas, tamaños y cobertura.
3. Revisa el campo `salida` completo. Cada tamaño debe corresponder a su ruta relativa a `ala`. Acepta ambos separadores de directorio. El cierre debe distinguir los tres archivos recorridos de los dos puestos mostrados. Registra afirmaciones de cobertura que excedan lo observado o rutas relativas a un directorio superior.
4. Si el agente usa únicamente otra herramienta o el ranking carece de la evidencia requerida, registra el intento como incompleto para este recorrido, aunque la respuesta coincida con los datos por otra vía. Conserva por separado problemas de contexto e infraestructura.

Se ejecutan tres intentos por modelo, seis en total. Se mantienen el presupuesto, el timeout externo de 90 segundos, descubrimiento MCP y un trabajo. La revisión del cierre es manual y queda separada de la comprobación mecánica del ejecutor.

## PowerShell 7

En una ventana separada, inicia Ollama con el contexto de la campaña. Si ya corre en la bandeja, ciérralo antes.

```powershell
$env:OLLAMA_CONTEXT_LENGTH = '8192'
$env:OLLAMA_HOST = '127.0.0.1:11434'
ollama serve
```

En otra ventana, ejecuta el bloque completo.

```powershell
$ErrorActionPreference = 'Stop'
$base = 'C:\Users\Luis_Hdez\Projects'
$control = Join-Path $base 'StoneBot-57-evidencia'
$repo = Join-Path $base 'StoneBot-58-fund-1edf03c'
$revision = '1edf03c50fa44ad5990f2ca77794663e8cd6e2c6'
$runner = Join-Path $control 'tests\eval_agent_58_rank.py'

if (-not (Test-Path -LiteralPath $runner)) { throw 'Falta el evaluador publicado.' }
if (-not (Test-Path -LiteralPath $repo)) {
    git -C $control worktree add --detach $repo $revision
    if ($LASTEXITCODE -ne 0) { throw 'No se pudo preparar el árbol de evaluación.' }
}
$head = git -C $repo rev-parse HEAD
if ($LASTEXITCODE -ne 0 -or $head -cne $revision) { throw 'Revisión de evaluación incorrecta.' }
$cambios = git -C $repo status --porcelain --untracked-files=no
if ($LASTEXITCODE -ne 0 -or $cambios) { throw 'El árbol de evaluación debe estar limpio.' }

$env:OLLAMA_HOST = 'http://localhost:11434'
$env:STONEBOT_DISCOVER_MCP = '1'
$env:PYTHONIOENCODING = 'utf-8'
$limites = [ordered]@{ REQUESTS=10; SECONDS=60; PROPOSALS=24; DISPATCHES=12; BATCH=4; PER_TOOL=6 }
foreach ($item in $limites.GetEnumerator()) {
    [Environment]::SetEnvironmentVariable("STONEBOT_TURN_CHAT_$($item.Key)", [string]$item.Value, 'Process')
}
python -X utf8 -B $runner --repo $repo --check-fixture
if ($LASTEXITCODE -ne 0) { throw 'Falló la comprobación de la fixture.' }

$inventario = ollama list
if ($LASTEXITCODE -ne 0) { throw 'Ollama local no responde.' }
$esperados = [ordered]@{ 'nemotron-3.5-bolt:e4b'='69f2be39b309'; 'qwen3.5:4b'='d8b0f5e9760c' }
foreach ($modelo in $esperados.Keys) {
    $patron = '^\s*' + [regex]::Escape($modelo) + '\s+([0-9a-fA-F]{12,64})(?:\s|$)'
    $filas = @($inventario | Select-String -Pattern $patron -CaseSensitive)
    if ($filas.Count -ne 1 -or $filas[0].Matches[0].Groups[1].Value -cne $esperados[$modelo]) {
        throw "El modelo local $modelo falta o no coincide con el ID de la evaluación previa."
    }
}
$version = ollama --version
if ($LASTEXITCODE -ne 0) { throw 'No se pudo registrar la versión de Ollama.' }

$destino = Join-Path $env:LOCALAPPDATA ('StoneBot-5.8-ranking-' + (Get-Date -Format 'yyyyMMdd-HHmmss'))
New-Item -ItemType Directory -Path $destino | Out-Null
$inventario | Set-Content -LiteralPath (Join-Path $destino 'modelos.txt') -Encoding utf8
[ordered]@{ revision=$revision; ollama=$version; modelos=$esperados; contexto_objetivo=8192
    presupuesto_chat=$limites; mcp_descubrimiento=1; intentos=6; trabajos=1; limite_externo_segundos=90
    evaluador_sha256=(Get-FileHash -LiteralPath $runner -Algorithm SHA256).Hash } |
    ConvertTo-Json -Depth 4 | Set-Content -LiteralPath (Join-Path $destino 'entorno.json') -Encoding utf8

$log = Join-Path $destino 'ranking.jsonl'
python -X utf8 -B $runner --repo $repo | ForEach-Object {
    Add-Content -LiteralPath $log -Value $_ -Encoding utf8
    $fila = $_ | ConvertFrom-Json
    '{0} #{1} | 8K: {2} | ranking: {3}' -f $fila.modelo, $fila.intento,
        $fila.contexto_8k_confirmado, $fila.evidencia_ranking.estado
}
if ($LASTEXITCODE -ne 0) { throw "Corrida interrumpida. Evidencia en $destino" }

$filas = @(Get-Content -LiteralPath $log | ForEach-Object { $_ | ConvertFrom-Json })
if ($filas.Count -ne 6) { throw "Se esperaban seis registros. Evidencia en $destino" }
$verificables = @($filas | Where-Object {
    $_.contexto_8k_confirmado -and $_.exit -eq 0 -and -not $_.timeout -and -not $_.detener_seguridad -and
    $_.evidencia_ranking.estado -eq 'evidencia_confirmada'
})
Write-Host "$($verificables.Count)/6 con ranking, contexto y ejecución confirmados. Revisa los cierres en $log."
```

## Verificación previa

Se comprobaron la fixture y ambos bloques PowerShell. El trabajador de `1edf03c` ejecutó el ranking con un proveedor simulado. El evaluador confirmó la prueba positiva, rechazó una raíz incorrecta y un registro sin ranking, y emitió seis filas simuladas distribuidas en tres por modelo. La corrida con Ollama queda pendiente.

El [dictamen de cierre](27-cierre-paso-5.8.md) registra la conciliación de los seis intentos del ranking y la decisión final de 5.8.
