"""Every model call in the lab goes through here.

One place checks the spending caps before the call, records tokens and cost
after it, and turns the reply into checked JSON.
"""
from __future__ import annotations

import json

from . import budget


class ModelProblem(Exception):
    """The model could not give a usable answer (refused, cut off, or unreachable)."""


class Claude:
    def __init__(self, store, cfg: dict, client=None):
        self.store, self.cfg = store, cfg
        if client is None:
            import anthropic
            client = anthropic.Anthropic()  # reads ANTHROPIC_API_KEY from the environment
        self.client = client

    def ask_json(self, *, caller: str, purpose: str, model: str, system: str, user: str,
                 schema: dict, max_tokens: int = 4000) -> tuple[dict, dict]:
        """Ask for an answer that fits `schema`. Returns (answer, usage with cost).

        Raises BudgetReached before spending anything if a cap is used up.
        """
        import anthropic

        budget.check(self.store, self.cfg)
        try:
            response = self.client.messages.create(
                model=model,
                max_tokens=max_tokens,
                # The instructions are the same on every call, so let them be cached.
                system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
                messages=[{"role": "user", "content": user}],
                output_config={"effort": "low", "format": {"type": "json_schema", "schema": schema}},
            )
        except anthropic.RateLimitError as error:
            raise ModelProblem("rate limited") from error
        except anthropic.APIStatusError as error:
            raise ModelProblem(f"API error {error.status_code}") from error
        except anthropic.APIConnectionError as error:
            raise ModelProblem("could not reach the API") from error

        used = response.usage
        usage = {
            "input": used.input_tokens or 0,
            "output": used.output_tokens or 0,
            "cache_write": getattr(used, "cache_creation_input_tokens", 0) or 0,
            "cache_read": getattr(used, "cache_read_input_tokens", 0) or 0,
        }
        return self._finish(caller, purpose, model, usage, response.stop_reason,
                            next((b.text for b in response.content if b.type == "text"), ""))

    def _finish(self, caller, purpose, model, usage, stop_reason, text) -> tuple[dict, dict]:
        usage["cost_usd"] = budget.cost_usd(model, usage, self.cfg["pricing"])
        usage["model"] = model
        tokens_in = usage["input"] + usage["cache_write"] + usage["cache_read"]
        # The call is paid for whatever the answer looks like, so record it first.
        self.store.model_call(caller, purpose, model, tokens_in, usage["output"], usage["cost_usd"])
        if stop_reason == "refusal":
            raise ModelProblem("the model declined to answer")
        if stop_reason == "max_tokens":
            raise ModelProblem("the answer was cut off")
        try:
            return json.loads(text), usage
        except json.JSONDecodeError as error:
            raise ModelProblem("the answer was not valid JSON") from error


class ScriptedModel(Claude):
    """Stand-in for tests: answers from a function instead of the API, at a set price.

    It still goes through the same cap check and the same cost recording.
    """

    def __init__(self, store, cfg: dict, answer, tokens=(1500, 300)):
        self.store, self.cfg, self.answer, self.tokens = store, cfg, answer, tokens
        self.calls = []

    def ask_json(self, *, caller, purpose, model, system, user, schema, max_tokens=4000):
        budget.check(self.store, self.cfg)
        self.calls.append({"caller": caller, "purpose": purpose, "model": model,
                           "system": system, "user": user})
        answer = self.answer(purpose=purpose, system=system, user=user)
        usage = {"input": self.tokens[0], "output": self.tokens[1], "cache_write": 0, "cache_read": 0}
        if isinstance(answer, ModelProblem):
            self._record_only(caller, purpose, model, usage)
            raise answer
        return self._finish(caller, purpose, model, usage, "end_turn", json.dumps(answer))

    def _record_only(self, caller, purpose, model, usage):
        cost = budget.cost_usd(model, usage, self.cfg["pricing"])
        self.store.model_call(caller, purpose, model, usage["input"], usage["output"], cost)
