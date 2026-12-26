
"""Load owner-created cards. League is an internal compatibility field only."""

from hockey_bot.game import economy
from hockey_bot.sim.types import SLOTS, STAT_KEYS


def validate(catalog: dict) -> dict:
    if not isinstance(catalog, dict) or not isinstance(catalog.get("cards"), list):
        raise ValueError("Expected cards array in data/catalog.json")

    seen = set()
    result = []

    for i, card in enumerate(catalog["cards"], 1):
        row = dict(card)

        for key in ("id", "first_name", "last_name", "position", "club"):
            val = row.get(key)
            if not isinstance(val, str) or not val.strip() or len(val) > 64:
                raise ValueError(f"Card {i}: invalid {key}")

        if row["id"] in seen or row["position"] not in SLOTS:
            raise ValueError(f"Card {i}: duplicate ID or invalid position")

        seen.add(row["id"])

        row.setdefault("collection", "default")
        row.setdefault("league", "NHL")
        row.setdefault("club_ru", row["club"])
        row.setdefault("has_photo", False)
        row.setdefault("images", {})

        ovr = row.get("base_ovr")
        if type(ovr) is not int or not 40 <= ovr <= 99:
            raise ValueError(f"Card {i}: invalid base_ovr")

        stats = row.setdefault("stats", dict.fromkeys(STAT_KEYS, ovr))

        for key in STAT_KEYS:
            if type(stats.get(key)) is not int or not 1 <= stats[key] <= 99:
                raise ValueError(f"Card {i}: invalid {key}")

        result.append(row)

    return {"cards": result}


def ready(catalog: dict) -> bool:
    eligible = {
        row["position"]
        for row in catalog["cards"]
        if row["collection"] == "default"
        and row["base_ovr"] <= economy.STARTER_MAX_OVR
    }
    return set(SLOTS) <= eligible
