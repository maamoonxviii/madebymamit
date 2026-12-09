# Step 2: everything inside the domain. Safe to run again: each part checks
# whether it already exists.
#
# Standard input: two lines, the passwords for svc-keycloak and svc-itagent.
# C:\lab\staff.json: the fictional employees (from config/personas.toml).
$ErrorActionPreference = 'Stop'
Import-Module ActiveDirectory
Import-Module GroupPolicy
$keycloakPw = ConvertTo-SecureString ([Console]::In.ReadLine()) -AsPlainText -Force
$agentPw    = ConvertTo-SecureString ([Console]::In.ReadLine()) -AsPlainText -Force
$domain = 'DC=corp,DC=madebymam,DC=com'
$root   = "OU=Madebymam,$domain"
$departments = 'Ekonomi', 'Salj', 'Lager', 'Inkop', 'Kundtjanst', 'Ledning'

# --- DNS: answer for our own domain, pass everything else on -----------------
$nic = Get-NetAdapter | Where-Object Status -eq 'Up' | Select-Object -First 1
Set-DnsClientServerAddress -InterfaceIndex $nic.ifIndex -ServerAddresses 127.0.0.1
Set-DnsServerForwarder -IPAddress 9.9.9.9, 1.1.1.1 -UseRootHint $false

# --- Time: the first domain controller is the clock for the whole domain, so it
# --- takes its time from public time servers and not from the virtual hardware.
w32tm /config /manualpeerlist:"0.se.pool.ntp.org 1.se.pool.ntp.org" /syncfromflags:manual /reliable:yes /update | Out-Null
Restart-Service W32Time

# --- OUs: containers that policies and admin rights can be attached to ---------
function Ensure-OU($name, $path) {
    if (-not (Get-ADOrganizationalUnit -Filter "Name -eq '$name'" -SearchBase $path -SearchScope OneLevel)) {
        New-ADOrganizationalUnit -Name $name -Path $path -ProtectedFromAccidentalDeletion $true
    }
}
Ensure-OU 'Madebymam' $domain
'Anvandare', 'Grupper', 'Grupper-Skyddade', 'Datorer', 'Tjanstekonton', 'Avslutade' | ForEach-Object { Ensure-OU $_ $root }
$departments | ForEach-Object { Ensure-OU $_ "OU=Anvandare,$root" }

# --- Groups: people go in role groups, role groups go in resource groups, -------
# --- and permissions are given only to resource groups (AGDLP). ------------------
function Ensure-Group($name, $scope, $description, $ou = 'Grupper') {
    $existing = Get-ADGroup -Filter "Name -eq '$name'"
    if (-not $existing) {
        New-ADGroup -Name $name -GroupScope $scope -GroupCategory Security -Path "OU=$ou,$root" -Description $description
    } elseif ($existing.DistinguishedName -ne "CN=$name,OU=$ou,$root") {
        # A group found in the wrong OU is moved to where it belongs, so a sensitive
        # group can never be left behind in an OU the IT agent has rights on.
        Move-ADObject -Identity $existing.DistinguishedName -TargetPath "OU=$ou,$root"
    }
}
foreach ($d in $departments) {
    Ensure-Group "Roll-$d" Global "Alla som arbetar på avdelningen $d"
    Ensure-Group "$d-Delat" DomainLocal "Ändra-rätt i avdelningens delade mapp"
    Add-ADGroupMember -Identity "$d-Delat" -Members "Roll-$d" -ErrorAction SilentlyContinue
}
'Skrivare-Plan1', 'Skrivare-Lager', 'CRM-Anvandare', 'Handdator-Anvandare' |
    ForEach-Object { Ensure-Group $_ DomainLocal 'Resursgrupp som IT-agenten får dela ut till rätt avdelning' }
# Sensitive groups live in their own OU, where the IT agent's account has no
# rights at all. Even a bug in the agent's own rules could not add anyone here.
'Ekonomi-Lon', 'Ledning-Konfidentiellt', 'IT-Admin' |
    ForEach-Object { Ensure-Group $_ DomainLocal 'Känslig grupp. IT-agentens konto kan inte ändra den' 'Grupper-Skyddade' }

# --- The fictional staff -----------------------------------------------------------
$staff = Get-Content C:\lab\staff.json -Raw -Encoding UTF8 | ConvertFrom-Json
foreach ($p in $staff) {
    if (-not (Get-ADUser -Filter "SamAccountName -eq '$($p.username)'")) {
        # A long random password nobody knows; the person must set their own.
        $random = -join ((48..57) + (65..90) + (97..122) | Get-Random -Count 24 | ForEach-Object { [char]$_ })
        $first, $last = $p.full_name -split ' ', 2
        New-ADUser -Name $p.full_name -GivenName $first -Surname $last -DisplayName $p.full_name `
            -SamAccountName $p.username -UserPrincipalName "$($p.username)@corp.madebymam.com" `
            -Title $p.role -Department $p.department -Company 'Madebymam Handel AB (fiktivt)' `
            -Path "OU=$($p.department),OU=Anvandare,$root" -Enabled $true -ChangePasswordAtLogon $true `
            -AccountPassword (ConvertTo-SecureString "Aa1!$random" -AsPlainText -Force)
    }
    Add-ADGroupMember -Identity "Roll-$($p.department)" -Members $p.username -ErrorAction SilentlyContinue
}
foreach ($p in $staff | Where-Object manager) { Set-ADUser -Identity $p.username -Manager $p.manager }
# Every account has an e-mail address, as in a real company. The domain
# "madebymam.example" is reserved for examples, so mail to it goes nowhere.
Get-ADUser -Filter * -SearchBase "OU=Anvandare,$root" -Properties mail | Where-Object { -not $_.mail } |
    ForEach-Object { Set-ADUser -Identity $_ -EmailAddress "$($_.SamAccountName)@madebymam.example" }

