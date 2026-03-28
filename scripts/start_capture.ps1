param(
  [string]$Service = 'Wi-Fi',
  [int]$Port = 8090,
  [string]$Upstream = ''
)

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$bash = (Get-Command bash -ErrorAction SilentlyContinue)
if (-not $bash) {
  throw 'bash not found. Install Git Bash or WSL to use the capture entrypoint on Windows.'
}

$args = @("$scriptDir/start_capture.sh", '--service', $Service, '--port', $Port)
if ($Upstream) { $args += @('--upstream', $Upstream) }
& $bash.Source @args
exit $LASTEXITCODE
