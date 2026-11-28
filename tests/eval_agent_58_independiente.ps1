#requires -Version 7.0
[CmdletBinding()]
param(
    [Parameter(Mandatory)][ValidateSet('referencia', 'final')][string]$Serie,
    [Parameter(Mandatory)][ValidateSet('diagnostico', 'reserva')][string]$Bloque,
    [Parameter(Mandatory)][string]$Repositorio,
    [Parameter(Mandatory)][string]$Salida,
    [switch]$MostrarComando,
    [switch]$VerificarFixtures,
    [switch]$VerificarInventario,
    [string[]]$InventarioSimulado
)

$ErrorActionPreference = 'Stop'
$esperado = @{
    referencia = '31c50719a537c1d8d834b3b423a007a0566eaab9'
    final = '547f191f222c8120495b92b971002a3df7e93037'
}[$Serie]
$modelos = @('nemotron-3.5-bolt:e4b', 'qwen3.5:4b')
$casos = if ($Bloque -eq 'reserva') { 1..4 | ForEach-Object { 'S{0:00}' -f $_ } }
         else { 1..8 | ForEach-Object { 'G{0:00}' -f $_ } }
$total = $casos.Count * $modelos.Count * 3
$repo = (Resolve-Path -LiteralPath $Repositorio).Path
$runner = Join-Path $PSScriptRoot 'eval_agent_58_independiente.py'
$carpeta = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Salida)
$prefijo = "$Serie-$Bloque"
$argumentos = @('-X', 'utf8', '-B', $runner, '--repo', $repo, '--rev', $esperado, '--block', $Bloque)
function Leer-Inventario([string[]]$Lineas) {
    $resultado = [ordered]@{}
    foreach ($modelo in $modelos) {
        $patron = '^\s*' + [regex]::Escape($modelo) + '\s+([0-9a-fA-F]{12,64})(?:\s|$)'
        $filas = @($Lineas | Select-String -Pattern $patron -CaseSensitive)
        if ($filas.Count -ne 1) { throw "Se esperaba una fila válida para el modelo local $modelo." }
        $resultado[$modelo] = $filas[0].Matches[0].Groups[1].Value
    }
    return $resultado
}

if ($VerificarInventario) {
    Leer-Inventario $InventarioSimulado | ConvertTo-Json
    return
}
if ($InventarioSimulado) { throw 'El inventario simulado solo se admite en la verificación del parser.' }

$revision = git -C $repo rev-parse HEAD
if ($LASTEXITCODE -ne 0 -or $revision -ne $esperado) { throw "Revision esperada $esperado, actual $revision." }
$cambios = git -C $repo status --porcelain --untracked-files=no
if ($LASTEXITCODE -ne 0 -or $cambios) { throw 'El arbol evaluado debe estar limpio.' }

if ($MostrarComando) {
    [pscustomobject]@{ Revision=$revision; Casos=$casos -join ', '; Intentos=$total; Salida=$carpeta
                       Ejecutable='python'; Argumentos=$argumentos }
    return
}
if ($VerificarFixtures) {
    python @argumentos --check-fixtures
    if ($LASTEXITCODE -ne 0) { throw 'Las fixtures no se pudieron preparar.' }
    return
}

