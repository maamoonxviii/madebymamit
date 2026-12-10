# Incident 2026-12-10: IT-agenten tappade kontakten med katalogen

**Sammanfattning:** IT-agenten hanterade inga ärenden mellan 09.53 och 12.53.
Tre ärenden (#66, #67, #68) blev liggande i tre timmar. Övervakningen larmade inte.

## Vad hände

| Tid | Händelse |
|---|---|
| 08.16 | Agenten hanterar dagens första ärende (#65) som vanligt |
| 09.53 | Agentens vilande anslutning till katalogen (AD, via tunneln) har brutits. Varje runda misslyckas med "Broken pipe" |
| 09.52–12.23 | Tre ärenden skrivs och blir liggande |
| 12.50 | Felet upptäcks av en människa som tittar i kontorsvyn, inte av övervakningen |
| 12.53 | Rättningen är i drift. Agenten hanterar de tre ärendena inom en minut |

## Grundorsak

1. Agenten höll en enda anslutning till katalogen öppen och litade på att den
   levde. En vilande anslutning bryts av servern eller tunneln utan att
   klienten märker det, och koden öppnade ingen ny.
2. Tjänsten rapporterade "jag lever" **före** varje runda, även när rundan
   sedan misslyckades. Övervakningen såg därför en frisk tjänst.

## Rättning

- En anslutning som vilat mer än 20 sekunder ersätts med en ny (`lab/ad.py`).
- "Jag lever" rapporteras bara efter en runda som lyckats (`lab/run.py`), så
  en tjänst som misslyckas varje runda larmar inom några minuter.

## Lärdom

Testerna körde alltid direkt efter start, då anslutningen var färsk. Felet
kunde bara synas i en lång körning, vilket är skälet till att steg 1 kräver
72 timmar obevakad drift. Körningens klocka startades om, och efter kvällens ändringar
räknas den från 2026-12-10 22.05.

## Summary in English

The IT agent handled no tickets for three hours because its idle connection to
the directory had dropped and was never reopened, and monitoring missed it
because the service reported itself alive before each failing round. Both are
fixed. The 72-hour unattended run is counted from 22:05 on 2026-12-10, after the last change that day.
