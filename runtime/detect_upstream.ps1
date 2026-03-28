# Detect a local HTTP upstream proxy automatically.
# Returns an object with validated upstream info; only ports that pass an HTTP CONNECT probe are accepted.
# Dot-source this file to use Get-UpstreamDetectionResult / Detect-Upstream.

function Get-LoopbackListeningPortsForPid {
    param([int[]]$Pids)

    $ports = @()

    if (Get-Command Get-NetTCPConnection -ErrorAction SilentlyContinue) {
        try {
            $connections = Get-NetTCPConnection -State Listen -ErrorAction Stop |
                Where-Object {
                    $_.OwningProcess -in $Pids -and (
                        $_.LocalAddress -eq '127.0.0.1' -or
                        $_.LocalAddress -eq '::1' -or
                        $_.LocalAddress -eq '0.0.0.0' -or
                        $_.LocalAddress -eq '::'
                    )
                }
            $ports = $connections | ForEach-Object { [int]$_.LocalPort }
        } catch {
            $ports = @()
        }
    }

    if (-not $ports -or $ports.Count -eq 0) {
        $netstatLines = netstat -ano 2>$null | Select-String 'LISTENING'
        foreach ($line in $netstatLines) {
            if ($line -match '((127\.0\.0\.1)|(0\.0\.0\.0)|(\[::1\])|(\[::\])):(\d+)\s+.*\s+(\d+)$') {
                $port = [int]$Matches[6]
                $pid = [int]$Matches[7]
                if ($Pids -contains $pid) {
                    $ports += $port
                }
            }
        }
    }

    return @($ports | Where-Object { $_ -gt 0 -and $_ -ne 8090 } | Sort-Object -Unique)
}

function Test-HttpConnectProxy {
    param(
        [string]$ProxyHost = '127.0.0.1',
        [int]$Port,
        [string]$TargetHost = 'mp.weixin.qq.com',
        [int]$TargetPort = 443,
        [int]$TimeoutMs = 1500
    )

    $client = $null
    $stream = $null
    try {
        $client = New-Object System.Net.Sockets.TcpClient
        $iar = $client.BeginConnect($ProxyHost, $Port, $null, $null)
        if (-not $iar.AsyncWaitHandle.WaitOne($TimeoutMs, $false)) {
            throw "connect timeout"
        }
        $client.EndConnect($iar)
        $client.ReceiveTimeout = $TimeoutMs
        $client.SendTimeout = $TimeoutMs

        $stream = $client.GetStream()
        $request = "CONNECT ${TargetHost}:${TargetPort} HTTP/1.1`r`nHost: ${TargetHost}:${TargetPort}`r`nProxy-Connection: Keep-Alive`r`nConnection: Keep-Alive`r`n`r`n"
        $bytes = [System.Text.Encoding]::ASCII.GetBytes($request)
        $stream.Write($bytes, 0, $bytes.Length)
        $stream.Flush()

        $buffer = New-Object byte[] 4096
        $response = New-Object System.Text.StringBuilder
        $deadline = [DateTime]::UtcNow.AddMilliseconds($TimeoutMs)

        while ([DateTime]::UtcNow -lt $deadline) {
            if (-not $stream.DataAvailable) {
                Start-Sleep -Milliseconds 50
                continue
            }

            $read = $stream.Read($buffer, 0, $buffer.Length)
            if ($read -le 0) {
                break
            }

            [void]$response.Append([System.Text.Encoding]::ASCII.GetString($buffer, 0, $read))
            if ($response.ToString().Contains("`r`n`r`n")) {
                break
            }
        }

        $text = $response.ToString()
        if (-not $text) {
            return [pscustomobject]@{
                Success = $false
                StatusCode = $null
                Response = ''
                Reason = 'no response'
            }
        }

        $statusCode = $null
        if ($text -match '^HTTP/\d\.\d\s+(\d{3})') {
            $statusCode = [int]$Matches[1]
        }

        $ok = $statusCode -ge 200 -and $statusCode -lt 300
        return [pscustomobject]@{
            Success = $ok
            StatusCode = $statusCode
            Response = $text
            Reason = if ($ok) { 'connect ok' } else { 'connect rejected' }
        }
    } catch {
        return [pscustomobject]@{
            Success = $false
            StatusCode = $null
            Response = ''
            Reason = $_.Exception.Message
        }
    } finally {
        if ($stream) { $stream.Dispose() }
        if ($client) { $client.Close() }
    }
}

function Get-UpstreamDetectionResult {
    $vpnPatterns = @('clash*', 'v2ray*', 'xray*', 'sing-box*', 'mihomo*', 'hysteria*', 'trojan*', 'naive*', 'tuic*')

    $vpnPids = @()
    foreach ($pattern in $vpnPatterns) {
        $procs = Get-Process -Name $pattern -ErrorAction SilentlyContinue
        if ($procs) {
            $vpnPids += $procs.Id
        }
    }
    $vpnPids = @($vpnPids | Sort-Object -Unique)

    if ($vpnPids.Count -eq 0) {
        return [pscustomobject]@{
            Upstream = ''
            Candidates = @()
            Message = 'No VPN/proxy process detected, running without upstream.'
        }
    }

    $candidates = Get-LoopbackListeningPortsForPid -Pids $vpnPids
    if ($candidates.Count -eq 0) {
        return [pscustomobject]@{
            Upstream = ''
            Candidates = @()
            Message = 'VPN/proxy process detected, but no loopback listening port was found.'
        }
    }

    $probeNotes = @()
    foreach ($port in $candidates) {
        $probe = Test-HttpConnectProxy -Port $port
        if ($probe.Success) {
            return [pscustomobject]@{
                Upstream = "http://127.0.0.1:$port"
                Candidates = $candidates
                Message = "Validated upstream proxy on 127.0.0.1:$port (HTTP CONNECT succeeded)."
            }
        }

        $statusNote = if ($null -ne $probe.StatusCode) { "status=$($probe.StatusCode)" } else { 'status=n/a' }
        $probeNotes += "127.0.0.1:$port ($statusNote, $($probe.Reason))"
    }

    return [pscustomobject]@{
        Upstream = ''
        Candidates = $candidates
        Message = "Detected candidate local proxy ports but none passed HTTP CONNECT validation: $($probeNotes -join '; ')"
    }
}

function Detect-Upstream {
    return (Get-UpstreamDetectionResult).Upstream
}
