param(
    [int]$Port = 8000,
    [int]$TtsPort = 8010,
    [switch]$Reload,
    [switch]$Rebuild,
    [switch]$NoTts
)

$Root = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $Root

$venvPython = Join-Path $Root 'venv\Scripts\python.exe'
if (Test-Path -LiteralPath $venvPython) {
    $python = $venvPython
} else {
    $python = 'python'
}

$distIndex = Join-Path $Root 'frontend\dist\index.html'
if ($Rebuild -or -not (Test-Path -LiteralPath $distIndex)) {
    Push-Location -LiteralPath (Join-Path $Root 'frontend')
    if (-not (Test-Path -LiteralPath 'node_modules')) {
        npm install
    }
    npm run build
    Pop-Location
}

$ttsProcess = $null
if (-not $NoTts) {
    & $python -c "import edge_tts" 2>$null
    if ($LASTEXITCODE -ne 0) {
        Write-Warning "edge-tts is not installed. Run: $python -m pip install -r tts_service\requirements.txt"
    } else {
        $env:TTS_SERVICE_URL = "http://127.0.0.1:$TtsPort"
        $ttsArgs = @('-m', 'uvicorn', 'tts_service.app:app', '--host', '127.0.0.1', '--port', "$TtsPort")
        $ttsProcess = Start-Process -FilePath $python -ArgumentList $ttsArgs -PassThru -WindowStyle Hidden
        $ready = $false
        for ($i = 0; $i -lt 30; $i += 1) {
            Start-Sleep -Milliseconds 200
            try {
                $response = Invoke-WebRequest -Uri "http://127.0.0.1:$TtsPort/health" -TimeoutSec 2 -UseBasicParsing
                if ($response.StatusCode -eq 200) {
                    $ready = $true
                    break
                }
            } catch {
                # service is still starting
            }
        }
        if ($ready) {
            Write-Host "Chess TTS service: http://127.0.0.1:$TtsPort"
        } else {
            Write-Warning "TTS service did not start. Text commentary still works."
        }
    }
}

$uvicornArgs = @('-m', 'uvicorn', 'app.main:app', '--host', '127.0.0.1', '--port', "$Port")
if ($Reload) {
    $uvicornArgs += '--reload'
}

Write-Host "Chess Trainer: http://127.0.0.1:$Port"
try {
    & $python @uvicornArgs
} finally {
    if ($ttsProcess -and -not $ttsProcess.HasExited) {
        Stop-Process -Id $ttsProcess.Id -Force -ErrorAction SilentlyContinue
    }
}
