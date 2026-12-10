# Incidentrapporter

En rapport skrivs för varje verkligt, oplanerat fel i labbet. Filnamn:
`ÅÅÅÅ-MM-DD-kort-namn.md`.

## Rapporter

| Datum | Rapport |
|---|---|
| 2026-12-09 | [Odoo-administratörens lösenord byttes av ett säkerhetsprov](2026-12-09-odoo-adminlosenord.md) |
| 2026-12-10 | [IT-agenten tappade kontakten med katalogen i tre timmar](2026-12-10-it-agenten-tappade-katalogen.md) |

Fel som hittades av testerna innan driftstart är inte incidenter. De finns i
ändringsloggen (`docs/andringslogg.md`) under "Fel som hittades innan driftstart".

## Mall

```
# Incident ÅÅÅÅ-MM-DD: kort beskrivning

## Sammanfattning
Två meningar: vad hände och hur löstes det.

## Tidslinje (svensk tid)
| Tid | Händelse |
|---|---|
| | Felet uppstod |
| | Felet upptäcktes (hur: larm, användare, slump) |
| | Felet begränsades |
| | Driften återställd |

## Påverkan
Vilka system, vilka personer, hur länge. Gick någon uppgift förlorad eller ut?

## Grundorsak
Orsaken, inte symptomet. Fråga "varför" tills svaret går att ändra.

## Åtgärd
Vad som gjordes för att återställa driften.

## Förebyggande
| Åtgärd | Test som visar att den fungerar | Klart |
|---|---|---|

## Vad som fungerade och inte
Upptäcktes felet av övervakningen? Hur lång tid tog det? Vad saknades?

## Summary in English
```
