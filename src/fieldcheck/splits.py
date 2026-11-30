"""Deterministic stratified dev/test split.

Prompts and criteria wording may only be tuned on ``dev``. ``test`` is scored
once, with the prompt frozen, so the headline numbers are not overfitted.
"""

from __future__ import annotations

import hashlib
from collections.abc import Sequence

from fieldcheck.items import Item


def _rank(item_id: str, seed: str) -> str:
    return hashlib.sha256(f"{seed}:{item_id}".encode()).hexdigest()


def stratified_split(
    items: Sequence[Item], dev_fraction: float = 0.3, seed: str = "fieldcheck"
) -> tuple[list[Item], list[Item]]:
    """Split each label group separately so dev and test keep the same
    inclusion rate. Membership depends only on (seed, id), so adding rows to
    the CSV does not reshuffle existing items between dev and test."""
    if not 0 < dev_fraction < 1:
        raise ValueError("dev_fraction must be between 0 and 1")
    dev: list[Item] = []
    test: list[Item] = []
    for label in sorted({i.label for i in items}):
        group = sorted((i for i in items if i.label == label), key=lambda i: _rank(i.id, seed))
        cut = round(len(group) * dev_fraction)
        dev.extend(group[:cut])
        test.extend(group[cut:])
    order = {i.id: n for n, i in enumerate(items)}
    dev.sort(key=lambda i: order[i.id])
    test.sort(key=lambda i: order[i.id])
    return dev, test
