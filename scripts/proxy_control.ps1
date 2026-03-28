param(
  [Parameter(Mandatory=$true)][ValidateSet('on','off','status')][string]$Action,
  [string]$ProxyHost = '127.0.0.1',
  [int]$Port = 8090
)

$regPath = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Internet Settings'
Add-Type @"
using System;
using System.Runtime.InteropServices;
public class NativeProxyRefresh {
  [DllImport("wininet.dll", SetLastError=true)]
  public static extern bool InternetSetOption(IntPtr hInternet, int dwOption, IntPtr lpBuffer, int dwBufferLength);
}
"@

function Refresh-ProxySettings {
  [void][NativeProxyRefresh]::InternetSetOption([IntPtr]::Zero, 39, [IntPtr]::Zero, 0)
  [void][NativeProxyRefresh]::InternetSetOption([IntPtr]::Zero, 37, [IntPtr]::Zero, 0)
}

switch ($Action) {
  'on' {
    Set-ItemProperty -Path $regPath -Name ProxyEnable -Value 1
    Set-ItemProperty -Path $regPath -Name ProxyServer -Value "$ProxyHost`:$Port"
    Set-ItemProperty -Path $regPath -Name ProxyOverride -Value '<local>'
    Refresh-ProxySettings
    Write-Output "Proxy enabled: $ProxyHost`:$Port"
  }
  'off' {
    Set-ItemProperty -Path $regPath -Name ProxyEnable -Value 0
    Refresh-ProxySettings
    Write-Output 'Proxy disabled'
  }
  'status' {
    $props = Get-ItemProperty -Path $regPath
    [pscustomobject]@{
      ProxyEnable = [int]$props.ProxyEnable
      ProxyServer = [string]$props.ProxyServer
      ProxyOverride = [string]$props.ProxyOverride
    } | ConvertTo-Json -Compress
  }
}
