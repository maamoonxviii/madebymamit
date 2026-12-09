# Informationsklassning och riskanalys

**Labbmiljö. Företaget och alla personer är fiktiva.** Klassningen görs ändå
som för ett verkligt litet företag, eftersom syftet är att visa arbetssättet.
Där labbets verkliga skyddsvärde skiljer sig från det fiktiva företagets står
det utskrivet.

Senast uppdaterad: 2026-12-09.

## 1. Metod

Varje informationsmängd klassas i tre avseenden på skalan 1–3:

| Nivå | Konfidentialitet | Riktighet | Tillgänglighet |
|---|---|---|---|
| 1 | Öppen information | Fel märks och rättas lätt | Kan vara borta flera dagar |
| 2 | Intern, skada om den sprids | Fel ger felaktiga beslut | Behövs inom en arbetsdag |
| 3 | Känslig, allvarlig skada om den sprids | Fel ger allvarlig skada eller går inte att upptäcka | Behövs inom en timme |

Risk bedöms som sannolikhet (1–3) gånger konsekvens (1–3). Värde 6 eller högre ska ha en åtgärd.

## 2. Informationsklassning

| Informationsmängd | System | K | R | T | Kommentar |
|---|---|---|---|---|---|
| Konton, grupper och lösenord | Active Directory (ersättningskatalog tills vidare) | 3 | 3 | 3 | Styr all åtkomst |
| Inloggningssessioner och klientkonfiguration | Keycloak | 3 | 3 | 2 | Enkel inloggning |
| Ärenden med fritext | GLPI | 2 | 2 | 2 | Kan innehålla personuppgifter i fritext |
| Inventarieregister | GLPI | 1 | 2 | 1 | Utrustning per person |
| Kunder, order, priser | Odoo | 2 | 3 | 2 | Affärskritiskt i ett verkligt företag |
| Flödesdefinitioner och körningshistorik | n8n | 2 | 3 | 2 | Kan skapa och stänga konton |
| Granskningslogg | databasen `lab` | 2 | 3 | 2 | Bevisvärde: får inte kunna ändras |
| Händelser, publik del | databasen `lab`, `feed/` | 1 | 2 | 1 | Avsedd att visas publikt |
| Händelser, privat del och facit | databasen `lab` | 2 | 2 | 1 | Facit får inte nå IT-agenten |
| Hemligheter (`.env`) | VPS | 3 | 3 | 2 | Lösenord, API-nyckel, signeringsnyckel |
| Säkerhetskopior | restic-arkiv | 3 | 3 | 2 | Innehåller allt ovan, krypterat |

**Verkligt skyddsvärde i labbet:** personerna är påhittade, så det finns inga
verkliga personuppgifter. Det som är verkligt värt att skydda är hemligheterna
i `.env` (en riktig API-nyckel kostar pengar om den läcker), VPS:en som också
kör andra webbplatser, och hemnätverket bakom den virtuella maskinen.

## 3. Riskanalys per system

S = sannolikhet, K = konsekvens, R = S × K. "Kvar" är risken efter åtgärd.

### Active Directory och Windows Server (virtuell maskin på jojo2)

| Risk | S | K | R | Åtgärd | Kvar |
|---|---|---|---|---|---|
| Den virtuella maskinen tas över och används för att nå hemnätverket | 1 | 3 | 3 | Eget nätverk; brandväggsregler på värden blockerar alla privata adresser; testas med `test_walls.sh` | Låg. Kräver ett fel i virtualiseringsprogramvaran |
| Tjänstekontot för IT-agenten missbrukas | 2 | 3 | 6 | Delegerade rättigheter på två OU, inte medlem i någon admingrupp | Låg |
| Utvärderingslicensen går ut | 3 | 1 | 3 | Påminnelse var 180:e dag i förvaltningsplanen. 180 dagar kvar 2026-12-09 | Låg |
| Domänkontrollanten går förlorad (disken på jojo2 är gammal och mekanisk) | 2 | 2 | 4 | **Ingen säkerhetskopia.** Servern kan byggas om med skript på några timmar | Medel |
| IT-agentens konto kan byta visningsnamn på anställdas konton | 2 | 1 | 2 | Rättigheten krävs för att flytta en avslutad till `Avslutade`. Inloggningsnamn kan inte ändras. **Accepterad risk**; granskning av namnbyten är inte påslagen | Låg |
| Tunneln ger VPS:en åtkomst till domänkontrollanten | 2 | 3 | 6 | Bara VPS:ens tunneladress släpps igenom; DC01 når ingenting på VPS:en (provat); tjänstekontona har smala rättigheter | Medel. Den som tar över VPS:en når LDAP på DC01 |
| Servern är byggd med skript och inte för hand | 3 | 1 | 3 | Skripten är kommenterade steg för steg; checklistan finns kvar som studiematerial | Låg |

