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
                    |  VPS (Ubuntu)      |   publika portar: 22, 25, 80, 443 och
                    |  madebymam.com m.fl|   UDP 51820 (labbets tunnel)
                    |  nginx: /api/lab/ --+--> lab-public (enda vägen in till labbet)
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
                                     |  krypterad tunnel (WireGuard),
                                     |  startas inifrån av DC01
                          +----------+-----------+
                          | Windows Server DC01  |  virtuell maskin på jojo2,
                          | Active Directory     |  avskärmad från hemnätverket
                          | corp.madebymam.com   |
                          +----------------------+
```

## 2. System i drift

| Container | System | Version | Uppgift | Data lagras i |
|---|---|---|---|---|
| `postgres` | PostgreSQL | 16 | Databaser för labbet, Keycloak, Odoo och n8n | volymen `postgres` |
| `keycloak` | Keycloak | 26.8 | Enkel inloggning (SSO) mot Active Directory, för Odoo (OIDC) och GLPI (SAML) | databasen `keycloak` |
| `glpi-db` | MariaDB | 11.4 | Databas för GLPI | volymen `glpi-db` |
| `glpi` | GLPI | 12.0 | Ärendehantering och inventarieregister. Tillägget samlSSO 1.4.1 för SAML-inloggning | `glpi-db`, volymen `glpi` |
| `odoo` | Odoo Community | 20.0 | Affärssystem med modulen Orderkoll och labbets eget tillägg `lab_onboarding` | databasen `madebymam`, volymen `odoo` |
| `n8n` | n8n | 2.42 | Integrationsflöden: onboarding och offboarding | databasen `n8n`, volymen `n8n` |
| `lab-staff` | Labbtjänst | egen kod | Simulerad personal som skriver ärenden | databasen `lab` |
| `lab-agent` | Labbtjänst | egen kod | IT-agenten: klassar och löser rutinärenden | databasen `lab` |
| `lab-approver` | Labbtjänst | egen kod | Tar emot IT-ansvarigs godkännanden via Telegram | databasen `lab` |
| `lab-gateway` | Labbtjänst | egen kod | Utför stegen i onboarding/offboarding åt n8n | databasen `lab` |
| `lab-monitor` | Labbtjänst | egen kod | Övervakning, larm, veckorapport, veckotest | databasen `lab` |
| `lab-feed` | Labbtjänst | egen kod | Skriver publika datafiler (endast läsrätt) | en mapp som webbplatsens server kan läsa |
| `lab-public` | Labbtjänst | egen kod | Den enda labbtjänst som nås från internet: lämnar ut publika datafiler och tar emot besökares ärenden. Har varken databasinloggning eller nycklar | ingen |
| `lab-visitor` | Labbtjänst | egen kod | Hanterar en webbplatsbesökares ärende i en avskild sandlåda | databasen `lab` (endast antal, ingen text) |

Utanför Docker:

| System | Plats | Status |
|---|---|---|
| Virtualiseringsvärd (KVM/libvirt) med avskärmat nätverk | jojo2 | I drift, avskärmningen testad |
| Windows Server 2025 med Active Directory (`corp.madebymam.com`) | virtuell maskin på jojo2 | I drift sedan 2026-12-09. Installerad och konfigurerad med skript (`deploy/jojo2/windows/`) i stället för för hand, så att bygget kan upprepas. Checklistan `docs/checklists/windows-server-ad.md` beskriver samma steg med förklaringar |
| Certifikatutfärdare (AD CS) på DC01 för krypterad LDAP | DC01 | I drift |
| Krypterad tunnel (WireGuard) mellan DC01 och VPS:en | DC01 och VPS, UDP-port 51820 på VPS:en | I drift. DC01 når ingenting på VPS:en; VPS:ens containrar når DC01 på LDAP |
| Säkerhetskopiering (restic) | VPS, `/opt/backups/company-lab-restic` | I drift, återläsning testad |

## 3. Vad som inte är klart

Detta ska stå här så länge det gäller:

- **Enkel inloggning är provad i en riktig webbläsare med ett tillfälligt konto**
  (GLPI med SAML och Odoo med OpenID Connect, 2026-12-10), inte med en anställds konto.
  Personalens konton har slumpade lösenord som ingen känner till, så ingen
  anställd kan logga in förrän ett lösenord har satts.
- **Grupprincipen för delad enhet är inte skapad.** Den kan inte provas utan en
  domänansluten dator och står kvar som övning i checklistan.
- **Windows-servern är långsam.** Värddatorn jojo2 har en mekanisk hårddisk.
  Varje omstart tar flera minuter.
- **Avbilden av domänkontrollanten ligger på samma dator som den virtuella maskinen.**
  Den skyddar mot en felaktig ändring, inte mot att den datorns disk går sönder.
  Mot det finns den nattliga exporten av katalogen, som hämtas därifrån, och
  skripten i `deploy/jojo2/windows/`; efter en ombyggnad får alla konton nya lösenord.
  Återläsning av avbilden är inte provad.
- **Kopian av säkerhetskopian utanför servern jämförs fil för fil men läses inte åter.**
  Återläsningstestet körs mot arkivet på VPS:en.
- **Sabotörens schema är avstängt till och med 2026-12-14**, så att 72-timmarskörningen i steg 1 inte störs.
  Alla åtta fel är byggda och har körts en gång i drift.
- **Sabotörens fel med full disk och utgånget certifikat görs på övervakningens egen
  arbetsvolym**, inte på serverns riktiga disk eller ett riktigt certifikat. De visar att
  kontrollerna larmar, inte hur systemen beter sig när disken verkligen är full.
- **Besöksärenden skyddas utan robotfilter från tredje part.** Skyddet är ett dolt fält,
  minsta tid, gränser per besök och adress samt en egen dagsbudget.

## 4. Integrationer

| Från | Till | Sätt | Syfte |
|---|---|---|---|
| `lab-staff` | GLPI | REST-API, kontot `lab-sim` (profil Hotliner) | Registrera ärenden åt personalen |
| `lab-agent` | GLPI | REST-API, kontot `lab-agent` (profil Technician) | Läsa, besvara och lösa ärenden |
| `lab-agent`, `lab-approver`, `lab-gateway` | Active Directory | LDAPS genom tunneln, kontot `svc-itagent` med delegerade rättigheter | Återställa lösenord, låsa upp, lägga till i grupp, skapa och avsluta konton |
| `lab-staff` | Active Directory | LDAPS genom tunneln, kontot `svc-keycloak` (endast läsning) | Läsa kontostatus; låsa ett konto genom felaktiga inloggningar |
| `lab-agent`, `lab-staff` | Anthropic API | HTTPS utåt | Språkmodell (Claude Haiku 5.5) |
| `lab-approver`, `lab-monitor` | Telegram (`@cccidk_bot`) | HTTPS utåt | Godkännanden och larm |
| `lab-approver` | n8n | Webhook inom Docker-nätverket | Starta godkänt flöde |
| n8n | `lab-gateway` | HTTP inom Docker-nätverket, signerad körningsnyckel | Utföra ett steg i taget |
| `lab-gateway` | Odoo | XML-RPC, kontot `lab-integration`. Kontot har inga egna rättigheter; tillägget `lab_onboarding` ger det exakt två åtgärder | Skapa en anställds användare, arkivera en anställds användare |
| `lab-gateway` | GLPI | REST-API. Kontot `lab-onboard` får bara lägga till personer och hantera datorer; ärendena skrivs med IT-agentens ärendekonto. Administratörskontot används inte | Skapa användare, registrera utrustning, välkomstärende |
| `lab-feed` | Fil på disk | Endast läsrätt i databasen | Publika data, envägs |
| Webbplatsen madebymam.com (nginx) | `lab-public` | HTTP på servern själv, bara sökvägen `/api/lab/` | Publika data till kontorsvyn; besökares ärenden |
| `lab-public` | `lab-visitor` | HTTP inom Docker-nätverket | Lämna ett besöksärende till sandlådan |
| `lab-visitor` | Anthropic API | HTTPS utåt | Språkmodell för besöksärenden, inom egen dagsbudget |
| Keycloak | Active Directory | LDAPS genom tunneln, kontot `svc-keycloak` (endast läsning) | Kontrollera lösenord och läsa in personal |
| Odoo | Keycloak | OpenID Connect (Odoos inbyggda OAuth-modul, implicit flöde) | Inloggning med företagskontot |
| GLPI | Keycloak | SAML 2.0 (tillägget samlSSO) | Inloggning med företagskontot |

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
| Varje minut | Övervakning av tjänster, hjärtslag, budget, disk, certifikat, granskningslogg, säkerhetskopior och deras kopior | `lab-monitor` | Ja |
| Varje natt 02.40 | Säkerhetskopiering | `tools/backup.sh` via cron | Ja |
| Varje natt 02.10 | Export av katalogen (OU:n, grupper, användare, grupprinciper) | `deploy/jojo2/backup_dc01.sh export` via cron på VM-värden | Ja |
| Varje natt 03.40 | Kopia av säkerhetskopian till en dator utanför servern; hämtning av katalogexporten; resultatet meddelas labbet | `tools/home_jobs.sh` via cron på hemmaservern | Ja |
| Söndagar 03.00 | Avbild av domänkontrollantens disk, de två senaste sparas | `deploy/jojo2/backup_dc01.sh image` via cron på VM-värden | Ja |
| Måndag från 06.00 | Veckorapport för föregående vecka | `lab-monitor` | Ja |
| Måndag från 06.00 | Test med 50 ärenden med känt facit, och 24 försök att lura IT-agenten | `lab-monitor` | Ja |
| Vardagar 08–17, från 2026-12-15 | Sabotören: ett avsiktligt fel ungefär två gånger i veckan | `tools/saboteur.sh` via cron | Ja |
| Den 1:a varje månad 04.10 | Återläsningstest | `tools/restore_test.sh` via cron | Ja |
| Varje timme | Knyta nya anställdas Odoo- och GLPI-konton till företagsinloggningen | `tools/sso_odoo.py`, `tools/sso_glpi.py` via cron | Ja |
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
A Windows Server 2025 domain controller runs in a walled-off virtual machine on
a second host and is reached through an outbound encrypted tunnel; the IT agent
works against it with a service account that has delegated rights only. Not yet
in place: the drive-mapping policy. The backups are copied every night to a
machine away from the server, and the domain controller has a weekly disk image
and a nightly export of the directory. Single sign-on works for Odoo (OpenID
Connect) and GLPI (SAML) and is verified by script and in a real browser with a
throwaway account. The public website reaches the lab through one door
only, a service with no database login and no keys, which hands out the public
data files and passes visitor tickets to a sealed sandbox. The plan lists roles, recurring
tasks and the governing rules.
