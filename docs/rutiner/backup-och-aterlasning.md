# Rutin: säkerhetskopiering och återläsning

## Vad som kopieras

| Vad | Hur |
|---|---|
| Databaserna `lab`, `keycloak`, `n8n`, `madebymam` (Odoo) | `pg_dump` i eget format |
| GLPI:s databas | `mariadb-dump` |
| Filer i GLPI, Odoo och n8n | Docker-volymerna |
| Konfiguration | `config/` och `compose.yaml` |
| Manifest | Radantal för labbets tabeller och granskningsloggens senaste kontrollsumma |

Filen `.env` med hemligheter ingår **inte**. Den ska finnas i ägarens lösenordshanterare.

## När och var

- Varje natt kl. 02.40, `tools/backup.sh` via `/etc/cron.d/company-lab`.
- Krypterat restic-arkiv i `/opt/backups/company-lab-restic` på VPS:en.
- Sparas: 7 dagliga, 4 veckovisa och 6 månatliga kopior.
- Logg: `/var/log/company-lab-backup.log`.

**Känd brist:** arkivet ligger på samma disk som labbet. En kopia på annan plats saknas.

## Återläsningstest

Den 1:a varje månad kl. 04.10 kör `tools/restore_test.sh`:

1. Den senaste kopian läses ut till en tillfällig mapp.
2. Labbets databas läses in i en tillfällig databas, aldrig över den riktiga.
3. Radantalen jämförs med manifestet.
4. Granskningsloggens kedja kontrolleras och ska sluta på samma kontrollsumma som i manifestet.
5. GLPI:s databas läses in i en tillfällig databas och antalet användare och ärenden jämförs.
6. Resultatet skrivs i `lab.restore_tests` och som en händelse.

Bara säkerhetskopieringen och återläsningstestet kan skriva i tabellerna
`lab.backups` och `lab.restore_tests`. Labbets egna tjänster kan bara läsa dem.

Kontroll av själva testet: `SELFTEST=1 sh tools/restore_test.sh` tar bort en
rad ur den återlästa kopian. Testet ska då misslyckas.

## Larm

Övervakningen larmar om den senaste kopian är äldre än 26 timmar, om det
senaste återläsningstestet misslyckades eller om det är äldre än 35 dagar.

## Återställning på riktigt

1. Stoppa tjänsterna: `docker compose stop`.
2. Läs ut kopian: `restic restore <id> --target /tmp/aterlasning`.
3. Läs in varje databas med `pg_restore --clean` respektive `mariadb`.
4. Kopiera tillbaka volymernas filer.
5. Starta: `docker compose up -d`, och kör `tools/check_base.sh`.
6. Skriv en incidentrapport.

Steg 3–5 är **inte övade** mot de riktiga databaserna. Det månatliga testet
visar att kopian går att läsa och är hel, inte att en full återställning har genomförts.

## Genomförda tester

| Datum | Kopia | Resultat |
|---|---|---|
| 2026-12-09 | 071658c8 | Godkänt. Självtestet (med borttagen rad) misslyckades som det ska |

## Summary in English

A nightly encrypted restic backup covers all databases, uploaded files,
configuration and a manifest of row counts plus the newest audit-log hash. A
monthly test restores the newest backup into scratch databases and compares it
with the manifest; only these jobs can write the result tables. Known gaps:
the repository is on the same disk as the lab, and a full restore over the
real databases has not been rehearsed.
