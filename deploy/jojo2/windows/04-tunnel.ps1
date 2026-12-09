# Step 4: the private tunnel from DC01 out to the VPS.
#
#   04-tunnel.ps1 -Stage keys                       installs WireGuard, makes this server's key pair,
#                                                   prints the PUBLIC key (safe to share)
#   04-tunnel.ps1 -Stage connect -VpsPublicKey ...  writes the tunnel and starts it at every boot
#
# The server calls out; nothing calls in. Only the VPS's tunnel address is
# routed through the tunnel, so the rest of the VPS is unreachable from here.
param([Parameter(Mandatory)][ValidateSet('keys', 'connect')][string]$Stage, [string]$VpsPublicKey = '')
$ErrorActionPreference = 'Stop'
$wg = 'C:\Program Files\WireGuard'

if ($Stage -eq 'keys') {
    if (-not (Test-Path "$wg\wg.exe")) {
        [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
        $index = (Invoke-WebRequest -UseBasicParsing 'https://download.wireguard.com/windows-client/').Content
        $name = [regex]::Matches($index, 'wireguard-amd64-[0-9.]+\.msi') | ForEach-Object Value |
            Sort-Object { [version]($_ -replace 'wireguard-amd64-|\.msi', '') } | Select-Object -Last 1
        Invoke-WebRequest -UseBasicParsing "https://download.wireguard.com/windows-client/$name" -OutFile "C:\lab\$name"
        # Only install it if Windows confirms the file is signed by its publisher.
        $signature = Get-AuthenticodeSignature "C:\lab\$name"
        if ($signature.Status -ne 'Valid' -or $signature.SignerCertificate.Subject -notmatch 'WireGuard LLC') {
            throw "the downloaded installer is not validly signed by WireGuard LLC ($($signature.Status))"
        }
        Start-Process msiexec.exe -ArgumentList "/i C:\lab\$name /qn /norestart DO_NOT_LAUNCH=1" -Wait
    }
    if (-not (Test-Path C:\lab\wg-private.key)) {
        & "$wg\wg.exe" genkey | Set-Content C:\lab\wg-private.key -Encoding ascii
        icacls C:\lab\wg-private.key /inheritance:r /grant 'SYSTEM:F' /grant 'BUILTIN\Administrators:F' | Out-Null
    }
    (Get-Content C:\lab\wg-private.key | & "$wg\wg.exe" pubkey).Trim()
    return
}

if ($VpsPublicKey -notmatch '^[A-Za-z0-9+/]{43}=$') { throw 'the VPS public key does not look like a WireGuard key' }
$private = (Get-Content C:\lab\wg-private.key).Trim()
@"
[Interface]
PrivateKey = $private
Address = 10.88.0.2/30

[Peer]
PublicKey = $VpsPublicKey
AllowedIPs = 10.88.0.1/32
Endpoint = 192.3.14.142:51820
PersistentKeepalive = 25
"@ | Set-Content C:\lab\lab.conf -Encoding ascii
icacls C:\lab\lab.conf /inheritance:r /grant 'SYSTEM:F' /grant 'BUILTIN\Administrators:F' | Out-Null
if (Get-Service 'WireGuardTunnel$lab' -ErrorAction SilentlyContinue) {
    & "$wg\wireguard.exe" /uninstalltunnelservice lab
    Start-Sleep -Seconds 3
}
& "$wg\wireguard.exe" /installtunnelservice C:\lab\lab.conf
Start-Sleep -Seconds 12
$handshake = (& "$wg\wg.exe" show lab latest-handshakes) -split '\s+' | Select-Object -Last 1
if ([int64]$handshake -gt 0) { 'tunnel up: the VPS answered' } else { 'tunnel installed, but no answer from the VPS yet' }
