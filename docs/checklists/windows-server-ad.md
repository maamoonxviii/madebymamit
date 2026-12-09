# Checklist: Windows Server and Active Directory

You do every step here by hand. Each step says **what** to do and **why**, so
you can explain it in an interview. Tick the box when a step is done. Nothing
in this file is automated on purpose.

Everything is fictional: "Madebymam Handel AB" is a lab company, and every
account is made up.

**What you will have at the end**

- A Windows Server 2025 domain controller, `DC01`, for the domain `corp.madebymam.com`.
- Departments as OUs, groups per role and per resource, three Group Policies,
  and a file share with permissions per department.
- Two service accounts with only the rights they need.
- Encrypted LDAP (LDAPS), which the lab needs to reset passwords.
- A private tunnel from the server to the VPS. Nothing connects in to your home.

**Time:** about two evenings. Parts 1 to 3 the first evening, the rest the second.

**Where the server lives:** in a virtual machine on jojo2, on its own walled-off
network (10.77.0.0/24). The walls are already built and tested: the VM can reach
the internet and nothing in your home. See part 9 for how to re-run that test.

---

## Part 0. Before you start

- [ ] **Download the Windows Server 2025 evaluation ISO** from the Microsoft
      Evaluation Center (search "Windows Server 2025 evaluation"). Choose the
      64-bit ISO, English. Microsoft asks for a name and e-mail first.
      *Why:* the evaluation edition is free for 180 days, which is enough for the lab.
- [ ] **Copy the ISO to jojo2** as
      `/var/lib/libvirt/images/windows-server-2025-eval.iso`.
- [ ] **Decide two passwords and store them in your password manager:**
      the local Administrator password and the Directory Services Restore Mode
      (DSRM) password. Do not reuse a password you use anywhere else.
      *Why:* DSRM is the emergency login used when Active Directory itself is broken.

## Part 1. Create the virtual machine and install Windows

- [ ] On jojo2, as root: `sh /opt/company-lab-host/create_vm.sh`
      *What it does:* creates a VM with 2 processor cores, 4 GB memory and a
      60 GB disk on the walled-off network, and starts it from the ISO. It
      refuses to run if the walls are not up.
- [ ] Open the VM's screen: in the jojo2 desktop, run `virt-viewer companylab-dc01`.
      Press a key when it says "Press any key to boot from CD or DVD".
- [ ] In the installer choose **Windows Server 2025 Standard Evaluation (Desktop Experience)**.
      *Why Desktop Experience:* it has the graphical tools you will use below.
      Server Core has no desktop and is managed remotely.
- [ ] Choose "Custom: Install only", select the empty 60 GB disk, and continue.
- [ ] Set the Administrator password you decided in part 0.

## Part 2. Basic server settings

- [ ] **Give the server a fixed address.** Settings > Network > Ethernet > Edit IP:
      address `10.77.0.10`, mask `255.255.255.0`, gateway `10.77.0.1`,
      DNS `9.9.9.9` for now (it changes in part 3).
      *Why:* a domain controller must always be found at the same address,
      because every other machine uses it for name lookups.
- [ ] Check that the internet works: open a command prompt and run `ping 9.9.9.9`.
- [ ] **Rename the server** to `DC01` (Server Manager > Local Server > Computer name) and restart.
      *Why:* renaming a domain controller later is painful, so do it first.
- [ ] **Set the time zone** to (UTC+01:00) Stockholm.
      *Why:* Kerberos logins fail if clocks differ by more than five minutes.
- [ ] **Install updates** (Settings > Windows Update) and restart until none are left.
- [ ] **Take a snapshot** on jojo2: `virsh snapshot-create-as companylab-dc01 clean-install`.
      *Why:* if a later step goes wrong you can return to this point in a minute.

## Part 3. Make it a domain controller

- [ ] Server Manager > Add roles and features > **Active Directory Domain Services**
      (accept the extra features it suggests).
