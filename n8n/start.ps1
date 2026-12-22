# Starts n8n for this PC only. Everything it saves stays in the project folder, on D:.
$root = Split-Path $PSScriptRoot -Parent
$n8n = Join-Path $root '.n8n-app\node_modules\n8n\bin\n8n'
if (-not (Test-Path $n8n)) {
    Write-Host 'n8n is not installed yet. README.md says how to install it.'
    exit 1
}
if (Get-NetTCPConnection -LocalPort 5678 -State Listen -ErrorAction SilentlyContinue) {
    Write-Host 'n8n is already running. Open http://127.0.0.1:5678 in your browser.'
    exit 1
}

$temp = Join-Path $root '.cache\tmp'
New-Item -ItemType Directory -Force $temp | Out-Null
$env:TMP = $temp
$env:TEMP = $temp
$env:N8N_USER_FOLDER = Join-Path $root 'data\n8n'
$env:N8N_LISTEN_ADDRESS = '127.0.0.1'
$env:N8N_HOST = '127.0.0.1'
$env:N8N_PORT = '5678'
$env:GENERIC_TIMEZONE = node -p 'Intl.DateTimeFormat().resolvedOptions().timeZone'
# n8n sends nothing about its use to its makers.
$env:N8N_DIAGNOSTICS_ENABLED = 'false'
$env:N8N_VERSION_NOTIFICATIONS_ENABLED = 'false'
$env:N8N_TEMPLATES_ENABLED = 'false'
$env:N8N_PERSONALIZATION_ENABLED = 'false'
# Only failed checks are kept. There is one check every 5 minutes.
$env:EXECUTIONS_DATA_SAVE_ON_SUCCESS = 'none'

node $n8n start
