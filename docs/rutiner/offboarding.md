# Rutin: offboarding när en medarbetare slutar

Labbmiljö. Företaget och personerna är fiktiva.

## När

En chef anmäler att en medarbetare slutar. Rutinen startar när IT-ansvarig har
godkänt, normalt på sista arbetsdagen.

## Checklista

| Nr | Punkt | Vem | Var det syns |
|---|---|---|---|
| 1 | IT-ansvarig godkänner: knappen "Starta" i Telegram, eller `docker compose run --rm lab-approver offboard fornamn.efternamn` | IT-ansvarig | `offboarding.approve` |
| 2 | Kontot stängs av och tas bort ur alla grupper. Kontot raderas inte | n8n via gateway | `offboarding.account` |
| 3 | Användaren i Odoo arkiveras | n8n via gateway | `offboarding.odoo` |
| 4 | Utrustningen markeras som återlämnad i GLPI | n8n via gateway | `offboarding.asset` |
| 5 | Ett ärende skapas med checklistan ifylld, och stängs | n8n via gateway | `offboarding.ticket` |
| 6 | Personen markeras som avslutad i personalregistret | n8n via gateway | `offboarding.finish` |
| 7 | Chefen bekräftar att utrustningen faktiskt lämnats in | Chef | Kommentar i ärendet |

## Varför kontot stängs och inte raderas

Ett raderat konto går inte att få tillbaka, och spåren efter vad personen gjort
blir svårare att läsa. Kontot flyttas därför till OU:n `Avslutade` och raderas
efter 12 månader enligt registerförteckningen.

## Efter avslut

En person som har slutat får ingen hjälp av IT-agenten utan IT-ansvarig: varje
begäran om kontot väntar på godkännande.

## Summary in English

After the owner approves, n8n disables the account and removes its groups,
archives the Odoo user, marks equipment as returned, files a closed ticket
holding the completed checklist, and updates the staff register. Accounts are
disabled rather than deleted, and removed after twelve months.
