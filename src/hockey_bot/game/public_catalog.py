"""Load owner-created cards. League is an internal compatibility field only."""

from hockey_bot.game import economy
from hockey_bot.sim.types import SLOTS, STAT_KEYS




def validate(catalog):
    if not isinstance(catalog, dict):
        raise ValueError("Catalog must be a JSON object")

    cards = catalog.get("cards")

    if not isinstance(cards, list):
        raise ValueError("Catalog must contain a 'cards' list")

    seen_ids = set()
    errors = []

    valid_positions = {"C", "LW", "RW", "LD", "RD", "G"}

    for i, card in enumerate(cards, start=1):
        if not isinstance(card, dict):
            errors.append(f"Card {i}: expected an object")
            continue

        card_id = card.get("id")
        position = card.get("position")

        if not card_id:
            errors.append(f"Card {i}: missing ID")
        elif card_id in seen_ids:
            errors.append(f"Card {i}: duplicate ID {card_id!r}")
        else:
            seen_ids.add(card_id)

        if position not in valid_positions:
            errors.append(
                f"Card {i}: invalid position {position!r}"
            )

    if errors:
        raise ValueError(
            "Catalog validation failed:\n" + "\n".join(errors)
        )

    return catalog




def ready(catalog: dict) -> bool:
    eligible = {
        row["position"]
        for row in catalog["cards"]
        if row["collection"] == "default" and row["base_ovr"] <= economy.STARTER_MAX_OVR
    }
    return set(SLOTS) <= eligible
