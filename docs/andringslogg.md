# Ändringslogg

Nyast överst. Labbmiljö; företaget är fiktivt.

## 2026-12-09

### Driftsatt

| Ändring | Kontrollerat med |
|---|---|
| Projektet startat: kontroll av hemligheter före incheckning | `tests/test_secret_scan.py` |
| Tabeller för händelser, granskningslogg och modellkostnad, som inte kan ändras eller raderas | `tests/test_db_append_only.py` |
| Keycloak, GLPI, Odoo 20 med Orderkoll, n8n och databaser på VPS:en. Inga publika portar. Standardinloggningar bytta | `tools/check_base.sh` |
| Virtualiseringsvärd på jojo2 med avskärmat nätverk för Windows-servern | `deploy/jojo2/test_walls.sh` |
| IT-agentens regelverk, IT-agenten, godkännandekö, Telegram-koppling | `tests/test_policy.py`, `tests/lab/test_agent.py` |
| Simulerad personal: 12 personer, 15 scenarier, kontorstider, personalomsättning | `tests/lab/test_staff.py` |
| Koppling till GLPI med två tjänstekonton | `tools/itest.sh` på servern |
| Testuppsättning med 50 ärenden, resultatvyer i SQL, veckorapport | `tests/lab/test_measure.py` |
| Övervakning med larm | Planerat test, se nedan |
| Publika datafiler med ett databaskonto som bara kan läsa | `tests/lab/test_feed.py` |
| Säkerhetskopiering varje natt, återläsningstest varje månad | Körda på servern, se rutinen |
| Onboarding och offboarding i n8n med signerade godkännanden | `tests/lab/test_flows.py`, `tools/flows_itest.sh` på servern |

### Planerade tester i drift

| Tid | Test | Resultat |
|---|---|---|
| 15.52–15.54 | GLPI stoppades avsiktligt för att prova övervakningen | Larm efter 50 sekunder, kvitterat 60 sekunder efter omstart. Telegram var inte kopplat, så larmet syns bara som händelse |
| 15.50 | Säkerhetskopiering och återläsningstest | Godkänt. Självtestet med borttagen rad misslyckades som det ska |
| | Onboarding och offboarding av en påhittad testperson genom riktiga n8n, Odoo och GLPI, mot en tillfällig databas | 17 av 17 kontroller godkända. Allt som skapades togs bort |

### Fel som hittades innan driftstart

| Fel | Hittat av | Åtgärd |
|---|---|---|
| Rader i granskningsloggen kunde få nummer i annan ordning än kedjan vid samtidiga skrivningar | Säkerhetsgranskning | Numret tilldelas under samma lås som kedjan; test med 12 samtidiga skrivare |
| Odoos standardinloggning admin/admin fungerade efter installation | `check_base.sh` | Lösenordet byts av `harden_defaults.sh` |
| Kontrollen av GLPI:s standardkonton godkände utan att kontrollera något | Granskning av egen kontroll | Kontrollen läser nu kontona i databasen |
| Lösenord skickades som kommandoargument | Säkerhetsgranskning | Skickas som miljövariabler |
| Brandväggsregeln som stänger ute Windows-servern från VPS:en låg efter tillåtande regler | Säkerhetsgranskning | Regeln läggs först. Skriptet är inte kört ännu |
| En förbjuden grupp kunde godkännas om den skrevs med extra mellanslag | Säkerhetsgranskning | En gemensam kontroll för regelverk och godkännande; test |
| GLPI:s tjänstekonton fick profilen Self-Service i stället för rätt profil | `itest.sh` | Profilen sätts med nummer och kontrolleras |
| Testkörningar kunde lämna åtgärder i kön för godkännande | Säkerhetsgranskning | Testkörningar utesluts och kan aldrig godkännas; test |
| En labbtjänst kunde förfalska "säkerhetskopian är färsk" | Säkerhetsgranskning | Egna tabeller som bara kopieringsjobben kan skriva; test |
| En labbtjänst kunde förfalska ett godkännande av onboarding | Säkerhetsgranskning | Godkännanden signeras med en nyckel som bara två tjänster har; test |
| En arkiverad Odoo-användare aktiverades igen av onboarding | Säkerhetsgranskning | Flödet stoppar och lämnar till IT-ansvarig; test |
| Ett avslutat godkännande kunde återupplivas genom att ändra en tabellrad | Säkerhetsgranskning | Giltighetstiden ingår i signaturen; avslut läses ur granskningsloggen; test |

## Summary in English

Everything in stage 1 that does not depend on Active Directory, the model key
or Telegram was put into operation on 2026-12-09. The log lists what was
deployed and how each part was checked, three planned tests run in operation,
and twelve defects found by tests and security review before anything went
live, each with its fix.
