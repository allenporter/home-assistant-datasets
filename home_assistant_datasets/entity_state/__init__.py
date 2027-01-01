"""Modules related to assist evaluations that set up or examine entity state."""

from dataclasses import dataclass
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from mashumaro.config import BaseConfig
from mashumaro.mixins.yaml import DataClassYAMLMixin

__all__ = [
    "EntityState",
    "EntityStateFixture",
    "diff",
]


@dataclass
class EntityState(DataClassYAMLMixin):
    """An entity state or attributes.

    This is used to describe entity state to load, or expected changes.
    """

    state: str | None = None
    attributes: dict[str, Any] | None = None

    def as_dict(self) -> dict[str, Any]:
        """Flattent to a dictionary."""
        data = {}
        if self.state is not None:
            data["state"] = self.state
        if self.attributes:
            for k, v in self.attributes.items():
                data[str(k)] = v
        return data

    class Config(BaseConfig):
        forbid_extra_keys = True


class EntityStateFixture:
    """Helper to bind the needed data for getting entity state."""

    def __init__(
        self,
        hass: HomeAssistant,
        config_entry: ConfigEntry,
        entity_registry: er.EntityRegistry,
    ) -> None:
        self._hass = hass
        self._config_entry = config_entry
        self._entity_registry = entity_registry

    def get_state(self) -> dict[str, EntityState]:
        """Return non-empty live states for enabled entities in the config entry."""
        results: dict[str, EntityState] = {}
        for entity_entry in er.async_entries_for_config_entry(
            self._entity_registry, self._config_entry.entry_id
        ):
            # Admin tools can disable an entity (leaving a stale or missing state)
            # or remove its state; skip disabled/missing entries and keep
            # unavailable/unknown states on active entities so diffs report them.
            if entity_entry.disabled_by is not None:
                continue
            state = self._hass.states.get(entity_entry.entity_id)
            if state is None or not state.state:
                continue
            results[entity_entry.entity_id] = EntityState(
                state=state.state,
                attributes={str(k): v for k, v in (state.attributes or {}).items()},
            )

        return results
