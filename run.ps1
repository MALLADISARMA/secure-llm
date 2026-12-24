param(
    [switch]$Local
)

$ErrorActionPreference = "Stop"

$root = $PSScriptRoot

if (-not $Local) {
    $dockerCommand = Get-Command docker.exe -ErrorAction SilentlyContinue
    if (-not $dockerCommand) {
        $dockerCommand = Get-Command docker -ErrorAction SilentlyContinue
    }
    if (-not $dockerCommand) {
        throw "Docker Desktop CLI was not found. Start or install Docker Desktop, then run .\run.ps1 again."
    }

    Set-Location $root
    $cacheVolume = "secure-llm_huggingface-cache"
    & $dockerCommand.Source volume inspect $cacheVolume *> $null
    if ($LASTEXITCODE -ne 0) {
        & $dockerCommand.Source volume create --name $cacheVolume | Out-Null
        if ($LASTEXITCODE -ne 0) {
            throw "Could not create the persistent Hugging Face model cache volume."
        }
    }

    $buildInputs = @(
        ".dockerignore",
        "api-gateway/Dockerfile", "api-gateway/requirements.txt", "api-gateway/app",
        "evaluation",
        "llm-service/Dockerfile", "llm-service/requirements.txt", "llm-service/app",
        "frontend/Dockerfile", "frontend/.dockerignore", "frontend/package.json",
        "frontend/package-lock.json", "frontend/index.html", "frontend/vite.config.js",
        "frontend/tailwind.config.js", "frontend/postcss.config.js", "frontend/src", "frontend/public"
    )
    $buildFiles = @(
        foreach ($relativePath in $buildInputs) {
            $inputPath = Join-Path $root $relativePath
            if (Test-Path -LiteralPath $inputPath -PathType Container) {
                Get-ChildItem -LiteralPath $inputPath -File -Recurse |
                    Where-Object { $_.FullName -notmatch "\\(node_modules|dist|__pycache__)\\" }
            } elseif (Test-Path -LiteralPath $inputPath -PathType Leaf) {
                Get-Item -LiteralPath $inputPath
            }
        }
    )
    $signatureLines = @(
        $buildFiles | Sort-Object FullName | ForEach-Object {
            $relativePath = $_.FullName.Substring($root.Length).TrimStart("\")
            "$relativePath`:$((Get-FileHash -LiteralPath $_.FullName -Algorithm SHA256).Hash)"
        }
    )
    $sha256 = [System.Security.Cryptography.SHA256]::Create()
    try {
        $signatureBytes = $sha256.ComputeHash([System.Text.Encoding]::UTF8.GetBytes(($signatureLines -join "`n")))
        $buildSignature = "v2:" + [System.BitConverter]::ToString($signatureBytes).Replace("-", "")
    } finally {
        $sha256.Dispose()
    }

    $buildMarker = Join-Path $root ".securellm-compose-build.sha256"
    $requiredImages = @(
        "secure-llm-gateway:latest",
        "secure-llm-llm-service:latest",
        "secure-llm-frontend:latest"
    )
    $imagesAvailable = $true
    foreach ($imageName in $requiredImages) {
        & $dockerCommand.Source image inspect $imageName *> $null
        if ($LASTEXITCODE -ne 0) {
            $imagesAvailable = $false
            break
        }
    }

    $buildNeeded = -not $imagesAvailable
    if (Test-Path -LiteralPath $buildMarker) {
        $previousSignature = (Get-Content -LiteralPath $buildMarker -Raw).Trim()
        if ($previousSignature.StartsWith("v2:") -and $previousSignature -ne $buildSignature) {
            $buildNeeded = $true
        }
    }
    if ($buildNeeded) {
        Write-Host "Building SecureLLM Docker images..."
        & $dockerCommand.Source compose up --build -d
    } else {
        Write-Host "Using the existing SecureLLM Docker images..."
        & $dockerCommand.Source compose up -d
    }
    if ($LASTEXITCODE -ne 0) {
        throw "Docker Compose failed to build or start SecureLLM. Check Docker Desktop and run 'docker compose logs' for details."
    }
    Set-Content -LiteralPath $buildMarker -Value $buildSignature -NoNewline

    Write-Host "SecureLLM containers are running."
    Write-Host "Chat:     http://localhost:5173/chat"
    Write-Host "Gateway:  http://localhost:8002"
    Write-Host "Stop:     docker compose down"
    Start-Process "http://localhost:5173/chat"
    exit 0
}

$apiDirectory = Join-Path $root "api-gateway"
$frontendDirectory = Join-Path $root "frontend"
$logDirectory = Join-Path $root "logs"
$requirementsFile = Join-Path $apiDirectory "requirements.txt"
$frontendLockFile = Join-Path $frontendDirectory "package-lock.json"
$frontendModulesDirectory = Join-Path $frontendDirectory "node_modules"
$venvDirectory = Join-Path $root ".venv"
$virtualEnvironmentPython = Join-Path $root ".venv\Scripts\python.exe"
$pythonExecutable = "python.exe"
$npmExecutable = (Get-Command npm.cmd -ErrorAction Stop).Source

New-Item -ItemType Directory -Path $logDirectory -Force | Out-Null

if (-not (Test-Path $virtualEnvironmentPython)) {
    Write-Host "Creating Python virtual environment..."
    & $pythonExecutable -m venv $venvDirectory
}

$pythonExecutable = $virtualEnvironmentPython
$requirementsHash = (Get-FileHash $requirementsFile -Algorithm SHA256).Hash
$requirementsMarker = Join-Path $venvDirectory ".securellm-requirements.sha256"
if (-not (Test-Path $requirementsMarker) -or (Get-Content $requirementsMarker -Raw).Trim() -ne $requirementsHash) {
    Write-Host "Installing API Gateway dependencies..."
    & $pythonExecutable -m pip install -r $requirementsFile
    Set-Content -Path $requirementsMarker -Value $requirementsHash -NoNewline
}

$frontendLockHash = (Get-FileHash $frontendLockFile -Algorithm SHA256).Hash
$frontendLockMarker = Join-Path $frontendModulesDirectory ".securellm-package-lock.sha256"
if (-not (Test-Path $frontendModulesDirectory) -or -not (Test-Path $frontendLockMarker) -or (Get-Content $frontendLockMarker -Raw).Trim() -ne $frontendLockHash) {
    Write-Host "Installing frontend dependencies..."
    & $npmExecutable ci --prefix $frontendDirectory
    New-Item -ItemType Directory -Path $frontendModulesDirectory -Force | Out-Null
    Set-Content -Path $frontendLockMarker -Value $frontendLockHash -NoNewline
}

$apiOutputLog = Join-Path $logDirectory "api.log"
$apiErrorLog = Join-Path $logDirectory "api.error.log"
$frontendOutputLog = Join-Path $logDirectory "frontend.log"
$frontendErrorLog = Join-Path $logDirectory "frontend.error.log"
$env:PYTHONPATH = $apiDirectory
$env:REDIS_URL = if ($env:REDIS_URL) { $env:REDIS_URL } else { "redis://localhost:6379/0" }

$apiJob = Start-Job -Name "SecureLLM-API" -ArgumentList @(
    $pythonExecutable,
    $root,
    $apiDirectory,
    $apiOutputLog,
    $apiErrorLog,
    $env:REDIS_URL
) -ScriptBlock {
    param($python, $workingDirectory, $pythonPath, $outputLog, $errorLog, $redisUrl)

    Set-Location $workingDirectory
    $env:PYTHONPATH = $pythonPath
    $env:REDIS_URL = $redisUrl
    & $python -m uvicorn app.main:app --reload --port 8002 1> $outputLog 2> $errorLog
}

$frontendJob = Start-Job -Name "SecureLLM-Frontend" -ArgumentList @(
    $npmExecutable,
    $frontendDirectory,
    $frontendOutputLog,
    $frontendErrorLog
) -ScriptBlock {
    param($npm, $workingDirectory, $outputLog, $errorLog)

    Set-Location $workingDirectory
    & $npm run dev 1> $outputLog 2> $errorLog
}

try {
    Write-Host "API Gateway and frontend are running locally for this terminal session."
    Write-Host "API:      http://localhost:8002"
    Write-Host "Frontend: http://localhost:5173"
    Write-Host "Press Ctrl+C or close this terminal to stop the services."
    Write-Host "Logs:     $logDirectory"

    Wait-Job -Job $apiJob, $frontendJob | Out-Null
}
finally {
    Stop-Job -Job $apiJob, $frontendJob -ErrorAction SilentlyContinue
    Remove-Job -Job $apiJob, $frontendJob -Force -ErrorAction SilentlyContinue
}
