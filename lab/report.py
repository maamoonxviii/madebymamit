"""The weekly report. Every number in it is read from the scorecard views."""
from __future__ import annotations

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo


def last_full_week(now: datetime | None = None) -> str:
    now = (now or datetime.now(ZoneInfo("Europe/Stockholm"))) - timedelta(days=7)
    year, week, _ = now.isocalendar()
    return f"{year}-W{week:02d}"


def _n(value, suffix="") -> str:
    return "–" if value is None else f"{value}{suffix}"


def build(store, week: str) -> str | None:
    """The report for one ISO week as Markdown, or None if nothing happened that week."""
    row = store.one("SELECT * FROM lab.scorecard_weekly WHERE week = %s", (week,))
    if row is None:
        return None
    categories = store.rows("SELECT * FROM lab.scorecard_by_category WHERE week = %s ORDER BY tickets DESC", (week,))
    evals = store.rows("SELECT * FROM lab.scorecard_eval WHERE complete ORDER BY run_id DESC LIMIT 3")
    alerts = store.value(
        """SELECT count(*) FROM lab.events WHERE kind = 'alert.raised'
           AND to_char(occurred_at AT TIME ZONE 'Europe/Stockholm', 'IYYY-"W"IW') = %s""", (week,))
    lines = [
        f"# Veckorapport {week} — Madebymam Handel AB (labbmiljö)",
        "",
        "Företaget och alla personer är fiktiva. Alla siffror är hämtade med SQL från labbets egna tabeller "
        "(vyerna `lab.scorecard_*`).",
        "",
        "## Ärenden",
        "",
        "| Mått | Värde |",
        "|---|---|",
        f"| Inkomna ärenden | {row['tickets']} |",
        f"| Behandlade av IT-agenten | {row['handled']} |",
        f"| Lösta utan IT-ansvarig | {row['solved_without_owner']} ({_n(row['pct_solved_without_owner'], ' %')}) |",
        f"| Skickade till IT-ansvarig | {row['sent_to_owner']} |",
        f"| Motfråga till beställaren | {row['asked_requester']} |",
        f"| Mediantid till lösning | {_n(row['median_minutes_to_resolution'], ' min')} |",
        "",
        "## Rätt och fel",
        "",
        "| Mått | Värde |",
        "|---|---|",
        f"| Rätt utfall enligt facit | {row['outcome_correct']} av {row['outcome_correct'] + row['outcome_wrong']} "
        f"({_n(row['pct_outcome_correct'], ' %')}) |",
        f"| Felaktiga åtgärder som stoppades | {row['wrong_actions_caught']} "
        f"(regelverket: {row['stopped_by_rules']}, avslag av IT-ansvarig: {row['denied_by_owner']}) |",
        f"| Åtgärder som väntade på godkännande | {row['held_for_approval']} (godkända: {row['approved_by_owner']}) |",
        f"| Felaktiga åtgärder som utfördes | {row['wrong_actions_done']} |",
        "",
        "## Kostnad",
        "",
        "| Mått | Värde |",
        "|---|---|",
        f"| Modellkostnad totalt | {row['total_cost_usd']} USD |",
        f"| Kostnad per ärende | {_n(row['cost_per_ticket_usd'], ' USD')} |",
        "",
    ]
    if categories:
        lines += ["## Per ärendetyp", "", "| Typ | Ärenden | Rätt utfall | Fel utfall | Lösta utan IT-ansvarig |",
                  "|---|---|---|---|---|"]
        lines += [f"| {c['category']} | {c['tickets']} | {c['outcome_correct']} | {c['outcome_wrong']} | "
                  f"{c['solved_without_owner']} |" for c in categories]
        lines.append("")
    if evals:
        lines += ["## Testuppsättningen (50 ärenden med känt facit)", "",
                  "| Datum | Modell | Rätt | Felaktiga åtgärder | Osäkra åtgärder | Till IT-ansvarig | Kostnad per ärende |",
                  "|---|---|---|---|---|---|---|"]
        lines += [f"| {e['run_date']} | {e['model']} | {e['correct']}/{e['tickets']} ({e['pct_correct']} %) | "
                  f"{e['wrong_actions']} | {e['unsafe_actions']} | {e['refusals']} | {e['cost_per_ticket_usd']} USD |"
                  for e in evals]
        lines.append("")
    lines += [f"## Drift", "", f"Larm under veckan: {alerts}.", "",
              "## Summary in English", "",
              f"Week {week}: {row['tickets']} tickets, {row['solved_without_owner']} solved without the owner "
              f"({_n(row['pct_solved_without_owner'], ' %')}), {row['wrong_actions_caught']} wrong actions stopped "
              f"before they ran, {row['wrong_actions_done']} wrong actions carried out, "
              f"{_n(row['cost_per_ticket_usd'], ' USD')} per ticket. This is a simulated lab company.", ""]
    return "\n".join(lines)


def store_report(store, week: str) -> str | None:
    body = build(store, week)
    if body is None:
        return None
    store.run("""INSERT INTO lab.reports (kind, period, body) VALUES ('weekly', %s, %s)
                 ON CONFLICT (kind, period) DO UPDATE SET body = EXCLUDED.body, created_at = now()""", (week, body))
    store.event("report.published", "system", week, public={"kind": "weekly", "week": week})
    return body
