# Step 1: make DC01 a domain controller for a new forest.
# The DSRM password arrives on standard input, never on the command line.
# The server restarts by itself when this is done.
$ErrorActionPreference = 'Stop'
$dsrm = ConvertTo-SecureString ([Console]::In.ReadLine()) -AsPlainText -Force

# Why: the role files must be on the server before it can be promoted.
Install-WindowsFeature AD-Domain-Services -IncludeManagementTools | Out-Null

# Why this name: a subdomain of a domain the owner controls can never clash with
# someone else's, and it is kept apart from the public website's name.
# Why DNS: Active Directory finds its own services through DNS records.
Install-ADDSForest -DomainName 'corp.madebymam.com' -DomainNetbiosName 'MADEBYMAM' `
    -InstallDns -SafeModeAdministratorPassword $dsrm -Force -WarningAction SilentlyContinue | Out-Null