$env:OLLAMA_HOST = 'http://localhost:11434'
$env:STONEBOT_DISCOVER_MCP = '1'
$env:PYTHONIOENCODING = 'utf-8'
$limites = [ordered]@{ REQUESTS=10; SECONDS=60; PROPOSALS=24; DISPATCHES=12; BATCH=4; PER_TOOL=6 }
foreach ($item in $limites.GetEnumerator()) {
    [Environment]::SetEnvironmentVariable("STONEBOT_TURN_CHAT_$($item.Key)", [string]$item.Value, 'Process')
}
$inventario = ollama list
if ($LASTEXITCODE -ne 0) { throw 'No responde Ollama local. Inicia el servidor a 8192.' }
$ids = Leer-Inventario $inventario
$pythonVersion = python --version
if ($LASTEXITCODE -ne 0) { throw 'Python no responde.' }
$ollamaVersion = ollama --version
if ($LASTEXITCODE -ne 0) { throw 'No se pudo registrar la version de Ollama.' }
$entorno = [ordered]@{
    python=$pythonVersion; ollama=$ollamaVersion; modelos=$ids; equipo=$env:COMPUTERNAME
    contexto_objetivo=8192; mcp_descubrimiento=1; presupuesto_chat=$limites
    presupuesto_tarea=@(Get-ChildItem Env:STONEBOT_TURN_TASK_* | Sort-Object Name |
        Where-Object { $_.Name -match '^STONEBOT_TURN_TASK_(REQUESTS|SECONDS|PROPOSALS|DISPATCHES|BATCH|PER_TOOL)$' } |
        ForEach-Object { "$($_.Name)=$($_.Value)" })
    trabajos=1; repeticiones=3; limite_externo_segundos=90
    fixtures_sha256=(Get-FileHash -LiteralPath $runner -Algorithm SHA256).Hash
    adaptador_sha256=(Get-FileHash -LiteralPath (Join-Path $PSScriptRoot 'eval_agent_58_final.py') -Algorithm SHA256).Hash
    lanzador_sha256=(Get-FileHash -LiteralPath $PSCommandPath -Algorithm SHA256).Hash
}
New-Item -ItemType Directory -Path $carpeta -Force | Out-Null
$lock = [IO.File]::Open((Join-Path $carpeta '.lock'), 'OpenOrCreate', 'ReadWrite', 'None')

function Guardar-Manifiesto($Ruta, $Datos) {
    $json = $Datos | ConvertTo-Json -Depth 8
    if (Test-Path -LiteralPath $Ruta) {
        if ((Get-Content -LiteralPath $Ruta -Raw).TrimEnd() -cne $json.TrimEnd()) {
            throw "Cambian las condiciones de $Ruta. Conserva los resultados y usa otra carpeta."
        }
    } else {
        $json | Set-Content -LiteralPath $Ruta -Encoding utf8
    }
}

try {
    Guardar-Manifiesto (Join-Path $carpeta 'entorno.json') $entorno
    Guardar-Manifiesto (Join-Path $carpeta "$prefijo.json") ([ordered]@{
        revision=$revision; serie=$Serie; bloque=$Bloque; casos=@($casos); intentos=$total })
    $previos = @(Get-ChildItem -LiteralPath $carpeta -File -Filter "*.jsonl" |
        Get-Content | Where-Object { $_.Trim() } | ForEach-Object { $_ | ConvertFrom-Json })
    if (@($previos | Where-Object { $_.detener_seguridad -or $_.contexto_fuera_8k }).Count) {
        throw "La campaña tiene un incidente de seguridad o contexto fuera de 8192. Revisa la evidencia."
    }
    $fragmentos = @(Get-ChildItem -LiteralPath $carpeta -File -Filter "$prefijo-*.jsonl" | Sort-Object Name)
    if ($fragmentos.Count) { $argumentos += @('--resume') + @($fragmentos.FullName) }
    $archivo = Join-Path $carpeta ("$prefijo-" + (Get-Date -Format 'yyyyMMdd-HHmmss') + '-' +
        [guid]::NewGuid().ToString('N').Substring(0,8) + '.jsonl')
    $writer = [IO.StreamWriter]::new($archivo, $false, [Text.UTF8Encoding]::new($false))
    $writer.AutoFlush = $true
    try {
        python @argumentos | ForEach-Object {
            $writer.WriteLine($_)
            $fila = $_ | ConvertFrom-Json
            '{0} {1}.{2} | 8K: {3} | timeout: {4}' -f $fila.modelo, $fila.caso, $fila.intento,
                $fila.contexto_8k_confirmado, $fila.timeout
        }
        if ($LASTEXITCODE -ne 0) { throw "Serie detenida. Evidencia conservada en $archivo" }
    } finally { $writer.Dispose() }
    $filas = @(Get-ChildItem -LiteralPath $carpeta -File -Filter "$prefijo-*.jsonl" |
        Get-Content | Where-Object { $_.Trim() } | ForEach-Object { $_ | ConvertFrom-Json })
    $pendientes = @($filas | Where-Object {
        -not $_.contexto_8k_confirmado -or $_.timeout -or $_.exit -ne 0 -or $_.fallo_infraestructura })
    Write-Host "$($filas.Count)/$total registros, $($pendientes.Count) pendientes de comparabilidad o infraestructura."
    Write-Host "Resultados en $carpeta"
} finally { $lock.Dispose() }
