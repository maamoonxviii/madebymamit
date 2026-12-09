# Incident 2026-12-09: Odoo-administratörens lösenord byttes av ett säkerhetsprov

Labbmiljö. Företaget är fiktivt; felet och åtgärden är verkliga.

## Sammanfattning

Ett prov som skulle visa om integrationskontot i Odoo hade för breda
rättigheter lyckades byta administratörens lösenord till ett känt provvärde.
Lösenordet återställdes från serverns hemlighetsfil inom en minut.

## Tidslinje (svensk tid)

| Tid | Händelse |
|---|---|
| ca 23.20 | Kontot `lab-integration` skapas med Odoo-gruppen "Access Rights" för att kunna skapa och arkivera användare |
| ca 23.30 | Automatisk säkerhetsgranskning påpekar att gruppen kan vara för bred |
| ca 23.35 | Ett prov körs i drift: kontot lyckas göra sig självt till systemadministratör och byta administratörens lösenord. Provet skrev ett riktigt lösenord i stället för att bara kontrollera behörigheten |
| ca 23.36 | Upptäckt direkt i provets utskrift. Befordran återställs av provet självt |
| ca 23.37 | Administratörens lösenord återställs med `tools/harden_defaults.sh`. Inloggning med rätt lösenord fungerar, provvärdet nekas |

## Påverkan

Odoo-administratören hade ett känt, svagt lösenord i ungefär en minut. Odoo nås
bara från VPS:en själv och genom SSH-tunnel, så ingen utomstående kunde nå
inloggningen. Inga uppgifter ändrades eller lämnade systemet.

## Grundorsak

Två orsaker:

1. **Odoo-gruppen "Access Rights" ger mer än namnet antyder.** Den som får
   hantera användare får också ändra deras grupper och lösenord, även
   administratörens. Jag valde gruppen utan att prova vad den tillåter.
2. **Provet var skrivet så att ett lyckat försök gjorde skada.** Det bytte ett
   lösenord för att se om det gick, i stället för att röra ett ofarligt fält.

## Åtgärd

Lösenordet återställdes. Kontot fick sina rättigheter borttagna.

## Förebyggande

| Åtgärd | Test som visar att den fungerar | Klart |
|---|---|---|
| Kontot har inga egna rättigheter; tillägget `lab_onboarding` ger två åtgärder som själva kontrollerar anropare och mål | `tools/odoo_integration.py`: kan inte befordra sig, ändra administratören, installera moduler eller se personal och kunder | Ja |
| Prov av behörigheter använder ofarliga fält och har en återställning om försöket lyckas | Samma skript | Ja |
| Nya konton med "hantera"-rättigheter provas mot vad de faktiskt kan göra innan de tas i bruk | Rutinen för ändringshantering | Ja, tillagt nedan |

## Vad som fungerade och inte

Den automatiska granskningen fångade felet inom tio minuter. Det som inte
fungerade var mitt prov: det bekräftade felet genom att utnyttja det i drift.

## Summary in English

A probe meant to show whether the Odoo integration login was over-privileged
succeeded in changing the Odoo administrator's password to a known test value.
The password was restored from the server's secrets file within a minute and
the test value confirmed dead. Root causes: Odoo's "Access Rights" group allows
changing any user's groups and password, and the probe was written so that a
successful attempt caused damage. The login now has no rights of its own and a
small add-on gives it exactly two guarded operations; probes use harmless fields.