- [ ] Click the flag in Server Manager > **Promote this server to a domain controller**.
  - [ ] "Add a new forest", root domain name `corp.madebymam.com`.
        *Why this name:* best practice is a subdomain of a domain you own. It can
        never clash with someone else's name, and it is kept apart from the public
        website's name. It is never published on the internet.
  - [ ] Forest and domain functional level: leave the newest.
  - [ ] Keep **DNS server** and **Global Catalog** ticked. Enter the DSRM password.
        *Why DNS:* Active Directory finds its own services through DNS records, so
        the domain controller runs the DNS for the domain.
  - [ ] Ignore the warning "a delegation for this DNS server cannot be created".
        *Why:* it only matters if the name were published in public DNS.
  - [ ] NetBIOS name: `MADEBYMAM`. Leave the folder paths as they are. Install. The server restarts.
- [ ] Log in as `MADEBYMAM\Administrator`.
- [ ] **Point the server's DNS at itself:** in the network settings change DNS to `127.0.0.1`.
- [ ] **Add a forwarder:** DNS Manager > right-click DC01 > Properties > Forwarders > add `9.9.9.9`.
      *Why:* the server answers for `corp.madebymam.com` itself and passes every
      other question to a public DNS server.
- [ ] Check: in PowerShell, `Get-ADDomain` shows `corp.madebymam.com`, and
      `dcdiag /q` prints nothing (nothing means no errors).

## Part 4. Structure: OUs

Open **Active Directory Users and Computers**. Turn on View > Advanced Features.

- [ ] Create this tree of organisational units (right-click > New > Organizational Unit):

```
corp.madebymam.com
└── Madebymam
    ├── Anvandare
    │   ├── Ekonomi
    │   ├── Salj
    │   ├── Lager
    │   ├── Inkop
    │   ├── Kundtjanst
    │   └── Ledning
    ├── Grupper
    ├── Grupper-Skyddade
    ├── Datorer
    ├── Tjanstekonton
    └── Avslutade
```

*Why OUs:* an OU is a container you can attach Group Policies to and hand out
admin rights on. Departments as OUs let a policy apply to one department.
*Why not use the built-in "Users" folder:* it is not an OU, so policies cannot be linked to it.
*Why "Avslutade":* people who leave are disabled and moved here instead of
deleted, so their history is kept and nothing is lost by mistake.
*Why no å, ä, ö in the names:* names without them work in every tool and script.

## Part 5. Groups

Create these in the `Grupper` OU (right-click > New > Group).

- [ ] **Role groups**, scope Global, type Security, one per department:
      `Roll-Ekonomi`, `Roll-Salj`, `Roll-Lager`, `Roll-Inkop`, `Roll-Kundtjanst`, `Roll-Ledning`.
- [ ] **Resource groups**, scope Domain local, type Security:
      `Ekonomi-Delat`, `Salj-Delat`, `Lager-Delat`, `Inkop-Delat`, `Kundtjanst-Delat`,
      `Ledning-Delat`, `Skrivare-Plan1`, `Skrivare-Lager`, `CRM-Anvandare`, `Handdator-Anvandare`.
- [ ] **Sensitive groups**, created in the `Grupper-Skyddade` OU instead:
      `Ekonomi-Lon`, `Ledning-Konfidentiellt`, `IT-Admin`.
      *Why a separate OU:* the IT agent's account is given rights on `Grupper` only, so
      Windows itself stops it from changing these three, whatever the agent's own rules say.
- [ ] **Put each role group inside its department's shared-folder group**, for
      example `Roll-Ekonomi` as a member of `Ekonomi-Delat`.

*Why two kinds of group:* this is the standard pattern, often called AGDLP.
People go into a role group. Role groups go into resource groups. Permissions
are given only to resource groups. When someone changes job you move them
between role groups and every permission follows.
*Why the names matter:* the IT agent's list of groups it may hand out is in
`config/lab.toml` and uses exactly these names.

## Part 6. Group Policies

Open **Group Policy Management**.

