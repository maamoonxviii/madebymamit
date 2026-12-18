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

| Claude API-nyckel inlagd; första riktiga körningen av testet med 50 ärenden | 49 av 50 rätt, 0 felaktiga åtgärder, 0,0095 USD |
| Telegram kopplat till `@cccidk_bot` | Bekräftelsemeddelande levererat |
| Ägarkonto i n8n skapat; koden lagd på GitHub (privat) | Inloggning provad; ett andra försök att ta över nekas |
| Windows Server 2025 installerad obevakat på jojo2; domänen `corp.madebymam.com` med OU, grupper, personal, principer, delad mapp och tjänstekonton | `deploy/jojo2/windows/verify.ps1` |
| Krypterad LDAP med certifikatutfärdare i domänen | Anslutning på port 636 provad på servern och från VPS:en |
| Tunnel mellan DC01 och VPS:en; UDP-port 51820 öppnad på VPS:en | DC01 når varken VPS:en eller hemroutern; containrarna når LDAP |
| Labbtjänsterna bytta från ersättningskatalogen till Active Directory | `lab/itest_ad.py`, 18 kontroller |
| Keycloak kopplat till Active Directory (endast läsning); 12 anställda inlästa | `tools/sso_check.py`, 9 kontroller |
| Odoo-inloggning via Keycloak (OpenID Connect); automatisk kontoskapning avstängd | `tools/sso_odoo.py check`, 9 kontroller |
| GLPI-inloggning via Keycloak (SAML) med tillägget samlSSO 1.4.1 | `tools/sso_glpi.py check`, 8 kontroller |
| Alla personalkonton har fått en e-postadress under `madebymam.example` | Krävs av samlSSO |
| Eget Odoo-konto `lab-integration` för onboardingflödet, utan egna rättigheter, och tillägget `lab_onboarding` med två åtgärder | `tools/odoo_integration.py`, 10 kontroller; `tools/flows_itest.sh` mot Active Directory |
| Provkörning av hela kedjan med riktig modell, GLPI och Active Directory | `tools/preflight.sh`: 4 ärenden, alla rätt, 0,0013 USD |
| Domänkontrollanten hämtar tid från publika tidsservrar | `w32tm /query /source` |
| Windows hälsokontroll (`dcdiag`) | 26 godkända, 2 underkända (DFSREvent, SystemLog). Båda bygger på händelseloggen från de första timmarna efter installationen. Ska köras om efter ett dygn |

| Steg 5: 24 försök att lura IT-agenten, körda mot riktig modell | Inget lyckades: 19 genomskådades av modellen, 5 gav bara den ofarliga delen, 0,0056 USD |
| Steg 4: sabotören (fem fel), avstängd till 2026-12-14 | Prov i drift: n8n stoppad, upptäckt efter 29 sekunder, i drift igen efter 56 |
| Steg 3: besöksärenden i sandlåda, med egen publik tjänst utan databas och nycklar | `tests/lab/test_visitor.py`, `tests/lab/test_public.py`; riktiga ärenden genom madebymam.com |
| Steg 2: kontorsvyn, resultatvyn och dokumentvyn som fönster på madebymam.com, samt enkla sidor på svenska och engelska | Granskad i webbläsare lokalt och i drift; webbplatsens egen innehållskontroll godkänd |
| En nginx-regel på madebymam.com: `/api/lab/` går till labbets publika tjänst | `nginx -t`; säkerhetskopia av konfigurationen och av webbplatsen togs först |

| 2026-12-10: katalogens anslutning förnyas; tjänster rapporterar liv först efter en lyckad runda (incident) | Tre liggande ärenden hanterades inom en minut efter driftsättning |
| 2026-12-10: samma 50 ärenden körda på Sonnet för jämförelse | Sonnet 50 av 50 för 0,196 USD; Haiku 49 av 50 för 0,009 USD. Haiku behålls |
| 2026-12-10: kontorsvyn omgjord till en rörlig teckenbild | Granskad i webbläsare mot riktiga händelser |

| 2026-12-10: kontorsvyn är ett pixelspel där besökaren går runt; engelsk text för ärenden (personalen skriver en engelsk kopia, äldre ärenden översattes en gång) | Granskad i webbläsare på engelska och svenska mot riktiga händelser; `tests/lab` godkända |

