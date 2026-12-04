<#
  Rearview stream launcher (variant A': capture a screen region, publish RTSP, serve WebRTC)

  Usage:
    .\rearview_stream.ps1                       # 720p, capture top-left of primary screen
    .\rearview_stream.ps1 -X 1920 -Y 0          # capture another region
    .\rearview_stream.ps1 -Download             # first run: fetch MediaMTX into .\mediamtx
    .\rearview_stream.ps1 -NoMtx                # push to an already running RTSP server

  URLs printed on start:
    WebRTC  http://<lan-ip>:8891/rearview/     (open in tablet browser)
    RTSP    rtsp://<lan-ip>:8554/rearview      (ExoPlayer / ffplay)

  Stop: Ctrl+C. Stop MediaMTX manually if it stays alive.
#>
param(
    [int]$X = 0,
    [int]$Y = 0,
    [int]$Width = 1280,
    [int]$Height = 720,
    [int]$Fps = 30,
    [string]$Bitrate = "3M",
    [string]$Name = "rearview",
    [switch]$Download,
    [switch]$NoMtx
)

$ErrorActionPreference = "Stop"
$root   = $PSScriptRoot
$mtxDir = Join-Path $root "mediamtx"
$mtxExe = Join-Path $mtxDir "mediamtx.exe"
$mtxYml = Join-Path $mtxDir "mediamtx.yml"
$mtxUrl = "https://github.com/bluenviron/mediamtx/releases/download/v1.22.1/mediamtx_v1.22.1_windows_amd64.zip"

function Get-FfmpegPath {
    $cmd = Get-Command ffmpeg -ErrorAction SilentlyContinue
    if ($null -eq $cmd) { throw "ffmpeg not found in PATH. Install ffmpeg or add it to PATH." }
    return $cmd.Source
}

function Install-MediaMTX {
    if ((Test-Path $mtxExe) -and (Test-Path $mtxYml)) { return }
    Write-Host "[setup] downloading MediaMTX v1.22.1 ..."
    New-Item -ItemType Directory -Force -Path $mtxDir | Out-Null
    $zip = Join-Path $mtxDir "mtx.zip"
    Invoke-WebRequest -Uri $mtxUrl -OutFile $zip -UseBasicParsing
    Expand-Archive -Path $zip -DestinationPath $mtxDir -Force
    Remove-Item $zip -Force
    Write-Host "[setup] done: $mtxExe"
}

function Set-MediaMTXPorts {
    # Patch only the listen ports of the stock config.
    # Do NOT write a minimal yml: MediaMTX treats missing keys as zero values
    # (e.g. rtspTransports would become empty and ANNOUNCE returns 400).
    # HLS is disabled: this machine already has 8888 taken by Resilio Sync,
    # and rearview does not need HLS (2s+ latency).
    if (-not (Test-Path $mtxYml)) { throw "mediamtx.yml missing at $mtxYml. Re-run with -Download." }
    $text = [System.IO.File]::ReadAllText($mtxYml)
    $ports = [ordered]@{ "rtspAddress" = ":8554"; "hlsAddress" = ":8892"; "webrtcAddress" = ":8891" }
    foreach ($key in $ports.Keys) {
        $text = [regex]::Replace($text, "(?m)^" + $key + ":.*$", ("${key}: " + $ports[$key]))
    }
    $text = [regex]::Replace($text, "(?m)^hls:.*$", 'hls: no')
    $utf8 = New-Object System.Text.UTF8Encoding($false)
    [System.IO.File]::WriteAllText($mtxYml, $text, $utf8)
}

function Get-LanIP {
    # 取默认路由所在网卡，避免选到 vEthernet / VMware 这类虚拟地址
    $route = Get-NetRoute -DestinationPrefix "0.0.0.0/0" -ErrorAction SilentlyContinue |
             Sort-Object RouteMetric | Select-Object -First 1
    if ($route) {
        $addr = Get-NetIPAddress -AddressFamily IPv4 -InterfaceIndex $route.InterfaceIndex -ErrorAction SilentlyContinue |
                Select-Object -First 1
        if ($addr) { return $addr.IPAddress }
    }
    $ip = Get-NetIPAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue |
          Where-Object { $_.IPAddress -notlike "127.*" -and $_.IPAddress -notlike "169.254.*" } |
          Select-Object -First 1
    if ($null -eq $ip) { return "127.0.0.1" }
    return $ip.IPAddress
}

$ffmpeg = Get-FfmpegPath

if ($Download -and -not $NoMtx) { Install-MediaMTX }

$mtxProc = $null
if (-not $NoMtx) {
    if (-not (Test-Path $mtxExe)) {
        throw "MediaMTX missing at $mtxExe. Run once with -Download."
    }
    Set-MediaMTXPorts
    $mtxProc = Start-Process -FilePath $mtxExe -WorkingDirectory $mtxDir -WindowStyle Hidden -PassThru
    Start-Sleep -Seconds 1
    if ($mtxProc.HasExited) {
        throw "MediaMTX exited on start (code $($mtxProc.ExitCode)). Check that ports 8554 and 8891 are free."
    }
    Write-Host "[mtx] started pid=$($mtxProc.Id)"
}

$lan = Get-LanIP
Write-Host ""
Write-Host "  capture  ${Width}x${Height} @ ${Fps}fps  offset=($X,$Y)  bitrate=$Bitrate"
Write-Host "  WebRTC   http://${lan}:8891/$Name/"
Write-Host "  RTSP     rtsp://${lan}:8554/$Name"
Write-Host "  Stop     Ctrl+C"
Write-Host ""

$ffArgs = @(
    "-hide_banner", "-loglevel", "warning",
    "-f", "gdigrab",
    "-framerate", "$Fps",
    "-offset_x", "$X",
    "-offset_y", "$Y",
    "-video_size", "${Width}x${Height}",
    "-i", "desktop",
    "-c:v", "h264_nvenc",
    "-preset", "p1",
    "-tune", "ll",
    "-b:v", $Bitrate,
    "-g", "$Fps",
    "-f", "rtsp",
    "-rtsp_transport", "tcp",
    "rtsp://127.0.0.1:8554/$Name"
)

try {
    while ($true) {
        & $ffmpeg @ffArgs
        Write-Host "[ffmpeg] exited, restart in 2s"
        Start-Sleep -Seconds 2
    }
}
finally {
    if ($null -ne $mtxProc -and -not $mtxProc.HasExited) {
        Stop-Process -Id $mtxProc.Id -Force -ErrorAction SilentlyContinue
        Write-Host "[mtx] stopped"
    }
}
