"""Tests for EntityStateFixture with disabled, removed, and unavailable entities."""

from collections.abc import Callable

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant.common import MockConfigEntry

from home_assistant_datasets.entity_state import EntityState, EntityStateFixture
from home_assistant_datasets.entity_state.diff import EntityStateDiffFixture

type EntityMutation = Callable[[HomeAssistant, er.EntityRegistry, str], None]


def _disable_and_remove_state(
    hass: HomeAssistant, entity_registry: er.EntityRegistry, entity_id: str
) -> None:
    entity_registry.async_update_entity(
        entity_id, disabled_by=er.RegistryEntryDisabler.USER
    )
    hass.states.async_remove(entity_id)


def _disable_with_stale_unavailable(
    hass: HomeAssistant, entity_registry: er.EntityRegistry, entity_id: str
) -> None:
    entity_registry.async_update_entity(
        entity_id, disabled_by=er.RegistryEntryDisabler.USER
    )
    hass.states.async_set(entity_id, "unavailable")


def _remove_state_only(
    hass: HomeAssistant, entity_registry: er.EntityRegistry, entity_id: str
) -> None:
    _ = entity_registry
    hass.states.async_remove(entity_id)


def _set_empty_state(
    hass: HomeAssistant, entity_registry: er.EntityRegistry, entity_id: str
) -> None:
    _ = entity_registry
    hass.states.async_set(entity_id, "")


def _remove_entity_and_state(
    hass: HomeAssistant, entity_registry: er.EntityRegistry, entity_id: str
) -> None:
    entity_registry.async_remove(entity_id)
    hass.states.async_remove(entity_id)


@pytest.fixture
def config_entry(hass: HomeAssistant) -> MockConfigEntry:
    """Create and register a mock synthetic_home config entry."""
    entry = MockConfigEntry(domain="synthetic_home", data={})
    entry.add_to_hass(hass)
    return entry


def _register_entity(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    config_entry: MockConfigEntry,
    entity_id: str,
    state: str,
    attributes: dict[str, object] | None = None,
) -> er.RegistryEntry:
    """Register an entity under the config entry and set its initial state."""
    domain, _, unique_id = entity_id.partition(".")
    entry = entity_registry.async_get_or_create(
        domain,
        "synthetic_home",
        unique_id,
        config_entry=config_entry,
    )
    hass.states.async_set(entry.entity_id, state, attributes or {})
    return entry


@pytest.mark.parametrize(
    "mutate",
    [
        pytest.param(_disable_and_remove_state, id="disabled_no_state"),
        pytest.param(_disable_with_stale_unavailable, id="disabled_stale_unavailable"),
        pytest.param(_remove_state_only, id="enabled_missing_state"),
        pytest.param(_set_empty_state, id="enabled_empty_state"),
        pytest.param(_remove_entity_and_state, id="removed"),
    ],
)
def test_get_state_omits_inactive_or_missing_entities(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    config_entry: MockConfigEntry,
    mutate: EntityMutation,
) -> None:
    """Disabled, removed, missing, or empty-state entities are omitted without AssertionError."""
    kitchen = _register_entity(
        hass, entity_registry, config_entry, "light.kitchen", "on", {"brightness": 100}
    )
    front = _register_entity(hass, entity_registry, config_entry, "light.front", "off")
    fixture = EntityStateFixture(hass, config_entry, entity_registry)

    mutate(hass, entity_registry, kitchen.entity_id)

    assert fixture.get_state() == {
        front.entity_id: EntityState(state="off", attributes={}),
    }


def test_get_state_returns_unavailable_and_unknown_on_active_entities(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    config_entry: MockConfigEntry,
) -> None:
    """Enabled entities in unavailable/unknown state are returned instead of asserting."""
    kitchen = _register_entity(
        hass, entity_registry, config_entry, "light.kitchen", "unavailable"
    )
    front = _register_entity(
        hass, entity_registry, config_entry, "light.front", "unknown"
    )
    fixture = EntityStateFixture(hass, config_entry, entity_registry)

    assert fixture.get_state() == {
        kitchen.entity_id: EntityState(state="unavailable", attributes={}),
        front.entity_id: EntityState(state="unknown", attributes={}),
    }


@pytest.mark.parametrize(
    "mutate",
    [
        pytest.param(_disable_and_remove_state, id="disabled"),
        pytest.param(_remove_entity_and_state, id="removed"),
    ],
)
def test_diff_reports_inactive_entity_and_active_mutation(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    config_entry: MockConfigEntry,
    mutate: EntityMutation,
) -> None:
    """Disabling or removing an entity during a turn does not crash or mask active diffs."""
    kitchen = _register_entity(
        hass, entity_registry, config_entry, "light.kitchen", "on", {"brightness": 100}
    )
    front = _register_entity(hass, entity_registry, config_entry, "light.front", "off")
    diff = EntityStateDiffFixture(
        EntityStateFixture(hass, config_entry, entity_registry)
    )
    diff.prepare({}, {})

    mutate(hass, entity_registry, kitchen.entity_id)
    hass.states.async_set(front.entity_id, "on")

    assert diff.get_unexpected_changes() == {
        kitchen.entity_id: {
            "expected": {"state": "on", "brightness": 100},
            "got": None,
        },
        front.entity_id: {
            "expected": {"state": "off"},
            "got": {"state": "on"},
        },
    }


def test_diff_reports_active_entity_becoming_unavailable(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    config_entry: MockConfigEntry,
) -> None:
    """An active entity transitioning to unavailable is reported in unexpected_states."""
    kitchen = _register_entity(
        hass, entity_registry, config_entry, "light.kitchen", "on"
    )
    diff = EntityStateDiffFixture(
        EntityStateFixture(hass, config_entry, entity_registry)
    )
    diff.prepare({}, {})

    hass.states.async_set(kitchen.entity_id, "unavailable")

    assert diff.get_unexpected_changes() == {
        kitchen.entity_id: {
            "expected": {"state": "on"},
            "got": {"state": "unavailable"},
        },
    }