- [ ] **Passwords and lockout** (edit the existing *Default Domain Policy*):
      Computer Configuration > Policies > Windows Settings > Security Settings > Account Policies.
      Minimum length 12, complexity on, history 10.
      Lockout threshold 5 wrong attempts, lockout duration 15 minutes, reset counter after 15 minutes.
      *Why here:* password rules for domain accounts only take effect in a policy linked to the domain itself.
      *Why lockout:* it stops password guessing, and it is what produces the "my account is locked" tickets.
- [ ] **Screen lock**: new policy `MBM-Skarmlas`, linked to the `Anvandare` OU.
      User Configuration > Policies > Administrative Templates > Control Panel > Personalization:
      enable "Screen saver timeout" 600 seconds and "Password protect the screen saver".
      *Why:* an unattended unlocked computer is the simplest way in.
- [ ] **Shared drive**: new policy `MBM-Delad-Enhet`, linked to the `Anvandare` OU.
      User Configuration > Preferences > Windows Settings > Drive Maps > New > Mapped Drive.
      One entry per department: location `\\DC01\Delat\Ekonomi`, drive letter `S:`,
      and on the Common tab "Item-level targeting" > the user is a member of `Roll-Ekonomi`.
      *Why:* everyone gets their own department's folder as S: without anyone visiting each computer.
- [ ] Check: `gpresult /r` on the server lists the policies.

## Part 7. File share

- [ ] Create the folder `C:\Delat` with one subfolder per department:
      `Ekonomi`, `Salj`, `Lager`, `Inkop`, `Kundtjanst`, `Ledning`.
- [ ] Share `C:\Delat` as `Delat` (Properties > Sharing > Advanced Sharing).
      Share permissions: *Authenticated Users: Change*. Remove *Everyone*.
- [ ] On `C:\Delat`, Security > Advanced: **disable inheritance** (convert to explicit),
      then remove the generic *Users* entries. Keep *SYSTEM* and *Administrators* at Full control.
      Add *Authenticated Users* with "List folder" for **this folder only**.
- [ ] On each subfolder add its group with **Modify**, for example `Ekonomi-Delat` on `Ekonomi`.
- [ ] Server Manager > File and Storage Services > Shares > Delat > Properties > Settings:
      tick **Enable access-based enumeration**.
      *Why:* people only see the folders they are allowed to open.

*Why two layers of permission:* the share permission is the outer door and the
NTFS permission is the lock on each room. The stricter one wins, so the share is
kept wide and the real control is done in NTFS, in one place.

## Part 8. Service accounts with least privilege

Create both in the `Tjanstekonton` OU, with long random passwords, "Password never expires" ticked.

- [ ] `svc-keycloak`: used by single sign-on to **read** users and groups. Give it no extra rights.
      *Why:* an ordinary domain user can already read the directory.
- [ ] `svc-itagent`: used by the IT agent. Its password goes in the VPS's `.env`
      as `AD_SERVICE_ACCOUNT_PASSWORD` (I will tell you how when we connect it).
- [ ] Give `svc-itagent` narrow rights with the **Delegation of Control** wizard
      (right-click the OU > Delegate Control):
  - [ ] On `Anvandare`: "Reset user passwords and force password change at next logon".
  - [ ] On `Anvandare`: custom task > only User objects > "Read lockoutTime" and "Write lockoutTime".
        *Why:* unlocking an account is exactly "set lockoutTime to 0".
  - [ ] On `Anvandare` and `Avslutade`: custom task > only User objects > "Create" and "Delete"
        (what onboarding, and moving a leaver to `Avslutade`, need). Do **not** give Full control.
  - [ ] On `Anvandare`: custom task > only User objects > read and write `accountExpires`.
        *Why not `userAccountControl`:* that attribute also holds switches that weaken an
        account, such as "password not required". Making the account expire shuts a leaver
        out just as well and gives the service account nothing else.
  - [ ] On `Grupper`: "Modify the membership of a group".
- [ ] Make sure `svc-itagent` is **not** a member of Domain Admins or any admin group.

