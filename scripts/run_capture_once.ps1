param(
  [string]$Service = 'Wi-Fi',
  [int]$Timeout = 900,
  [int]$Port = 8090,
  [string]$Upstream = '',
  [string]$NotifyChannel = '',
  [string]$NotifyAccount = '',
  [string]$NotifyTarget = '',
  [switch]$NoCleanup,
  [switch]$CaptureOnly
)

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$stateDir = Join-Path (Split-Path -Parent $scriptDir) 'runtime'
$pidFiles = @(
  'wechat_comment_capture_watch.pid',
  'wechat_comment_capture_notify.pid',
  'wechat_comment_capture_finalize.pid'
)
$staleFiles = @(
  'capture_signal.json',
  'wechat_comment_capture_state.json',
  'capture_events.jsonl',
  'capture_events.err',
  'capture_notify.out',
  'capture_notify.err',
  'wechat_comment_capture_finalize.out',
  'wechat_comment_capture_finalize.err',
  'wechat_comment_since.txt'
)

foreach ($pidFile in $pidFiles) {
  $path = Join-Path $stateDir $pidFile
  if (Test-Path $path) {
    $pid = (Get-Content $path -Raw).Trim()
    if ($pid) {
      Stop-Process -Id ([int]$pid) -Force -ErrorAction SilentlyContinue
    }
    Remove-Item $path -Force -ErrorAction SilentlyContinue
  }
}

foreach ($name in $staleFiles) {
  Remove-Item (Join-Path $stateDir $name) -Force -ErrorAction SilentlyContinue
}

$bash = (Get-Command bash -ErrorAction SilentlyContinue)
if (-not $bash) {
  throw 'bash not found. Install Git Bash or WSL, or run the Python report flow only.'
}

$args = @("$scriptDir/run_capture_once.sh", '--service', $Service, '--timeout', $Timeout, '--port', $Port)
if ($Upstream) { $args += @('--upstream', $Upstream) }
if ($NotifyChannel) { $args += @('--notify-channel', $NotifyChannel) }
if ($NotifyAccount) { $args += @('--notify-account', $NotifyAccount) }
if ($NotifyTarget) { $args += @('--notify-target', $NotifyTarget) }
if ($NoCleanup) { $args += '--no-cleanup' }
if ($CaptureOnly) { $args += '--capture-only' }

& $bash.Source @args
exit $LASTEXITCODE
