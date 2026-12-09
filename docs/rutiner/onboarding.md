# Rutin: onboarding av ny medarbetare

Labbmiljö. Företaget och personerna är fiktiva.

## När

En chef anmäler en ny medarbetare genom ett ärende. Rutinen startar först när
IT-ansvarig har godkänt.

## Steg

| Nr | Steg | Vem | Var det syns |
|---|---|---|---|
| 1 | Chefen skriver ett ärende om den nya medarbetaren | Chef | GLPI |
| 2 | IT-agenten lämnar ärendet till IT-ansvarig med en sammanfattning | IT-agent | GLPI, Telegram |
| 3 | IT-ansvarig godkänner: knappen "Starta" i Telegram, eller `docker compose run --rm lab-approver onboard fornamn.efternamn` | IT-ansvarig | Granskningslogg: `onboarding.approve` |
| 4 | Konto skapas och läggs i avdelningens grupp. Lösenordet måste bytas vid första inloggning | n8n via gateway | `onboarding.account` |
| 5 | Användare skapas i Odoo | n8n via gateway | `onboarding.odoo` |
| 6 | En bärbar dator registreras på personen i GLPI | n8n via gateway | `onboarding.asset` |
| 7 | Ett välkomstärende skapas med det som är klart, och stängs | n8n via gateway | `onboarding.ticket` |
| 8 | Personen markeras som anställd i personalregistret | n8n via gateway | `onboarding.finish` |

Flödet finns i n8n under namnet "Madebymam onboarding" och i `n8n/onboarding.json`.

## Regler

- Inget steg körs utan ett godkännande. Godkännandet är signerat med en nyckel
  som bara två tjänster har, och gäller i 15 minuter.
- Varje steg kan köras om utan att något görs två gånger. Om flödet stannar
  halvvägs godkänner IT-ansvarig på nytt och flödet fortsätter.
- Om en arkiverad Odoo-användare med samma inloggning redan finns stoppas
  flödet. IT-ansvarig avgör om användaren ska återaktiveras.

## Kontroll efteråt

- Välkomstärendet är stängt och räknar upp konto, grupper och dator.
- Sex rader i granskningsloggen för personen, alla med resultat `ok`.

## Känd begränsning

Kontot skapas i ersättningskatalogen tills Active Directory är installerat.
Stegen och ordningen blir desamma mot AD.

## Summary in English

A manager requests a new hire by ticket; the IT agent passes it to the owner;
after the owner approves, n8n runs five steps through the lab gateway: account
and groups, Odoo user, laptop in GLPI, a closed welcome ticket, and the staff
register. Each step needs a signed approval valid for 15 minutes and is safe
to repeat.
