[CmdletBinding()]
param(
 [ValidatePattern('^[A-Za-z0-9][A-Za-z0-9.-]*$')][string]$RemoteHost='10.86.82.101',
 [ValidatePattern('^[A-Za-z_][A-Za-z0-9_-]*$')][string]$UserName='horde',
 [string]$IdentityFile=(Join-Path $env:USERPROFILE '.ssh\horde_k8s'),
 [ValidateRange(1024,65535)][int]$LocalPort=18741,
 [switch]$CheckOnly
)
$ErrorActionPreference='Stop'
$sshExe=Join-Path $env:WINDIR 'System32\OpenSSH\ssh.exe'
$keyPath=(Resolve-Path -LiteralPath $IdentityFile).Path
$probe=[System.Net.Sockets.TcpListener]::new([System.Net.IPAddress]::Loopback,$LocalPort)
$occupied=$false
try{$probe.Start()}catch{$occupied=$true}finally{$probe.Stop()}
[pscustomobject]@{Url="http://127.0.0.1:$LocalPort";ApiBase="http://127.0.0.1:$LocalPort/v1";SshTarget="${UserName}@${RemoteHost}";LocalPortInUse=$occupied} | Format-List | Out-Host
if($CheckOnly){return}
if($occupied){throw "Local port $LocalPort is occupied. Reuse the existing tunnel or specify another -LocalPort. No process was stopped."}
Write-Host 'Keep this window open. Ctrl+C closes the SSH tunnel.'
& $sshExe '-N' '-i' $keyPath '-o' 'BatchMode=yes' '-o' 'StrictHostKeyChecking=yes' '-o' 'ConnectTimeout=10' '-o' 'ExitOnForwardFailure=yes' '-o' 'ServerAliveInterval=30' '-o' 'ServerAliveCountMax=3' '-L' "127.0.0.1:${LocalPort}:127.0.0.1:18080" "${UserName}@${RemoteHost}"
if($LASTEXITCODE -ne 0){throw "SSH exited with code $LASTEXITCODE"}
