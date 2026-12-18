"""A per-user Away switch whose state follows the device's side assignments.

The away_mode_start/stop services could set Away, but nothing read it back.
The switch reads leftUserId, rightUserId and awaySides on every device poll.
"""
from unittest.mock import AsyncMock, MagicMock

import pytest

from custom_components.eight_sleep.const import DOMAIN
from custom_components.eight_sleep.pyEight.eight import EightSleep
from custom_components.eight_sleep.pyEight.user import EightUser
from custom_components.eight_sleep.switch import EightAwaySwitch, async_setup_entry

AWAY = "invented-away"
HOME = "invented-home"

# awaySides is always present and maps each side to its owner, away or not.
OWNERS = {"leftUserId": HOME, "rightUserId": AWAY}
# Observed on a Pod 6, Dec 2026: while the right sleeper is away, their side
# is handed to the left sleeper, so both sides name the one still at home.
ONE_AWAY = {"leftUserId": HOME, "rightUserId": HOME, "awaySides": OWNERS}
NOBODY_AWAY = {"leftUserId": HOME, "rightUserId": AWAY, "awaySides": OWNERS}


def _eight(device_json: dict | None) -> EightSleep:
    eight = EightSleep.__new__(EightSleep)
    eight._device_json_list = [] if device_json is None else [dict(device_json)]
    return eight


def test_away_user_is_the_owner_with_no_side():
    assert _eight(ONE_AWAY).away_user_ids == {AWAY}


def test_nobody_is_away_while_every_owner_has_their_side():
    """awaySides alone is not a sign of Away: it is present all the time."""
    assert _eight(NOBODY_AWAY).away_user_ids == set()


def test_nobody_is_away_when_away_sides_is_missing():
    assert _eight({"leftUserId": HOME, "rightUserId": AWAY}).away_user_ids == set()


def test_away_user_ids_is_unknown_before_the_first_poll():
    assert _eight(None).away_user_ids is None


def test_is_away_follows_the_latest_poll():
    eight = _eight(ONE_AWAY)
    away = EightUser(eight, AWAY, "right")
    home = EightUser(eight, HOME, "left")

    assert away.is_away is True
    assert home.is_away is False

    # Back from Away: the next poll gives them their side again.
    eight._device_json_list.insert(0, dict(NOBODY_AWAY))
    assert away.is_away is False


def test_is_away_is_unknown_before_the_first_poll():
    assert EightUser(_eight(None), HOME, "left").is_away is None


@pytest.fixture
def switch():
    eight = _eight(ONE_AWAY)
    eight.device_id = "invented-pod"
    eight._is_pod = True
    eight._has_base = False
    user = EightUser(eight, AWAY, "right")
    user.set_away_mode = AsyncMock()
    coordinator = MagicMock()
    coordinator.async_request_refresh = AsyncMock()
    return EightAwaySwitch(MagicMock(), coordinator, eight, user)


def test_switch_is_on_while_away(switch):
    assert switch.is_on is True
    assert switch.unique_id.endswith(".away_mode")


@pytest.mark.asyncio
async def test_turning_on_starts_away_and_refreshes(switch):
    await switch.async_turn_on()

    switch._user_obj.set_away_mode.assert_awaited_once_with("start")
    switch.coordinator.async_request_refresh.assert_awaited_once()


@pytest.mark.asyncio
async def test_turning_off_ends_away_and_refreshes(switch):
    await switch.async_turn_off()

    switch._user_obj.set_away_mode.assert_awaited_once_with("end")
    switch.coordinator.async_request_refresh.assert_awaited_once()


@pytest.mark.asyncio
async def test_setup_adds_an_away_switch_for_every_user_on_the_device_coordinator():
    """Away users get one too: it is how they come back."""
    eight = MagicMock()
    eight.device_id = "invented-pod"
    eight.users = {
        uid: MagicMock(spec=EightUser, user_id=uid, alarms=[]) for uid in (HOME, AWAY)
    }
    data = MagicMock()
    data.api = eight
    entry = MagicMock(entry_id="invented-entry")
    hass = MagicMock()
    hass.data = {DOMAIN: {entry.entry_id: data}}
    added = []

    await async_setup_entry(hass, entry, added.extend)

    switches = [e for e in added if isinstance(e, EightAwaySwitch)]
    assert {s._user_obj.user_id for s in switches} == {HOME, AWAY}
    assert all(s.coordinator is data.device_coordinator for s in switches)
