param([string]$OldProject = "$HOME\Documents\magic_chess_vision_v0_3")
$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
$server = Join-Path $root 'server'
$web = Join-Path $root 'web'
$newEnv = !(Test-Path "$server\.env")
if ($newEnv) {
    if (Test-Path "$OldProject\server\.env") { Copy-Item "$OldProject\server\.env" "$server\.env" }
    else { Copy-Item "$server\.env.example" "$server\.env" }
}
# Retain the old project untouched. Use the existing model, never copy a state file.
New-Item -ItemType Directory -Force "$web\public\models","$web\public\litert" | Out-Null
if (!(Test-Path "$web\public\models\chesscam.tflite") -and (Test-Path "$OldProject\web\public\models\chesscam.tflite")) {
    Copy-Item "$OldProject\web\public\models\chesscam.tflite" "$web\public\models\chesscam.tflite"
}
if (!(Test-Path "$server\.venv\Scripts\python.exe")) {
    if (Get-Command py -ErrorAction SilentlyContinue) { py -3 -m venv "$server\.venv" } else { python -m venv "$server\.venv" }
    if ($LASTEXITCODE -ne 0) { throw 'No se pudo crear el entorno virtual' }
}
& "$server\.venv\Scripts\python.exe" -m pip install -r "$server\requirements.txt"
if ($LASTEXITCODE -ne 0) { throw 'Error instalando Python requirements' }
if ($newEnv) {
    & "$server\.venv\Scripts\python.exe" -c "from dotenv import dotenv_values,set_key; import secrets,sys; p=sys.argv[1]; set_key(p,'VISION_STATE','vision_state_v03.json'); t=dotenv_values(p).get('VISION_TOKEN',''); (set_key(p,'VISION_TOKEN',secrets.token_hex(32)) if not t or t=='replace-with-long-random-token' or len(t)<16 else None)" "$server\.env"
    if ($LASTEXITCODE -ne 0) { throw 'Error configurando estado local' }
}
Push-Location $web
try {
    npm.cmd ci
    if ($LASTEXITCODE -ne 0) { throw 'Error instalando npm packages' }
    Copy-Item "$web\node_modules\@litertjs\core\wasm\*" "$web\public\litert" -Force
} finally { Pop-Location }
if (!(Test-Path "$web\public\models\chesscam.tflite")) {
    Write-Warning "Copia el modelo funcional a $web\public\models\chesscam.tflite"
}
Write-Host 'Instalacion completada. Revisa server\.env (no se ha copiado el estado de la partida).'