### Keycloak

| Risk | S | K | R | Åtgärd | Kvar |
|---|---|---|---|---|---|
| Administratörskontot tas över | 1 | 3 | 3 | Slumpat lösenord, nås bara via SSH-tunnel | Låg |
| Den som tar över Keycloak kan logga in som vem som helst i Odoo och GLPI | 1 | 3 | 3 | Administrationen nås bara via SSH-tunnel; läskontot i AD kan inte ändra något | Låg |
| En avstängd anställd behåller en redan öppen session | 2 | 2 | 4 | Nya inloggningar nekas direkt (provat); offboarding arkiverar dessutom Odoo-användaren. Öppna sessioner i GLPI avslutas inte | Medel |

### GLPI

| Risk | S | K | R | Åtgärd | Kvar |
|---|---|---|---|---|---|
| Standardkonton med kända lösenord ligger kvar | 3 | 3 | 9 | Bytta och avstängda; `tools/check_base.sh` kontrollerar | Låg |
| Ärendetext försöker styra IT-agenten | 3 | 3 | 9 | Texten behandlas som uppgifter; åtgärdslistan kontrolleras i kod; testat med en modell som lyder texten | Låg |
| Tjänstekonto med för breda rättigheter | 2 | 2 | 4 | Två konton med var sin profil (Hotliner, Technician) | Låg |
| API:t nås utifrån | 1 | 2 | 2 | API-klienten tillåter bara labbets Docker-nätverk | Låg |
| Tillägget samlSSO är kod från tredje part som körs i GLPI | 2 | 3 | 6 | Hämtat från utvecklarens publicerade utgåva; ingen automatisk kontoskapning; administratörskontot kan inte nås via SAML (provat). **Ingen egen kodgranskning gjord** | Medel |

### Odoo

| Risk | S | K | R | Åtgärd | Kvar |
|---|---|---|---|---|---|
| Standardinloggningen admin/admin ligger kvar | 3 | 3 | 9 | Bytt; kontrolleras av `check_base.sh` | Låg |
| Integrationens konto kan göra mer än flödet behöver | 2 | 3 | 6 | Kontot `lab-integration` har inga egna rättigheter. Tillägget `lab_onboarding` ger det två åtgärder som själva kontrollerar anropare, inloggningsnamn och att målet inte är ett privilegierat konto. `tools/odoo_integration.py` provar varje gång att kontot inte kan befordra sig självt, ändra administratören, installera moduler eller se personal och kunder | Låg |
| En arkiverad användare aktiveras igen av misstag | 2 | 3 | 6 | Onboardingflödet vägrar och lämnar till IT-ansvarig; testat | Låg |
| XML-RPC-gränssnittet tas bort i en kommande version | 2 | 1 | 2 | Byte till JSON-2 med API-nyckel planeras | Låg |
| Odoos inbyggda OAuth-modul använder implicit flöde: åtkomstbeviset passerar webbläsarens adressfält och Odoos logg | 2 | 2 | 4 | Beviset gäller i 5 minuter. Byte till auktoriseringskod när OCA-modulen `auth_oidc` finns för Odoo 20 | Medel |
| Ett giltigt företagskonto får automatiskt ett Odoo-konto | 3 | 3 | 9 | Avstängt (endast inbjudan); provat | Låg |

### n8n

| Risk | S | K | R | Åtgärd | Kvar |
|---|---|---|---|---|---|
| Någon i nätverket anropar flödets webhook | 2 | 3 | 6 | Varje steg kräver en signerad nyckel för en godkänd körning; n8n har inga lösenord | Låg |
| Ägarkontot är inte skapat | 3 | 2 | 6 | **IT-ansvarig ska skapa kontot vid första besök.** Nås bara via SSH-tunnel | Medel tills det är gjort |
| Gratisversionen saknar enkel inloggning | 3 | 1 | 3 | Accepteras; lokalt administratörskonto | Låg |

### Labbtjänsterna och databasen `lab`

| Risk | S | K | R | Åtgärd | Kvar |
|---|---|---|---|---|---|
| IT-agenten utför en felaktig eller skadlig åtgärd | 3 | 3 | 9 | Fast åtgärdslista i kod; riskfyllt väntar på godkännande; förbjudna grupper kan aldrig godkännas | Låg |
| Granskningsloggen ändras i efterhand | 1 | 3 | 3 | Databasen vägrar ändring och radering; kedja av kontrollsummor; senaste summan sparas i säkerhetskopian | Låg |
| Modellkostnaden skenar | 2 | 2 | 4 | Dygnstak och månadstak som kontrolleras före varje anrop; testat | Låg |
| En labbtjänst förfalskar ett godkännande | 1 | 3 | 3 | Godkännanden signeras med en nyckel som bara två tjänster har; testat | Låg |
| Testkörningar hamnar i kön för godkännande | 2 | 3 | 6 | Testkörningar utesluts ur kön och kan aldrig godkännas; testat | Låg |
| Privat information kommer med i publika datafiler | 2 | 2 | 4 | Exporten loggar in med ett konto som bara kan läsa publika vyer; testat | Låg |

