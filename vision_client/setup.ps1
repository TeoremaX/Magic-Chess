param([switch]$Voice,[switch]$SkipStockfish,[string]$ModelFile)
$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
$server = Join-Path $root 'server'
$web = Join-Path $root 'web'
$newEnv = !(Test-Path "$server\.env")
if ($newEnv) { Copy-Item "$server\.env.example" "$server\.env" }
if (!(Test-Path "$server\.venv\Scripts\python.exe")) {
    if (Get-Command py -ErrorAction SilentlyContinue) { py -3 -m venv "$server\.venv" } else { python -m venv "$server\.venv" }
    if ($LASTEXITCODE -ne 0) { throw 'No se pudo crear el entorno virtual' }
}
& "$server\.venv\Scripts\python.exe" -m pip install -r "$server\requirements.txt"
if ($LASTEXITCODE -ne 0) { throw 'Error instalando Python requirements' }
if ($Voice) {
    & "$server\.venv\Scripts\python.exe" -m pip install -r "$root\edge_voice\requirements_voice.txt"
    if ($LASTEXITCODE -ne 0) { throw 'Error instalando dependencias de voz' }
}
if ($newEnv) {
    & "$server\.venv\Scripts\python.exe" -c "from dotenv import set_key; import secrets,sys; p=sys.argv[1]; set_key(p,'VISION_STATE','vision_state_v03.json'); set_key(p,'VISION_TOKEN',secrets.token_hex(32))" "$server\.env"
    if ($LASTEXITCODE -ne 0) { throw 'Error configurando estado local' }
}
Push-Location $web
try {
    npm.cmd ci
    if ($LASTEXITCODE -ne 0) { throw 'Error instalando npm packages' }
    New-Item -ItemType Directory -Force "$web\public\litert" | Out-Null
    Copy-Item "$web\node_modules\@litertjs\core\wasm\*" "$web\public\litert" -Force
} finally { Pop-Location }
$assetArgs = @("$root\prepare_assets.py")
if ($SkipStockfish) { $assetArgs += '--skip-stockfish' }
if ($ModelFile) { $assetArgs += @('--model-file',$ModelFile) }
& "$server\.venv\Scripts\python.exe" @assetArgs
if ($LASTEXITCODE -ne 0) { throw 'Error preparando modelos. Revisa Internet; vuelve a ejecutar setup.ps1.' }
Write-Host 'Instalacion completada sin depender del proyecto antiguo. Revisa server\.env.'
