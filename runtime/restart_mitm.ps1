# Restart mitmdump for wechat-comment-capture skill.
# Paths are resolved dynamically from this script's location.

$skillDir = Split-Path -Parent $PSScriptRoot
$addon    = Join-Path $skillDir '_mitm_comment_capture.py'
$logOut   = Join-Path $PSScriptRoot 'mitmdump_stdout.log'
$logErr   = Join-Path $PSScriptRoot 'mitmdump_stderr.log'
$pidFile  = Join-Path $PSScriptRoot 'wechat_comment_capture.pid'

# Auto-detect upstream VPN/proxy, but only accept validated HTTP proxies.
. (Join-Path $PSScriptRoot 'detect_upstream.ps1')
$detection = Get-UpstreamDetectionResult
$upstream = $detection.Upstream
Write-Output $detection.Message
if ($detection.Candidates.Count -gt 0) {
    Write-Output "Upstream candidates: $($detection.Candidates -join ', ')"
}

# Locate mitmdump: env var > default install path > PATH
$mitmdump = $env:MITMDUMP_BIN
if (-not $mitmdump) {
    $defaultPath = 'C:\Program Files\mitmproxy\bin\mitmdump.exe'
    if (Test-Path $defaultPath) {
        $mitmdump = $defaultPath
    } else {
        $cmd = Get-Command mitmdump -ErrorAction SilentlyContinue
        if ($cmd) { $mitmdump = $cmd.Source }
    }
}
if (-not $mitmdump -or -not (Test-Path $mitmdump)) {
    Write-Error 'mitmdump not found. Install mitmproxy or set MITMDUMP_BIN.'
    exit 1
}

# Kill old process
if (Test-Path $pidFile) {
    $oldPid = Get-Content $pidFile
    try { Stop-Process -Id $oldPid -Force -ErrorAction SilentlyContinue } catch {}
    Write-Output "Killed old PID: $oldPid"
}
Get-Process mitmdump -ErrorAction SilentlyContinue | Stop-Process -Force
Start-Sleep -Seconds 2

# Start new mitmdump
$mitmdumpArgs = @('-p','8090','--ssl-insecure','--set','http2=false','-s',$addon)
if ($upstream) { $mitmdumpArgs += @('--mode', "upstream:$upstream") }

$proc = Start-Process -FilePath $mitmdump `
    -ArgumentList $mitmdumpArgs `
    -RedirectStandardOutput $logOut `
    -RedirectStandardError $logErr `
    -PassThru -WindowStyle Hidden

$proc.Id | Out-File -FilePath $pidFile -Encoding ascii -NoNewline
Write-Output "New PID: $($proc.Id)"
Start-Sleep -Seconds 3
$proc.Refresh()
if (-not $proc.HasExited) {
    Write-Output 'STATUS=RUNNING'
} else {
    Write-Output "STATUS=DEAD exit=$($proc.ExitCode)"
    Get-Content $logErr -ErrorAction SilentlyContinue | Select-Object -First 20
}