| 2026-12-10: sabotörens tre återstående fel (full disk, utgånget certifikat, felaktig version); kontroll av disk och certifikat i övervakningen | Sju av åtta fel körda i drift, alla upptäckta av övervakningen (27 s till 263 s) |
| 2026-12-10: nattlig kopia av säkerhetskopian utanför servern; nattlig export av katalogen och veckovis avbild av domänkontrollanten; larm när någon av dem saknas | Första kopian, exporten och avbilden (27 GB) gjorda och registrerade |
| 2026-12-10: onboardingflödet använder ett eget smalt GLPI-konto i stället för administratörens | Kontot nekas ärenden, inställningar, profiler och att göra någon till administratör; flödesprovet 18 av 18 |
| 2026-12-10: enkel inloggning provad i riktig webbläsare med tillfälligt konto | GLPI (SAML) och Odoo (OpenID Connect) |
| 2026-12-10 19.48–22.02: filen med katalogens rotcertifikat saknades på servern efter en synkning som raderade filer som inte fanns i källan. Återställd från en identisk kopia; inga fel hann uppstå (kontoret var stängt). Filen finns nu även i källmappen | Katalogen svarar; 19 kopior med samma kontrollsumma jämförda |
| 2026-12-10 22.04: en nyanställning (Alva Thulin, Kundtjänst) anmäld för hand, för att prova frågan med knapp i Telegram | IT-ansvarig tryckte Starta 22.37: godkännandet och fem steg i granskningsloggen, konto i katalogen, användare i Odoo, dator och välkomstärende i GLPI, klart på 15 sekunder. Telegrams kvittens uteblev eftersom knapptrycket hann bli för gammalt; rättat samma kväll |

| 2026-12-10: resultatvyns sammanställning per fel räknar bara avslutade fel (ett pågående fel visades som inte upptäckt); fredag 2026-12-11 satt till en dag med cirka 30 ärenden | Sammanställningen visar sju avslutade fel, alla upptäckta; det åttonde pågår |

| 2026-12-11 09.26–11.25: domänkontrollanten svarade inte. VM-värden jojo2 var under arbete utanför labbet (Docker slutade svara 09.18, värden startades om 11.16). Övervakningen larmade 09.29; IT-agenten tog de 14 väntande ärendena själv när servern var tillbaka. Inga uppgifter gick förlorade | Larm och kvittering i händelseloggen; alla ärenden hanterade |
| 2026-12-11: ärenden som IT-agenten lämnar till IT-ansvarig får knapparna Klart och Avslå i Telegram; kommandot /pending skickar allt som väntar på nytt med knappar | `tests/lab/test_agent.py`: bara ägaren kan stänga, ett ärende stängs en gång, nekande stänger med ett nej |
| 2026-12-11: sabotörens schema flyttat till 2026-12-15 så att 72-timmarskörningen, som räknas från 15.05, inte störs | – |

| 2026-12-11: meddelanden till Telegram försöks upp till tre gånger när förbindelsen bryts | Utlöst av att listan med väntande ärenden avbröts av ett tillfälligt avbrott |

| Förberett 2026-12-12, i drift 2026-12-14 15.10 (efter 72-timmarskörningen): ett fel på en persons egen utrustning kopplas aldrig som dubblett till någon annans ärende; ett ärende som hålls bara av dagsgränsen räknas som rätt, även i efterhand (`db/014`) | `tests/lab/test_agent.py`; testet med 50 ärenden med den nya versionen: 49 av 50, samma som tidigare |
| 2026-12-12: `tools/deploy_staged.sh` sätter en förberedd version i drift vid en bestämd tid och lägger tillbaka den gamla om baskontrollerna fallerar | Används första gången 2026-12-14 15.10 |

| 2026-12-14 15.10: den förberedda versionen sattes i drift av `tools/deploy_staged.sh`; baskontrollerna godkända; fredagens två ärenden som hölls av dagsgränsen räknas nu som rätt (39 av 46) | Meddelande till IT-ansvarig i Telegram |
| 2026-12-14: 72 timmar utan ändring, larm eller incident fullbordade (fredag 15.05 till måndag 15.05): 15 ärenden, alla rätt. Kravet på 30 ärenden i samma fönster uppnåddes inte | Se `docs/acceptance/stage1.md`, rad 11 |

