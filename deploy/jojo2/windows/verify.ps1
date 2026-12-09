# Read-only check of the domain. Prints one JSON document; changes nothing.
$ErrorActionPreference = 'Stop'
Import-Module ActiveDirectory
$root = 'OU=Madebymam,DC=corp,DC=madebymam,DC=com'
$policy = Get-ADDefaultDomainPasswordPolicy
$agentGroups = (Get-ADPrincipalGroupMembership svc-itagent).Name
[ordered]@{
    domain          = (Get-ADDomain).DNSRoot
    netbios         = (Get-ADDomain).NetBIOSName
    ous             = @(Get-ADOrganizationalUnit -Filter * -SearchBase $root | Sort-Object DistinguishedName | ForEach-Object { $_.DistinguishedName -replace ",$root$", '' })
    groups          = @(Get-ADGroup -Filter * -SearchBase "OU=Grupper,$root" | Sort-Object Name | ForEach-Object Name)
    staff           = @(Get-ADUser -Filter * -SearchBase "OU=Anvandare,$root" -Properties Department | Sort-Object SamAccountName | ForEach-Object { "$($_.SamAccountName)|$($_.Department)|$($_.Enabled)" })
    nested          = @(Get-ADGroupMember 'Ekonomi-Delat' | ForEach-Object Name)
    min_length      = $policy.MinPasswordLength
    lockout_after   = $policy.LockoutThreshold
    gpo_links       = @((Get-GPInheritance -Target "OU=Anvandare,$root").GpoLinks | ForEach-Object DisplayName)
    share           = (Get-SmbShare -Name Delat).FolderEnumerationMode.ToString()
    ekonomi_acl     = @((Get-Acl C:\Delat\Ekonomi).Access | ForEach-Object { "$($_.IdentityReference)|$($_.FileSystemRights)" })
    salj_acl_has_ekonomi = [bool]((Get-Acl C:\Delat\Salj).Access | Where-Object { $_.IdentityReference -like '*Ekonomi*' })
    agent_groups    = @($agentGroups)
    agent_is_admin  = [bool]($agentGroups | Where-Object { $_ -match 'Admin' })
    dc_diag_errors  = @(dcdiag /q)
} | ConvertTo-Json -Depth 4
