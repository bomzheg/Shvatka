"""next_level became a list (SHEP-0004). Works on raw documents, before they are parsed."""

from typing import Any


def scenario_1_to_2(data: Any) -> Any:
    if isinstance(data, dict) and data.get("__model_version__") == 1:
        return {**data, "__model_version__": 2}
    return data


def effects_1_to_2(data: Any) -> Any:
    if not isinstance(data, dict) or not isinstance(data.get("next_level"), str):
        return data
    # version 1 ignored next_level without level_up, version 2 would open that level
    next_level = [data["next_level"]] if data.get("level_up") else None
    return {**data, "next_level": next_level}