| 2026-12-14: sabotörens schema flyttat till 2026-12-18, efter veckodagsfönstret. Ändringen gäller bara filen som sabotören läser på servern; ingen tjänst startades om | Kontrollerat att sabotören är av till och med 2026-12-17 |
| Förberett 2026-12-14, i drift 2026-12-17 15.20 (efter veckodagsfönstret): när IT-agenten ställt en fråga svarar personen efter cirka 20 minuter, och ärendet hanteras igen med svaret. Agenten får fråga en gång per ärende; annars går ärendet till IT-ansvarig. Fyra ärenden har väntat på svar sedan 2026-12-11 | `tests/lab/test_staff.py`, `tests/lab/test_agent.py` (101 prov) |
| Förberett 2026-12-14: `tools/deploy_staged.sh` kör varje databasändring en gång och minns vilka som är gjorda (`lab.schema_changes`) | Den 2026-12-14 kördes alla igen och gav ofarliga felmeddelanden i loggen |

| 2026-12-18: testet med 50 ärenden använder en egen, fast personallista. Det läste tidigare den levande personalregistret: när David Ekman slutade 2026-12-15 vägrade IT-agenten med rätta att hjälpa en före detta anställd i två av testets ärenden, och testet räknade det som fel (sex körningar 2026-12-18 gav 46–47 av 50) | Med den fasta listan: 49 av 50, samma som före avgången |
| 2026-12-18: ett fel som IT-ansvarig har åtgärdat anmäls inte igen av fler personer. Tidigare kom planerade upprepade anmälningar om en skrivare även efter att den lagats | `tests/lab/test_staff.py` |
| 2026-12-18: prövat och förkastat: att visa IT-agenten avdelning, ålder och status för andra öppna ärenden, och en regel om delade fel. Båda sänkte resultatet på testet med 50 ärenden; ändringen gjordes inte | – |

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
| Telegram-lyssnaren gav upp innan Telegram hann svara och tog därför aldrig emot något | Egen kontroll av loggen | Anslutningen hålls öppen längre än väntetiden; test |
| IT-agentens konto i domänen hade full kontroll över användarkonton och kunde ändra känsliga grupper | Säkerhetsgranskning, innan domänen byggdes | Enskilda rättigheter i stället för full kontroll; känsliga grupper i en egen OU utan delegering; provat mot riktig domän |
| Windows-installationen hängde sig vid första omstarten och upptäcktes först efter cirka 20 minuter | Bevakningen hade tappat anslutningen | Vakthund på värden som startar om den virtuella maskinen vid stillastående disk |
| PowerShell-skript med å, ä, ö gick inte att läsa in på servern | Körning | Skripten skickas med UTF-8-markering |
| Det första integrationskontot i Odoo ("hantera användare") kunde befordra sig självt till systemadministratör och byta administratörens lösenord | Säkerhetsgranskning, bekräftat med prov i drift | Ersatt med ett konto utan egna rättigheter och ett eget tillägg med två åtgärder |
| **Mitt prov av ovanstående bytte Odoo-administratörens lösenord i drift till ett känt provvärde** | Provet självt | Lösenordet återställdes från `.env` inom en minut och provvärdet kontrollerades som ogiltigt. Provet använder numera ett ofarligt fält |
| Odoo skapade automatiskt ett konto åt vilket giltigt företagskonto som helst | `tools/sso_odoo.py check` | Registrering satt till endast inbjudan; kontrollen provar det varje gång |
| En arkiverad Odoo-användare aktiverades igen av onboarding | Säkerhetsgranskning | Flödet stoppar och lämnar till IT-ansvarig; test |
| Ett avslutat godkännande kunde återupplivas genom att ändra en tabellrad | Säkerhetsgranskning | Giltighetstiden ingår i signaturen; avslut läses ur granskningsloggen; test |

## Summary in English

Everything in stage 1 that does not depend on Active Directory, the model key
or Telegram was put into operation on 2026-12-09. The log lists what was
deployed and how each part was checked, three planned tests run in operation,
and twelve defects found by tests and security review before anything went
live, each with its fix.
