# Step 3: encrypted LDAP (LDAPS). Active Directory refuses to change a password
# over an unencrypted connection, and LDAPS needs a certificate on the server.
#
# First choice: a certificate authority in the domain (AD CS), which gives the
# domain controller its certificate automatically. If that cannot be installed
# in this session, a self-signed certificate for the server is used instead and
# this script says so. Either way the certificate to trust ends up in
# C:\lab\ldaps-ca.pem (a public certificate, safe to copy).
$ErrorActionPreference = 'Stop'
$fqdn = 'dc01.corp.madebymam.com'
$method = 'ad-cs'

function Server-Cert {
    Get-ChildItem Cert:\LocalMachine\My | Where-Object {
        $_.HasPrivateKey -and ($_.DnsNameList.Unicode -contains $fqdn) -and
        ($_.EnhancedKeyUsageList.ObjectId -contains '1.3.6.1.5.5.7.3.1')
    } | Sort-Object NotAfter -Descending | Select-Object -First 1
}

if (-not (Server-Cert)) {
    try {
        Install-WindowsFeature ADCS-Cert-Authority -IncludeManagementTools | Out-Null
        if (-not (Get-Service CertSvc -ErrorAction SilentlyContinue | Where-Object Status -eq 'Running')) {
            Install-AdcsCertificationAuthority -CAType EnterpriseRootCa -CACommonName 'Madebymam Lab Root CA' `
                -KeyLength 2048 -HashAlgorithmName SHA256 -ValidityPeriod Years -ValidityPeriodUnits 5 -Force | Out-Null
        }
        # Ask for the domain controller's certificate now instead of waiting for the next automatic round.
        foreach ($try in 1..18) {
            certutil -pulse | Out-Null
            gpupdate /target:computer /force | Out-Null
            if (Server-Cert) { break }
            Start-Sleep -Seconds 10
        }
        if (-not (Server-Cert)) { throw 'the CA did not issue a domain controller certificate in time' }
        certutil -ca.cert C:\lab\ldaps-ca.cer | Out-Null
    } catch {
        $method = "self-signed (AD CS was not used: $($_.Exception.Message))"
        $cert = New-SelfSignedCertificate -DnsName $fqdn, 'dc01' -CertStoreLocation Cert:\LocalMachine\My `
            -KeyUsage DigitalSignature, KeyEncipherment -NotAfter (Get-Date).AddYears(3) `
            -TextExtension @('2.5.29.37={text}1.3.6.1.5.5.7.3.1') -Provider 'Microsoft RSA SChannel Cryptographic Provider'
        Export-Certificate -Cert $cert -FilePath C:\lab\ldaps-ca.cer | Out-Null
    }
} else {
    $method = 'already in place'
    if (-not (Test-Path C:\lab\ldaps-ca.cer)) {
        if (Get-Service CertSvc -ErrorAction SilentlyContinue) { certutil -ca.cert C:\lab\ldaps-ca.cer | Out-Null }
        else { Export-Certificate -Cert (Server-Cert) -FilePath C:\lab\ldaps-ca.cer | Out-Null }
    }
}
Remove-Item C:\lab\ldaps-ca.pem -ErrorAction SilentlyContinue
certutil -encode C:\lab\ldaps-ca.cer C:\lab\ldaps-ca.pem | Out-Null

# Tell Active Directory to pick up the certificate now, without a restart.
$rootDse = [ADSI]'LDAP://RootDSE'
$rootDse.Put('renewServerCertificate', 1)
$rootDse.SetInfo()
Start-Sleep -Seconds 5

# Prove it: open an encrypted LDAP connection to ourselves.
Add-Type -AssemblyName System.DirectoryServices.Protocols
$id = New-Object System.DirectoryServices.Protocols.LdapDirectoryIdentifier($fqdn, 636)
$ldap = New-Object System.DirectoryServices.Protocols.LdapConnection($id)
$ldap.SessionOptions.SecureSocketLayer = $true
$ldap.SessionOptions.VerifyServerCertificate = { param($c, $cert) $true }
$ldap.Bind()
"ldaps ok; method: $method; certificate: $((Server-Cert).Subject), valid to $((Server-Cert).NotAfter.ToString('yyyy-MM-dd'))"
