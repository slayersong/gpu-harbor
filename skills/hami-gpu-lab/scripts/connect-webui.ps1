[CmdletBinding()]
param(
    [Parameter(Mandatory=$true)][ValidatePattern('^[A-Za-z0-9][A-Za-z0-9.-]*$')][string]$RemoteHost,
    [Parameter(Mandatory=$true)][ValidatePattern('^[A-Za-z_][A-Za-z0-9_-]*$')][string]$UserName,
    [Parameter(Mandatory=$true)][string]$IdentityFile,
    [ValidateRange(1,65535)][int]$SshPort=22,
    [ValidateRange(1024,65535)][int]$LocalPort=13000,
    [ValidatePattern('^[a-z0-9][a-z0-9-]*$')][string]$Profile='hami',
    [ValidatePattern('^[a-z0-9][a-z0-9-]*$')][string]$Namespace='hami-webui',
    [ValidatePattern('^[a-z0-9][a-z0-9-]*$')][string]$Service='hami-webui',
    [switch]$CheckOnly
)
$ErrorActionPreference='Stop'
$sshExe=Join-Path $env:WINDIR 'System32\OpenSSH\ssh.exe'
if (-not (Test-Path -LiteralPath $sshExe)) { throw 'Windows OpenSSH client not found.' }
$keyPath=(Resolve-Path -LiteralPath $IdentityFile).Path
$target="${UserName}@${RemoteHost}"
$common=@('-i',$keyPath,'-p',"$SshPort",'-o','BatchMode=yes','-o','ConnectTimeout=10','-o','StrictHostKeyChecking=yes')
$nodeOutput=& $sshExe @common $target "minikube -p $Profile ip"
if ($LASTEXITCODE -ne 0) { throw 'Could not discover Minikube IP. Check SSH authentication and cluster state.' }
$nodeIp=($nodeOutput -join '').Trim()
$ipValue=$null
if (-not [Net.IPAddress]::TryParse($nodeIp,[ref]$ipValue) -or $ipValue.AddressFamily -ne [Net.Sockets.AddressFamily]::InterNetwork) {
    throw "Expected one IPv4 Minikube address, got: $nodeIp"
}
$serviceOutput=& $sshExe @common $target "kubectl --context $Profile -n $Namespace get service $Service -o json"
if ($LASTEXITCODE -ne 0) { throw 'Could not discover WebUI Service.' }
$serviceData=($serviceOutput -join "`n") | ConvertFrom-Json
$ports=@($serviceData.spec.ports | Where-Object { $_.port -eq 3000 -and $_.nodePort })
if ($serviceData.spec.type -ne 'NodePort' -or $ports.Count -ne 1) {
    throw 'Expected a NodePort Service with exactly one port 3000. Inspect the Service first.'
}
$nodePort=[int]$ports[0].nodePort
$listener=Get-NetTCPConnection -State Listen -LocalPort $LocalPort -ErrorAction SilentlyContinue
[pscustomobject]@{
    Url="http://127.0.0.1:$LocalPort"
    SshTarget=$target
    RemoteDestination="${nodeIp}:$nodePort"
    LocalPortInUse=[bool]$listener
} | Format-List | Out-Host
if ($CheckOnly) { return }
if ($listener) { throw "Local port $LocalPort is in use. Reuse the existing tunnel or choose another -LocalPort. No process was stopped." }
Write-Host 'Keep this window open while using WebUI. Press Ctrl+C to close the tunnel.'
& $sshExe @common '-N' '-o' 'ExitOnForwardFailure=yes' '-o' 'ServerAliveInterval=30' '-o' 'ServerAliveCountMax=3' '-L' "127.0.0.1:${LocalPort}:${nodeIp}:$nodePort" $target
if ($LASTEXITCODE -ne 0) { throw "SSH tunnel exited with code $LASTEXITCODE" }
