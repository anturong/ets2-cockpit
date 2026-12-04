<#
  Serve app/ over LAN so a tablet browser can open the probe / UI.
  Usage: .\serve_app.ps1            (default port 8893)
         .\serve_app.ps1 -Port 8894
  Stop: Ctrl+C
#>
param([int]$Port = 8893)

$ErrorActionPreference = "Stop"
$root = Join-Path (Split-Path $PSScriptRoot -Parent) "app"

if (-not (Test-Path $root)) { throw "app/ not found at $root" }

$route = Get-NetRoute -DestinationPrefix "0.0.0.0/0" -ErrorAction SilentlyContinue |
         Sort-Object RouteMetric | Select-Object -First 1
$ip = $null
if ($route) {
    $ip = (Get-NetIPAddress -AddressFamily IPv4 -InterfaceIndex $route.InterfaceIndex -ErrorAction SilentlyContinue |
           Select-Object -First 1).IPAddress
}
if (-not $ip) {
    $ip = (Get-NetIPAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue |
          Where-Object { $_.IPAddress -notlike "127.*" -and $_.IPAddress -notlike "169.254.*" } |
          Select-Object -First 1).IPAddress
}
if (-not $ip) { $ip = "127.0.0.1" }

Write-Host ""
Write-Host "  probe     http://${ip}:${Port}/web/probe.html"
Write-Host "  telemetry http://${ip}:8890/telemetry"
Write-Host "  keys      http://${ip}:8894/status"
Write-Host "  health    http://${ip}:8890/health"
Write-Host "  Stop      Ctrl+C"
Write-Host ""

python -m http.server $Port --bind 0.0.0.0 --directory $root