### Den publika vägen in (`lab-public`, `lab-visitor`, kontorsvyn på madebymam.com)

| Risk | S | K | R | Åtgärd | Kvar |
|---|---|---|---|---|---|
| Robotar eller troll fyller besöksformuläret och driver upp kostnaden | 3 | 2 | 6 | Dolt fält, minsta tid på formuläret, gräns per besök, per adress och per dygn, egen dagsbudget på 0,10 USD som räknas på verklig modellkostnad; ett ärende i taget | Låg. Högst cirka 3 USD i månaden |
| Ett besöksärende påverkar det riktiga labbet | 2 | 3 | 6 | Sandlåda: ärendelista och katalog som bara finns för det ärendet; besöksärenden kan aldrig godkännas och räknas inte i resultaten; provat | Låg |
| Den publika tjänsten tas över | 2 | 3 | 6 | Tjänsten har ingen databasinloggning, ingen modellnyckel och inga lösenord; läser publika filer skrivskyddat; inga rättigheter i containern | Låg |
| Privat information kommer ut genom den publika vägen | 2 | 3 | 6 | Bara fem namngivna filer lämnas ut; de skrivs av ett konto som bara ser publika vyer; nätverksadresser tvättas ur dokumenten; checklistan för Windows publiceras inte | Låg |
| En besökare skriver något stötande eller personuppgifter | 3 | 1 | 3 | Texten visas bara för besökaren själv och sparas inte av labbet. Den skickas dock till modellens leverantör | Låg |
| En annan webbplats skickar ärenden via en besökares webbläsare | 2 | 1 | 2 | Bara förfrågningar från samma webbplats tas emot; provat mot riktig adress | Låg |
| Publicerade dokument avslöjar hur labbet är uppbyggt | 3 | 1 | 3 | **Accepterad risk**: det är syftet med ett arbetsprov. Inga hemligheter eller adresser ingår | Låg |

### VPS och drift

| Risk | S | K | R | Åtgärd | Kvar |
|---|---|---|---|---|---|
| Labbet påverkar övriga webbplatser på samma server | 2 | 3 | 6 | Minnestak per container; inga publika portar; egna Docker-nätverk | Medel. Servern har lite ledigt minne |
| Disken går sönder och både labb och säkerhetskopia försvinner | 1 | 3 | 3 | **Ingen åtgärd ännu.** Kopia på annan plats saknas | Medel |
| En säkerhetskopia går inte att läsa tillbaka | 2 | 3 | 6 | Månatligt återläsningstest som jämför radantal och kontrollsumma; larm om det uteblir | Låg |
| Hemligheter hamnar i git | 2 | 3 | 6 | Kontroll före varje incheckning; `.env` kan inte checkas in | Låg |

## 4. Öppna åtgärder

| Nr | Åtgärd | Risk |
|---|---|---|
| 1 | Skapa ägarkontot i n8n | 6 |
| 2 | Ordna en kopia av säkerhetskopian på annan plats | 3 |
| 3 | Säkerhetskopiera domänkontrollanten, eller acceptera ombyggnad med skript | 4 |
| 7 | Eget, smalare konto i GLPI för onboardingflödet | 4 |
| 4 | Prova enkel inloggning i en riktig webbläsare med ett riktigt personalkonto | – |
| 6 | Gå igenom koden i tillägget samlSSO eller följ dess säkerhetsmeddelanden | 6 |
| 5 | Slå på granskning av namnbyten på användarkonton | 2 |
| 8 | Nämna besöksärenden i webbplatsens integritetstext; bedöma överföringen till USA | 3 |
| 9 | Bygga sabotörens tre återstående fel: full disk, utgånget certifikat, felaktig uppdatering | – |

## Summary in English

Information is classified for confidentiality, integrity and availability on a
1–3 scale, and risks are scored as likelihood times consequence, per system.
The highest risks before treatment were default logins in GLPI and Odoo, ticket
text steering the AI agent, and the agent taking a wrong action; each is
treated and tested. Four actions remain open: claim the n8n owner account,
arrange an off-site backup copy, give the Odoo integration its own account, and
install Active Directory so the stand-in directory can be retired. No real
personal data exists in the lab; the things genuinely worth protecting are the
secrets file, the shared VPS and the home network behind the virtual machine.
