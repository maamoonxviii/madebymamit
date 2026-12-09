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
| `config/lab.toml` | Settings: company, model names, daily cap, sessions. No secrets. |
| `.env.example` | The secrets that `.env` must hold. `.env` is never committed. |
| `db/001_core.sql` | Events, audit log and model spending tables, all append-only. |
| `tools/secret_scan.py` | Pre-commit secret scan. |
| `tests/` | Tests. |
| `docs/acceptance/` | Acceptance tests in plain words. |

## Use

```
make hooks   # once per clone: switch on the secret scan
make test    # run the tests (the database tests need Docker)
make scan    # scan every tracked file for secrets
```
