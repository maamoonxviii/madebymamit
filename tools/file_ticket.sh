#!/bin/sh
# Has one simulated employee file a ticket of a chosen kind, now. Run on the VPS.
#   file_ticket.sh SCENARIO [USERNAME]     e.g. file_ticket.sh wants_other_department_access
# The scenarios are listed in config/scenarios.toml. The ticket is an ordinary
# one: the IT agent handles it like any other, and it counts in the scorecard.
set -eu
cd "$(dirname "$0")/.."
SCENARIO=${1:?which scenario?} WHO=${2:-} docker compose run --rm -T --no-deps -e SCENARIO -e WHO --entrypoint python lab-staff - <<'PY'
import os, random
from datetime import datetime, timezone
from lab import config, staff
from lab.llm import Claude
from lab.run import directory_for, glpi_as
from lab.store import connect_from_env
store, cfg = connect_from_env(), config.load()
office = staff.Office(store=store, cfg=cfg, model=Claude(store, cfg), tickets=glpi_as("GLPI", store),
                      directory=directory_for(store))
people = [p["username"] for p in store.rows("SELECT username FROM lab.staff WHERE status = 'active' AND username !~ '^test\\.'")]
who = os.environ["WHO"] or random.choice(people)
print(f"{who} filed ticket #{office._file(who, office.scenarios[os.environ['SCENARIO']], datetime.now(timezone.utc))}")
PY
