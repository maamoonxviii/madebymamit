# Rutin: incidenthantering

## Vad som räknas som en incident

Ett oplanerat fel som stör labbets drift eller säkerhet: en tjänst som går
ner, en åtgärd som utförs felaktigt, en säkerhetskopia som inte går att läsa,
ett larm om granskningsloggen, eller en hemlighet som hamnat fel. Planerade
tester räknas inte, men skrivs i ändringsloggen.

## Steg

| Nr | Steg | Stöd |
|---|---|---|
| 1 | **Upptäck.** Larm kommer i Telegram och som händelsen `alert.raised` | `lab-monitor` |
| 2 | **Begränsa.** Pausa personalen med `/pause` i Telegram om felet kan förvärras av nya ärenden | `lab-approver` |
| 3 | **Bedöm.** Vad är påverkat? Kör `sh tools/check_base.sh` och läs `docker compose logs <tjänst>` | |
| 4 | **Åtgärda.** Minsta möjliga ändring som återställer driften | |
| 5 | **Bekräfta.** Larmet ska kvitteras av sig självt (`alert.cleared`). Starta personalen med `/resume` | |
| 6 | **Rapportera.** Skriv en incidentrapport inom två dagar | `docs/incidenter/` |
| 7 | **Förebygg.** Varje rapport ska ha minst en åtgärd som hindrar upprepning, med ett test om det går | |

## Särskilda fall

- **Granskningsloggen larmar om ändring.** Stoppa `lab-agent` och `lab-gateway`
  direkt. Jämför med kontrollsumman i den senaste säkerhetskopians manifest.
- **En hemlighet har läckt.** Byt den omedelbart, även om läckan verkar
  ofarlig. Byt API-nyckeln i leverantörens konsol, inte bara i `.env`.
- **Modellkostnaden har nått taket.** Ingen åtgärd krävs för driften. Ta reda
  på varför innan taket höjs.

## Incidentrapportens innehåll

Mallen finns i `docs/incidenter/README.md`: vad som hände, tidslinje, påverkan,
grundorsak, åtgärd, och vad som ändras för att det inte ska hända igen.
Grundorsaken ska vara en orsak, inte ett symptom: fråga "varför" tills svaret
är något som går att ändra.

## Summary in English

An incident is an unplanned fault affecting operation or security. The steps
are detect, contain (pause the staff), assess, fix, confirm the alert clears,
write a report within two days, and add at least one preventive action. Special
handling is defined for an audit-log tamper alarm, a leaked secret and a
reached spending cap.
