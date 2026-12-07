<#
.SYNOPSIS
  一键启动 AI 闯关学习小程序：后端（FastAPI）+ 前端（Taro）。

.DESCRIPTION
  默认启动后端 8000 与 H5 开发服务器 10086，并自动打开浏览器。
  使用 -Mode weapp 可改为微信小程序 watch 构建。

.EXAMPLE
  .\start.ps1
  .\start.ps1 -Mode weapp
  .\start.ps1 -NoFrontend
#>
param(
  [ValidateSet('h5', 'weapp')]
  [string]$Mode = 'h5',

  # 只启动后端
  [switch]$NoFrontend
)

$ErrorActionPreference = 'Stop'

$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$serverDir = Join-Path $root 'server'
$clientDir = Join-Path $root 'client'
$python = Join-Path $serverDir '.venv\Scripts\python.exe'

if (-not (Test-Path -LiteralPath $python)) {
  throw "未找到 Python 虚拟环境：$python`n请先执行：cd server; python -m venv .venv; .\.venv\Scripts\pip install -e `".[dev]`""
}

# 首次运行自动生成 .env（无 Key 时默认 Mock）
$envFile = Join-Path $serverDir '.env'
if (-not (Test-Path -LiteralPath $envFile)) {
  $envExample = Join-Path $serverDir '.env.example'
  if (Test-Path -LiteralPath $envExample) {
    Copy-Item -LiteralPath $envExample -Destination $envFile
    Write-Host '已从 .env.example 生成 server/.env（默认 Mock）' -ForegroundColor Yellow
  }
}

# 后端：uvicorn 自动重载
$backendCmd = "Set-Location -LiteralPath '$serverDir'; & '$python' -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000"

function Test-LocalPort {
  param([int]$Port)
  $client = New-Object System.Net.Sockets.TcpClient
  try {
    $async = $client.BeginConnect('127.0.0.1', $Port, $null, $null)
    $ready = $async.AsyncWaitHandle.WaitOne(300)
    if ($ready) { $client.EndConnect($async) }
    return $ready
  } catch {
    return $false
  } finally {
    $client.Close()
  }
}

if (Test-LocalPort 8000) {
  Write-Host '-> 后端已在运行：http://127.0.0.1:8000' -ForegroundColor Yellow
} else {
  Write-Host '-> 启动后端 http://127.0.0.1:8000' -ForegroundColor Green
  Start-Process powershell.exe -ArgumentList @('-NoExit', '-Command', "`"$backendCmd`"")
}

if ($NoFrontend) {
  Write-Host '仅启动后端，前端已跳过。' -ForegroundColor Yellow
  return
}

if (-not (Get-Command pnpm -ErrorAction SilentlyContinue)) {
  throw '未找到 pnpm，请先安装 Node.js 18+ 并执行：npm i -g pnpm'
}

if (-not (Test-Path -LiteralPath (Join-Path $clientDir 'node_modules'))) {
  throw 'client/node_modules 不存在，请先执行：cd client; pnpm install'
}

# 前端：H5 或微信小程序 watch
$frontendCmd = "Set-Location -LiteralPath '$clientDir'; pnpm run dev:$Mode"
$h5Running = Test-LocalPort 10086
if ($Mode -eq 'h5' -and $h5Running) {
  Write-Host '-> 前端已在运行：http://localhost:10086' -ForegroundColor Yellow
} else {
  Write-Host "-> 启动前端（$Mode）" -ForegroundColor Green
  Start-Process powershell.exe -ArgumentList @('-NoExit', '-Command', "`"$frontendCmd`"")
}

if ($Mode -eq 'h5') {
  if (-not $h5Running) {
    Write-Host '-> 等待前端编译（首次约 10-30 秒）...' -ForegroundColor Cyan
    $deadline = (Get-Date).AddSeconds(90)
    while ((Get-Date) -lt $deadline -and -not (Test-LocalPort 10086)) {
      Start-Sleep -Seconds 1
    }
  }
  if (Test-LocalPort 10086) {
    Write-Host '-> 正在打开浏览器 http://localhost:10086' -ForegroundColor Cyan
    Start-Process 'http://localhost:10086'
  } else {
    Write-Host '-> 前端启动超时，请查看前端窗口中的日志。' -ForegroundColor Red
  }
} else {
  Write-Host '-> 用微信开发者工具导入 client 目录（dist/weapp 为小程序产物）' -ForegroundColor Cyan
}
