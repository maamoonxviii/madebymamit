# Company Lab

A small **fictional** Swedish company, "Madebymam Handel AB", that runs as a lab
environment with one person as its IT department. About twelve simulated
employees file IT tickets; an AI IT agent handles the routine ones inside a
fixed allowlist, and everything it does is logged and measured.

This is a portfolio lab. It is not a client and not a real employer. No real
people, companies or personal data are in it.


## How it is set up

- **Hosting:** containers run on the VPS. The Windows Server VM runs on a second
  machine, walled off from the network it sits in, and reaches the VPS through an
  outbound encrypted tunnel. Nothing connects in to the home network.
- **Real time:** the staff work during Swedish office hours on weekdays, about
  ten tickets a day. Outside office hours the office is closed and only real
  night jobs run. The public view will offer a labelled replay of the latest
  real working day for visitors who arrive when it is closed.
- **Spending:** hard daily and monthly caps in `config/lab.toml`.

## Status

Stage 1 is in progress. `docs/acceptance/stage1.md` lists every part, its test
and whether that test has passed. Only parts marked "Passed" exist.

## Layout

| Path | What |
|------|------|
| `config/lab.toml` | Settings: company, model names, spending caps, schedule. No secrets. |
| `.env.example` | The secrets that `.env` must hold. `.env` is never committed. |
| `compose.yaml` | The containers: PostgreSQL, Keycloak, GLPI with MariaDB, Odoo, n8n. |
| `deploy/` | Database start-up script and the Odoo image. |
| `db/001_core.sql` | Events, audit log and model spending tables, all append-only. |
| `tools/` | Secret scan, password generation, default-login hardening, base check. |
| `tests/` | Tests. |
| `docs/acceptance/` | Acceptance tests in plain words, with status. |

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
docker compose up -d postgres glpi-db
docker compose run --rm odoo odoo -d madebymam -i base,sale_management,orderkoll_core --stop-after-init --load-language=sv_SE
docker compose up -d
sh tools/harden_defaults.sh               # replace the default Odoo and GLPI logins
sh tools/check_base.sh                    # must end with exit code 0
```

## Development

```
make hooks   # once per clone: switch on the secret scan
make test    # run the tests (they need Docker)
make scan    # scan every tracked file for secrets
```
