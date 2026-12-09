# Rutin: ändringshantering

## Princip

Varje ändring ska kunna förklaras, kontrolleras och backas. Ändringar görs i
små steg, och varje steg har ett godkännandetest som skrivs innan steget byggs
(`docs/acceptance/stage1.md`).

## Steg

| Nr | Steg |
|---|---|
| 1 | Beskriv ändringen och varför den behövs |
| 2 | Skriv eller uppdatera godkännandetestet i klartext |
| 3 | Gör ändringen i git, i små incheckningar. Kontrollen av hemligheter körs före varje incheckning |
| 4 | Kör testerna: `make test` och `sh tests/run_lab_tests.sh` |
| 5 | Kopiera till VPS:en och starta om berörda tjänster |
| 6 | Kör kontrollerna på servern: `sh tools/check_base.sh`, och vid behov `sh tools/itest.sh` och `sh tools/flows_itest.sh` |
| 7 | Uppdatera systemkartan om något system, konto eller flöde ändrats |
| 8 | Skriv en rad i `docs/andringslogg.md` |

## Ändringar som kräver extra försiktighet

| Ändring | Extra krav |
|---|---|
| IT-agentens åtgärdslista eller regler (`lab/policy.py`, `[it_agent]` i `config/lab.toml`) | Testerna i `tests/test_policy.py` ska utökas först. Kör testet med 50 ärenden efteråt |
| Modellbyte | Kör testet med 50 ärenden på båda modellerna och jämför per ärendetyp |
| Kostnadstak | Motivera i ändringsloggen |
| Databasens struktur | Ny numrerad fil i `db/`. Ta en säkerhetskopia först |
| Brandväggsregler på jojo2 | Kör `test_walls.sh` före och efter |
| Uppdatering av containeravbilder | En i taget. Ta en säkerhetskopia först. Kontrollera hälsokontrollen efteråt |
| Nytt konto eller ny grupp med rätt att "hantera" något | Prova vad kontot faktiskt kan göra innan det tas i bruk. Provet får bara röra ofarliga fält och ska kunna återställa sig självt |

## Att backa en ändring

Kod backas med `git revert` och ny kopiering till servern. Data backas från
säkerhetskopian enligt `backup-och-aterlasning.md`. Granskningsloggen kan inte
backas: det är avsikten.

## Summary in English

Changes are made in small steps, each with an acceptance test written first.
The routine is: describe, write the test, commit, run tests, deploy, run the
server checks, update the system map, and log the change. Changes to the
agent's rules, the model, spending caps, database structure, firewall rules
and container images have extra requirements.
