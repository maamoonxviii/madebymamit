# Systemkarta och förvaltningsplan

**Madebymam Handel AB är ett fiktivt företag i en labbmiljö.** Inga verkliga
personer, kunder eller personuppgifter förekommer. Dokumentet beskriver det som
faktiskt är i drift. Testet `tests/test_docs.py` kontrollerar att systemlistan
nedan stämmer med `compose.yaml`.

Senast uppdaterad: 2026-12-09. Förvaltare: IT-ansvarig (labbets ägare).

## 1. Systemkarta

```
                          INTERNET
                              |
                    +---------+----------+
                    |  VPS (Ubuntu)      |   publika portar: 22, 25, 80, 443
                    |  övriga webbplatser|   (ingen av dem tillhör labbet)
                    +---------+----------+
                              |  labbets tjänster lyssnar bara på 127.0.0.1
        +---------------------+----------------------------------------+
        |  Docker-nätverk "company-lab" (endast på VPS:en)             |
        |                                                              |
        |  keycloak ---- postgres ---- odoo        glpi ---- glpi-db   |
        |     (SSO)     (4 databaser)  (affärssystem) (ärenden) (MariaDB)
        |                    |                          ^              |
        |   n8n ---> lab-gateway ----------------------+---> odoo      |
        |  (flöden)  (utför steg)                       |              |
        |                    |                          |              |
        |  lab-staff   lab-agent   lab-approver   lab-monitor  lab-feed|
        |  (personal)  (IT-agent)  (Telegram)     (larm)       (data ut)|
        +----------------------------+---------------------------------+
                                     |  krypterad tunnel, startas inifrån
                                     |  (inte uppsatt ännu)
                          +----------+-----------+
                          | Windows Server DC01  |  virtuell maskin på jojo2,
                          | Active Directory     |  avskärmad från hemnätverket
                          | (inte installerad än)|
                          +----------------------+
```

## 2. System i drift

| Container | System | Version | Uppgift | Data lagras i |
|---|---|---|---|---|
| `postgres` | PostgreSQL | 16 | Databaser för labbet, Keycloak, Odoo och n8n | volymen `postgres` |
| `keycloak` | Keycloak | 26.8 | Enkel inloggning (SSO). Inte kopplad till AD ännu | databasen `keycloak` |
| `glpi-db` | MariaDB | 11.4 | Databas för GLPI | volymen `glpi-db` |
| `glpi` | GLPI | 12.0 | Ärendehantering och inventarieregister | `glpi-db`, volymen `glpi` |
| `odoo` | Odoo Community | 20.0 | Affärssystem med modulen Orderkoll | databasen `madebymam`, volymen `odoo` |
| `n8n` | n8n | 2.42 | Integrationsflöden: onboarding och offboarding | databasen `n8n`, volymen `n8n` |
| `lab-staff` | Labbtjänst | egen kod | Simulerad personal som skriver ärenden | databasen `lab` |
| `lab-agent` | Labbtjänst | egen kod | IT-agenten: klassar och löser rutinärenden | databasen `lab` |
| `lab-approver` | Labbtjänst | egen kod | Tar emot IT-ansvarigs godkännanden via Telegram | databasen `lab` |
| `lab-gateway` | Labbtjänst | egen kod | Utför stegen i onboarding/offboarding åt n8n | databasen `lab` |
| `lab-monitor` | Labbtjänst | egen kod | Övervakning, larm, veckorapport, veckotest | databasen `lab` |
| `lab-feed` | Labbtjänst | egen kod | Skriver publika datafiler (endast läsrätt) | mappen `feed/` |

Utanför Docker:

| System | Plats | Status |
|---|---|---|
| Virtualiseringsvärd (KVM/libvirt) med avskärmat nätverk | jojo2 | I drift, avskärmningen testad |
| Windows Server 2025 med Active Directory (`corp.madebymam.com`) | virtuell maskin på jojo2 | **Inte installerad.** Görs för hand enligt `docs/checklists/windows-server-ad.md` |
| Krypterad tunnel (WireGuard) mellan DC01 och VPS:en | DC01 och VPS | **Inte uppsatt.** Skript finns, inte kört |
| Säkerhetskopiering (restic) | VPS, `/opt/backups/company-lab-restic` | I drift, återläsning testad |

## 3. Vad som inte är klart

Detta ska stå här så länge det gäller:

- **Active Directory finns inte ännu.** Tills dess arbetar IT-agenten och
  onboardingflödet mot en ersättningskatalog i labbets databas
  (`lab.dir_users`). Varje händelse och loggrad som skrivs under tiden är märkt
  `directory = stand-in`.
