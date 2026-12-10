# Writes the directory's own content to C:\lab\export.zip: organisational units,
# groups, users and memberships as text, and every group policy. No passwords
# are in it: Windows does not hand those out this way.
$ErrorActionPreference = 'Stop'
$dir = 'C:\lab\export'
Remove-Item -Recurse -Force $dir -ErrorAction SilentlyContinue
New-Item -ItemType Directory $dir | Out-Null
$filter = '(|(objectClass=organizationalUnit)(objectClass=group)(objectClass=user))'
$fields = 'objectClass,name,sAMAccountName,userPrincipalName,displayName,title,department,mail,memberOf,member,description,userAccountControl,accountExpires'
ldifde -f "$dir\directory.ldf" -d 'DC=corp,DC=madebymam,DC=com' -p subtree -r $filter -l $fields | Out-Null
if (-not (Test-Path "$dir\directory.ldf")) { throw 'the directory export was not written' }
Backup-GPO -All -Path $dir | Out-Null
Remove-Item 'C:\lab\export.zip' -ErrorAction SilentlyContinue
Compress-Archive -Path "$dir\*" -DestinationPath 'C:\lab\export.zip'
'export written'
