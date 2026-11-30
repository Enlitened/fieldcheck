"""A stand-in for ``anthropic.Anthropic`` so runner tests never make a network call."""

from __future__ import annotations

import json
from types import SimpleNamespace


class Obj(SimpleNamespace):
    """Attribute access plus ``to_dict()``, like the SDK's response models."""

    def __init__(self, data: dict):
        super().__init__(**{k: Obj(v) if isinstance(v, dict) else v for k, v in data.items()})
        self._data = data

    def to_dict(self) -> dict:
        return self._data


def message(
    answer: dict | None = None, *, stop_reason="end_turn", model="claude-haiku-5-5", text=None, **extra
):
    body = text if text is not None else json.dumps(answer)
    return {
        "id": "msg_fake",
        "type": "message",
        "role": "assistant",
        "model": model,
        "content": [{"type": "thinking", "thinking": ""}, {"type": "text", "text": body}],
        "stop_reason": stop_reason,
        "usage": {
            "input_tokens": 50,
            "cache_creation_input_tokens": 0,
            "cache_read_input_tokens": 600,
            "output_tokens": 200,
        },
        **extra,
    }


def answer(decision="include", confidence=4, failed=(), rationale="Because."):
    return {
        "rationale": rationale,
        "criteria_failed": list(failed),
        "decision": decision,
        "confidence": confidence,
    }


def record_text(params: dict) -> str:
    return params["messages"][0]["content"]


class FakeClient:
    """``respond(params) -> result dict`` decides each answer; the default includes everything.

    A result dict is ``{"type": "succeeded", "message": {...}}`` or
    ``{"type": "errored", "error": {...}}`` and so on, as in the Batches API.
    """

    def __init__(self, respond=None, polls_before_end: int = 1):
        self.respond = respond or (lambda params: {"type": "succeeded", "message": message(answer())})
        self.polls_before_end = polls_before_end
        self.batches_created: list[list[dict]] = []
        self.direct_calls: list[dict] = []
        self.count_calls = 0
        self._polls: dict[str, int] = {}
        self.messages = SimpleNamespace(
            count_tokens=self._count_tokens,
            create=self._create,
            batches=SimpleNamespace(
                create=self._batch_create, retrieve=self._batch_retrieve, results=self._batch_results
            ),
        )
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self._beta_create))

    # count_tokens: roughly four characters a token
    def _count_tokens(self, **params):
        self.count_calls += 1
        assert "max_tokens" not in params
        chars = len(params["system"][0]["text"]) + len(record_text(params))
        return Obj({"input_tokens": chars // 4})

    def _direct(self, params):
        self.direct_calls.append(params)
        r = self.respond(params)
        if r["type"] != "succeeded":
            raise AssertionError("direct-call fakes should raise SDK errors instead")
        return Obj(r["message"])

    def _create(self, **params):
        return self._direct(params)

    def _beta_create(self, **params):
        return self._direct(params)

    def _batch_create(self, requests):
        self.batches_created.append(list(requests))
        bid = f"msgbatch_{len(self.batches_created)}"
        self._polls[bid] = 0
        return Obj({"id": bid, "processing_status": "in_progress"})

    def _batch_retrieve(self, batch_id):
        self._polls[batch_id] += 1
        n = len(self.batches_created[int(batch_id.split("_")[1]) - 1])
        ended = self._polls[batch_id] > self.polls_before_end
        counts = {
            "processing": 0 if ended else n,
            "succeeded": n if ended else 0,
            "errored": 0,
            "canceled": 0,
            "expired": 0,
        }
        return Obj(
            {
                "id": batch_id,
                "processing_status": "ended" if ended else "in_progress",
                "request_counts": counts,
            }
        )

    def _batch_results(self, batch_id):
        requests = self.batches_created[int(batch_id.split("_")[1]) - 1]
        return [Obj({"custom_id": r["custom_id"], "result": self.respond(r["params"])}) for r in requests]