- **Enkel inloggning är inte kopplad.** Keycloak körs men har ingen koppling
  till AD, Odoo eller GLPI.
- **Språkmodellen är inte påslagen.** Utan API-nyckel står personalen och
  IT-agenten stilla och inget kostar något.
- **Telegram är inte kopplat.** Godkännanden väntar i kön tills en bot finns.
- **Säkerhetskopian ligger på samma disk som labbet.** En kopia på annan plats saknas.
- **Publika datafiler skrivs men publiceras inte.** Webbplatsen läser dem först i steg 2.

## 4. Integrationer

| Från | Till | Sätt | Syfte |
|---|---|---|---|
| `lab-staff` | GLPI | REST-API, kontot `lab-sim` (profil Hotliner) | Registrera ärenden åt personalen |
| `lab-agent` | GLPI | REST-API, kontot `lab-agent` (profil Technician) | Läsa, besvara och lösa ärenden |
| `lab-agent` | Katalogen | Ersättningskatalog nu, AD via LDAPS senare | Återställa lösenord, låsa upp, lägga till i grupp |
| `lab-agent`, `lab-staff` | Anthropic API | HTTPS utåt | Språkmodell (Claude Haiku 5.5) |
| `lab-approver`, `lab-monitor` | Telegram | HTTPS utåt | Godkännanden och larm |
| `lab-approver` | n8n | Webhook inom Docker-nätverket | Starta godkänt flöde |
| n8n | `lab-gateway` | HTTP inom Docker-nätverket, signerad körningsnyckel | Utföra ett steg i taget |
| `lab-gateway` | Odoo, GLPI, katalogen | XML-RPC, REST-API | Skapa/arkivera användare, registrera utrustning |
| `lab-feed` | Fil på disk | Endast läsrätt i databasen | Publika data, envägs |

## 5. Förvaltningsplan

### Roller

| Roll | Vem | Ansvar |
|---|---|---|
| Systemägare och förvaltare | IT-ansvarig (labbets ägare) | Beslut, godkännanden, ändringar, incidenter |
| Första linjens support | IT-agenten (AI) | Rutinärenden inom en fast lista av åtgärder |
| Användare | Tolv simulerade medarbetare | Skriver ärenden |

### Återkommande uppgifter

| När | Uppgift | Hur | Automatiskt |
|---|---|---|---|
| Varje minut | Övervakning av tjänster, hjärtslag, budget, disk, granskningslogg | `lab-monitor` | Ja |
| Varje natt 02.40 | Säkerhetskopiering | `tools/backup.sh` via cron | Ja |
| Måndag från 06.00 | Veckorapport för föregående vecka | `lab-monitor` | Ja |
| Måndag från 06.00 | Test med 50 ärenden med känt facit | `lab-monitor` | Ja, när API-nyckel finns |
| Den 1:a varje månad 04.10 | Återläsningstest | `tools/restore_test.sh` via cron | Ja |
| Varje månad | Läsa veckorapporter, besluta om modellval per ärendetyp | IT-ansvarig | Nej |
| Varje månad | Uppdatera containeravbilder, kontrollera säkerhetsuppdateringar | Enligt `docs/rutiner/andringshantering.md` | Nej |
| Var 180:e dag | Förlänga utvärderingslicensen för Windows Server | `slmgr /rearm` på DC01 | Nej |
| Vid varje ändring | Uppdatera detta dokument och ändringsloggen | IT-ansvarig | Nej |

### Styrande regler

1. IT-agenten får bara utföra åtgärder på en fast lista. Listan kontrolleras i kod (`lab/policy.py`), inte av språkmodellen.
2. Riskfyllda åtgärder väntar på IT-ansvarigs godkännande.
3. Text i ärenden är uppgifter, aldrig instruktioner.
4. Varje åtgärd skrivs i en granskningslogg som inte kan ändras eller raderas.
5. Modellkostnaden har ett dygnstak och ett månadstak (`config/lab.toml`).
6. Hemligheter finns bara i filen `.env` på servern.

## Summary in English

Madebymam Handel AB is a fictional company in a lab environment. Twelve
containers run on a VPS: PostgreSQL, Keycloak, GLPI with MariaDB, Odoo 20 with
the Orderkoll module, n8n, and six small lab services (simulated staff, IT
agent, approver, gateway, monitor, public feed). None listens on a public port.
Not yet in place: the Windows Server domain controller (set up by hand from the
checklist), single sign-on, the language model key, Telegram, and an off-site
backup copy. Until Active Directory exists, account actions run against a
stand-in directory and are labelled as such. The plan lists roles, recurring
tasks and the governing rules.