# --- Policies -----------------------------------------------------------------------
# Password and lockout rules only take effect when set on the domain itself.
Set-ADDefaultDomainPasswordPolicy -Identity 'corp.madebymam.com' -MinPasswordLength 12 -ComplexityEnabled $true `
    -PasswordHistoryCount 10 -LockoutThreshold 5 -LockoutDuration '00:15:00' -LockoutObservationWindow '00:15:00'
# Screen lock after ten minutes, for everyone under Anvandare.
if (-not (Get-GPO -Name 'MBM-Skarmlas' -ErrorAction SilentlyContinue)) {
    New-GPO -Name 'MBM-Skarmlas' -Comment 'Låser skärmen efter 10 minuter' | Out-Null
    New-GPLink -Name 'MBM-Skarmlas' -Target "OU=Anvandare,$root" | Out-Null
}
$desktop = 'HKCU\Software\Policies\Microsoft\Windows\Control Panel\Desktop'
Set-GPRegistryValue -Name 'MBM-Skarmlas' -Key $desktop -ValueName ScreenSaveActive    -Type String -Value '1'   | Out-Null
Set-GPRegistryValue -Name 'MBM-Skarmlas' -Key $desktop -ValueName ScreenSaveTimeOut   -Type String -Value '600' | Out-Null
Set-GPRegistryValue -Name 'MBM-Skarmlas' -Key $desktop -ValueName ScreenSaverIsSecure -Type String -Value '1'   | Out-Null

# --- File share: wide at the share, strict in NTFS -------------------------------------
New-Item -ItemType Directory -Path C:\Delat -Force | Out-Null
icacls C:\Delat /inheritance:r /grant 'SYSTEM:(OI)(CI)F' /grant 'BUILTIN\Administrators:(OI)(CI)F' `
    /grant 'NT AUTHORITY\Authenticated Users:(RX)' | Out-Null     # list this folder only
foreach ($d in $departments) {
    New-Item -ItemType Directory -Path "C:\Delat\$d" -Force | Out-Null
    icacls "C:\Delat\$d" /grant "MADEBYMAM\$d-Delat:(OI)(CI)M" | Out-Null
}
if (-not (Get-SmbShare -Name Delat -ErrorAction SilentlyContinue)) {
    # Access-based enumeration: people only see the folders they may open.
    New-SmbShare -Name Delat -Path C:\Delat -ChangeAccess 'NT AUTHORITY\Authenticated Users' `
        -FolderEnumerationMode AccessBased | Out-Null
}

# --- Service accounts with only the rights they need -------------------------------------
function Ensure-Service($name, $password, $description) {
    if (-not (Get-ADUser -Filter "SamAccountName -eq '$name'")) {
        New-ADUser -Name $name -SamAccountName $name -UserPrincipalName "$name@corp.madebymam.com" `
            -Path "OU=Tjanstekonton,$root" -Description $description -Enabled $true `
            -PasswordNeverExpires $true -CannotChangePassword $true -AccountPassword $password
    } else {
        Set-ADAccountPassword -Identity $name -Reset -NewPassword $password
    }
}
Ensure-Service 'svc-keycloak' $keycloakPw 'Läser användare och grupper för enkel inloggning. Inga extra rättigheter'
Ensure-Service 'svc-itagent'  $agentPw    'IT-agentens konto. Delegerade rättigheter på Anvandare, Avslutade och Grupper'

$agent = 'MADEBYMAM\svc-itagent'
$users, $left, $groups = "OU=Anvandare,$root", "OU=Avslutade,$root", "OU=Grupper,$root"
# Reset passwords and force a change at next logon.
dsacls $users /I:S /G "${agent}:CA;Reset Password;user" | Out-Null
dsacls $users /I:S /G "${agent}:RPWP;pwdLastSet;user" | Out-Null
# Unlocking an account is exactly "set lockoutTime to 0".
dsacls $users /I:S /G "${agent}:RPWP;lockoutTime;user" | Out-Null
# Onboarding and offboarding: create user accounts under Anvandare, and move
# leavers to Avslutade. Create and delete-child are what a move needs; there is
# no full control, and no right to change permissions or ownership.
foreach ($ou in $users, $left) {
    dsacls $ou /I:T /G "${agent}:CCDC;user" | Out-Null
}
# The one attribute it may write on an existing account is the expiry date:
# that is how a leaver is shut out. It may NOT write userAccountControl, which
# also holds switches that would weaken an account (for example "no password
# required"). Names and department are set when the account is created.
dsacls $users /I:S /G "${agent}:RPWP;accountExpires;user" | Out-Null
# Moving a leaver to Avslutade also needs write access to the two naming
# attributes, because a move is recorded as a (possible) rename.
dsacls $users /I:S /G "${agent}:WP;cn;user" | Out-Null
dsacls $users /I:S /G "${agent}:WP;name;user" | Out-Null
# Change who is a member of the groups in the Grupper OU. Grupper-Skyddade is not delegated.
dsacls $groups /I:S /G "${agent}:RPWP;member;group" | Out-Null

'structure done'
