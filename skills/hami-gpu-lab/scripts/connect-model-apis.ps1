[CmdletBinding()]
param(
    [string]$IdentityFile=(Join-Path $env:USERPROFILE '.ssh\horde_k8s'),
    [ValidatePattern('^[A-Za-z0-9][A-Za-z0-9.-]*$')][string]$RemoteHost='10.86.82.101',
    [ValidatePattern('^[A-Za-z_][A-Za-z0-9_-]*$')][string]$UserName='horde',
    [ValidateRange(1024,65535)][int]$QwenLocalPort=18001,
    [ValidateRange(1024,65535)][int]$PhiLocalPort=18002,
    [switch]$CheckOnly
)
$ErrorActionPreference='Stop'
if ($QwenLocalPort -eq $PhiLocalPort) { throw 'Choose different local ports.' }
$sshExe=Join-Path $env:WINDIR 'System32\OpenSSH\ssh.exe'
$identity=(Resolve-Path -LiteralPath $IdentityFile).Path
$common=@('-i',$identity,'-o','BatchMode=yes','-o','ConnectTimeout=10','-o','StrictHostKeyChecking=yes')
$target="${UserName}@${RemoteHost}"
$nodeOutput=& $sshExe @common $target 'minikube -p hami ip'
if ($LASTEXITCODE -ne 0) { throw 'Could not query the GPU node.' }
$nodeIp=($nodeOutput -join '').Trim()
$parsed=$null
if (-not [Net.IPAddress]::TryParse($nodeIp,[ref]$parsed) -or $parsed.AddressFamily -ne [Net.Sockets.AddressFamily]::InterNetwork) { throw 'Expected one IPv4 node address.' }
$raw=& $sshExe @common $target 'kubectl --context hami -n nim-models get services -o json'
if ($LASTEXITCODE -ne 0) { throw 'Could not query model services.' }
$services=($raw -join "`n") | ConvertFrom-Json
$tunnels=@()
$busy=$false
foreach ($mapping in @(@{Service='nim-qwen3-4b';Port=$QwenLocalPort},@{Service='nim-phi4-mini';Port=$PhiLocalPort})) {
    $service=@($services.items | Where-Object { $_.metadata.name -eq $mapping.Service })
    if ($service.Count -ne 1 -or $service[0].spec.type -ne 'NodePort') { throw "Missing NodePort service: $($mapping.Service)" }
    $nodePort=[int]$service[0].spec.ports[0].nodePort
    if ($nodePort -lt 1) { throw 'Missing service nodePort.' }
    $port=[int]$mapping.Port
    $inUse=[bool](Get-NetTCPConnection -State Listen -LocalPort $port -ErrorAction SilentlyContinue)
    $busy=$busy -or $inUse
    [pscustomobject]@{Service=$mapping.Service;BaseUrl="http://127.0.0.1:$port/v1";Remote="${nodeIp}:$nodePort";LocalPortInUse=$inUse} | Format-List | Out-Host
    $tunnels+=@('-L',"127.0.0.1:${port}:${nodeIp}:$nodePort")
}
if ($CheckOnly) { return }
if ($busy) { throw 'One of the ports is already in use. Reuse the current tunnel or choose different local ports. No process was stopped.' }
Write-Host 'Keep this window open while using the two APIs. Each API requires its own Bearer key.'
& $sshExe @common '-N' '-o' 'ExitOnForwardFailure=yes' '-o' 'ServerAliveInterval=30' '-o' 'ServerAliveCountMax=3' @tunnels $target
if ($LASTEXITCODE -ne 0) { throw "SSH exited with code $LASTEXITCODE" }
