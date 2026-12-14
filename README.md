# Company Lab

A small **fictional** Swedish company, "Madebymam Handel AB", that runs as a lab
environment with one person as its IT department. About twelve simulated
employees file IT tickets; an AI IT agent handles the routine ones inside a
fixed allowlist, and everything it does is logged and measured.

This is a portfolio lab. It is not a client and not a real employer. No real
people, companies or personal data are in it.

## How it is set up

- **Hosting:** containers run on a VPS. The Windows Server VM runs on a second
  machine, walled off from the network it sits in, and reaches the VPS through an
  outbound encrypted tunnel. Nothing connects in to the home network.
- **Real time:** the staff work during Swedish office hours on weekdays, about
  ten tickets a day. Outside office hours the office is closed and only real
  night jobs run. The public view replays the latest real working day, labelled
  as a replay, for visitors who arrive when it is closed.
- **Spending:** hard daily and monthly caps in `config/lab.toml`.

## Status

All five stages are built. Two things are still running or waiting:

- **The long run:** 72 hours without changes passed on 2026-12-14 (15 tickets,
  all correct). The 30-ticket part needs a window of weekdays; that window runs
  from 2026-12-14 15:12 to 2026-12-17 15:12.
- **The saboteur** (stage 4) switches itself on from 2026-12-15, after that run.

`docs/acceptance/stage1.md` and `docs/acceptance/stages2-5.md` list every part, its test, and
exactly what has and has not been proven. `docs/01-systemkarta-och-forvaltningsplan.md`
describes what runs, and has a section on what is not finished.

The public view is a small office game at https://madebymam.com (desktop icon "Company lab"), with a plain version at
https://madebymam.com/plain/office/. Its code is in the `amigaportfolio` repo.

## Layout

| Path | What |
|------|------|
| `config/lab.toml` | Settings: company, model names, spending caps, schedule, the agent's allowlist. No secrets. |
| `config/personas.toml`, `scenarios.toml` | The twelve fictional employees and what can happen to them. |
| `config/eval_tickets.toml` | The 50-ticket test set with known correct outcomes. |
| `.env.example` | The secrets that `.env` must hold. `.env` is never committed. |
| `compose.yaml` | The twelve containers. |
| `db/` | Database structure: append-only core tables, working tables, scorecard views, feed views. |
| `lab/` | The lab's own code: staff simulator, IT agent and its rule book, approvals, flows, monitor, feed. |
| `n8n/` | The onboarding and offboarding workflows. |
| `deploy/` | Database start-up script, Odoo image, cron schedule, and the VM host set-up for jojo2. |
| `tools/` | Scripts run on the VPS: passwords, hardening, checks, backup, restore test, live tests. |
| `tests/` | Tests that run on any machine with Docker. |
| `docs/` | Documents in Swedish with English summaries, the Windows checklist, acceptance status. |

## Where it runs

On the VPS in `/opt/company-lab`. Every service listens on `127.0.0.1` only.
To open one in a browser, tunnel through SSH from your own computer, for example:

```
ssh -L 19080:127.0.0.1:19080 -L 19081:127.0.0.1:19081 -L 19069:127.0.0.1:19069 -L 19678:127.0.0.1:19678 vps
```

| System | Address through the tunnel | Login |
|--------|---------------------------|-------|
| Keycloak | http://localhost:19080 | `lab-admin`, password `KEYCLOAK_ADMIN_PASSWORD` in `.env` |
| GLPI | http://localhost:19081 | `glpi`, password `GLPI_ADMIN_PASSWORD` in `.env` |
| Odoo | http://localhost:19069 | `admin`, password `ODOO_ADMIN_PASSWORD` in `.env` |
| n8n | http://localhost:19678 | you create the owner account at first visit |

## First start on a new machine

```
sh tools/make_env.sh                      # generate the passwords into .env
# copy the orderkoll_core module into ./addons/
mkdir -p feed && chown 10001 feed
docker compose up -d postgres glpi-db
docker compose run --rm odoo odoo -d madebymam -i base,sale_management,orderkoll_core --stop-after-init --load-language=sv_SE
docker compose up -d
sh tools/harden_defaults.sh               # replace the default Odoo and GLPI logins
sh tools/glpi_bootstrap.sh                # API for the lab only, two service accounts
docker compose run --rm -e GLPI_ADMIN_USER=glpi -e GLPI_ADMIN_PASSWORD lab-agent setup
# import and publish the two workflows in n8n/, then restart n8n
install -m 644 deploy/cron.company-lab /etc/cron.d/company-lab
sh tools/check_base.sh                    # must end with exit code 0
```

## Everyday commands (on the VPS, in /opt/company-lab)

```
sh tools/check_base.sh                             # is everything healthy and closed?
docker compose logs --tail 50 lab-agent            # what the IT agent has been doing
docker compose run --rm lab-agent eval             # run the 50-ticket test now
docker compose run --rm lab-agent eval claude-sonnet-5-5   # the same on another model
docker compose run --rm lab-agent report           # last week's report
docker compose run --rm lab-approver onboard fornamn.efternamn
sh tools/backup.sh && sh tools/restore_test.sh
sh tools/preflight.sh                              # the real pipeline once: model, GLPI, Active Directory
python3 tools/sso_check.py                         # sign-on: Keycloak against Active Directory
python3 tools/sso_odoo.py check && python3 tools/sso_glpi.py check
sh tools/flows_itest.sh                            # onboarding and offboarding end to end
```

## Development

```
make hooks   # once per clone: switch on the secret scan
make test    # every test (needs Docker)
make scan    # scan every tracked file for secrets
```
