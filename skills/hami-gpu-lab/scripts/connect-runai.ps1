[CmdletBinding()]
param(
 [ValidatePattern('^[A-Za-z0-9][A-Za-z0-9.-]*$')][string]$RemoteHost='10.86.82.101',
 [ValidatePattern('^[A-Za-z_][A-Za-z0-9_-]*$')][string]$UserName='horde',
 [string]$IdentityFile=(Join-Path $env:USERPROFILE '.ssh\horde_k8s'),
 [switch]$CheckOnly
)
$ErrorActionPreference='Stop'
$sshExe=Join-Path $env:WINDIR 'System32\OpenSSH\ssh.exe'
$keyPath=(Resolve-Path -LiteralPath $IdentityFile).Path
$common=@('-i',$keyPath,'-o','BatchMode=yes','-o','ConnectTimeout=10','-o','StrictHostKeyChecking=yes')
$target="${UserName}@${RemoteHost}"
$nodeOutput=& $sshExe @common $target 'minikube -p hami ip'
if($LASTEXITCODE -ne 0){throw 'Cannot discover Minikube address.'}
$nodeIp=($nodeOutput -join '').Trim()
$address=$null
if(-not [Net.IPAddress]::TryParse($nodeIp,[ref]$address) -or $address.AddressFamily -ne [Net.Sockets.AddressFamily]::InterNetwork){throw 'Expected an IPv4 Minikube address.'}
$svcOutput=& $sshExe @common $target 'kubectl --context hami -n ingress-nginx get svc ingress-nginx-controller -o json'
if($LASTEXITCODE -ne 0){throw 'Cannot discover ingress Service.'}
$svc=($svcOutput -join "`n") | ConvertFrom-Json
$ports=@($svc.spec.ports | Where-Object {$_.port -eq 443 -and $_.nodePort})
if($ports.Count -ne 1){throw 'Expected one HTTPS NodePort.'}
$nodePort=[int]$ports[0].nodePort
$listener=Get-NetTCPConnection -LocalPort 443 -State Listen -ErrorAction SilentlyContinue
[pscustomobject]@{Url='https://runai.127.0.0.1.sslip.io';Destination="${nodeIp}:$nodePort";LocalPortInUse=[bool]$listener} | Format-List | Out-Host
if($CheckOnly){return}
if($listener){throw 'Local port 443 is occupied. Reuse the current tunnel; no process was stopped.'}
Write-Host 'Keep this window open. Ctrl+C closes the tunnel. This lab uses a self-signed TLS certificate.'
& $sshExe @common '-N' '-o' 'ExitOnForwardFailure=yes' '-o' 'ServerAliveInterval=30' '-o' 'ServerAliveCountMax=3' '-L' "127.0.0.1:443:${nodeIp}:$nodePort" $target
if($LASTEXITCODE -ne 0){throw "SSH exited with code $LASTEXITCODE"}