*Why this matters:* the AI agent can only ever do what this account can do. Even
if the agent were tricked, Windows itself refuses anything outside these rights.
This is the second lock behind the agent's own allowlist.

## Part 9. Encrypted LDAP (LDAPS)

- [ ] Server Manager > Add roles and features > **Active Directory Certificate Services**
      > role service "Certification Authority".
- [ ] Configure it: **Enterprise CA**, **Root CA**, new private key, defaults for the rest.
- [ ] Restart the server. It requests a certificate for itself automatically.
- [ ] Check: run `ldp.exe` > Connection > Connect > server `DC01.corp.madebymam.com`,
      port `636`, tick SSL. It must connect without an error.
- [ ] Export the CA certificate for the VPS: `certutil -ca.cert C:\madebymam-ca.cer`.

*Why:* Active Directory refuses to change a password over an unencrypted
connection. LDAPS is LDAP inside TLS, and it needs a certificate on the server.
*Downside you should be able to state:* a CA on the domain controller is fine for
a lab. In production the CA is a separate, well-protected server.

## Part 10. The private tunnel to the VPS

- [ ] Install **WireGuard for Windows** on DC01 (from wireguard.com).
- [ ] WireGuard > Add Tunnel > "Add empty tunnel". Name it `lab`. Copy the **public key** it shows.
- [ ] Send me that public key. I run the VPS side and give you the VPS's public key.
      (Public keys are safe to share. Never share the private key.)
- [ ] Fill in the tunnel like this, keeping the PrivateKey line WireGuard wrote:

```
[Interface]
PrivateKey = (already there)
Address = 10.88.0.2/30

[Peer]
PublicKey = (the VPS public key I give you)
AllowedIPs = 10.88.0.1/32
Endpoint = 192.3.14.142:51820
PersistentKeepalive = 25
```

- [ ] Activate it, and tick "start at boot" behaviour by leaving it active.
- [ ] **Windows Firewall:** add inbound rules that allow TCP 389 and TCP 636
      **only from 10.88.0.1**. Do not open anything to "Any".

*Why this direction:* the server calls out to the VPS, the same way a web
browser calls out. Your router opens no port, so nothing on the internet can
start a connection into your home.
*Why AllowedIPs is one address:* only traffic for the VPS's tunnel address goes
through the tunnel. Everything else on the VPS is unreachable from the server.

## Part 11. Check that the walls still hold

- [ ] On jojo2, as root: `sh /opt/company-lab-host/test_walls.sh`
      Every line must say PASS. It plugs a stand-in machine into the VM's network
      and tries to reach your router, jojo2, your other devices and Tailscale.
- [ ] From inside DC01: `ping 192.168.1.1` must time out, and `ping 9.9.9.9` must answer.
- [ ] Tell me when this part is done. I then run the read-only check that lists
      your OUs and groups, and connect single sign-on.

## When you are finished

- [ ] Take a second snapshot: `virsh snapshot-create-as companylab-dc01 ad-ready`.
- [ ] Note the date in `docs/andringslogg.md`. The evaluation runs out 180 days after installation.
      `slmgr /dlv` on the server shows the days left, and `slmgr /rearm` extends it.

## Questions an interviewer may ask, with short answers

| Question | Answer |
|---|---|
| What is the difference between an OU and a group? | An OU organises objects so policies and admin rights can be applied to them. A group collects people so permissions can be given to them. |
| Why role groups inside resource groups? | Permissions are set once on the resource group. People move between role groups when they change job, and access follows. |
| Share permissions or NTFS permissions? | Both apply and the stricter wins. Keep the share wide and do the real control in NTFS. |
| What does an account unlock actually change? | It sets the user's `lockoutTime` attribute to 0. |
| Why can the agent not make itself admin? | Its service account only has delegated rights on two OUs. Windows refuses anything else, whatever the agent asks for. |
| Why LDAPS? | Password changes over LDAP require an encrypted connection. |
| How does the home network stay closed? | The server starts an outbound tunnel to the VPS. No router port is open, and a firewall on the host blocks the VM from every private address. |
