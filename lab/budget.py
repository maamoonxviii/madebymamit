"""The spending caps. Checked before every model call; there is no way round it."""
from __future__ import annotations


class BudgetReached(Exception):
    """Today's or this month's cap is used up. No model call may be made."""


def cost_usd(model: str, usage: dict, pricing: dict) -> float:
    """Price of one call from its token counts and the price list in config.

    usage keys: input, output, cache_write, cache_read (tokens).
    Cache writes cost 1.25x the input price and cache reads 0.1x.
    """
    if model not in pricing:
        raise KeyError(f"no price configured for model '{model}'")
    price = pricing[model]
    per_token_in = price["input"] / 1_000_000
    per_token_out = price["output"] / 1_000_000
    return round(
        usage.get("input", 0) * per_token_in
        + usage.get("cache_write", 0) * per_token_in * 1.25
        + usage.get("cache_read", 0) * per_token_in * 0.10
        + usage.get("output", 0) * per_token_out,
        6,
    )


def check(store, cfg: dict) -> None:
    """Raise BudgetReached if either cap is used up. Records the stop once a day."""
    caps = cfg["budget"]
    today, month = store.spent_today(), store.spent_this_month()
    reached = None
    if month >= caps["monthly_cap_usd"]:
        reached = ("monthly", month, caps["monthly_cap_usd"])
    elif today >= caps["daily_cap_usd"]:
        reached = ("daily", today, caps["daily_cap_usd"])
    if not reached:
        return
    which, spent, cap = reached
    already = store.value(
        """SELECT count(*) FROM lab.events
           WHERE kind = 'budget.cap_reached'
             AND (occurred_at AT TIME ZONE 'Europe/Stockholm')::date
               = (now() AT TIME ZONE 'Europe/Stockholm')::date""")
    if not already:
        store.event("budget.cap_reached", "system",
                    public={"cap": which, "cap_usd": cap, "spent_usd": round(spent, 4)})
    raise BudgetReached(f"{which} cap of {cap} USD reached ({spent:.4f} spent)")
