"""Service actions of the integration (registered once, for every lamp)."""

import json
import logging
from collections.abc import Awaitable, Callable
from typing import Any

import voluptuous as vol
from homeassistant.core import (
    HomeAssistant,
    ServiceCall,
    ServiceResponse,
    SupportsResponse,
    callback,
)
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import config_validation as cv

from .api import IkeaObegransadLedError
from .const import (
    ATTR_CONFIG_ENTRY_ID,
    ATTR_DELAY,
    ATTR_DIRECTION,
    ATTR_GRAPH,
    ATTR_MAXY,
    ATTR_MESSAGE,
    ATTR_MESSAGE_ID,
    ATTR_MINY,
    ATTR_REPEAT,
    ATTR_SCHEDULE,
    DIRECTION_LEFT,
    DIRECTION_RIGHT,
    DOMAIN,
    MESSAGE_PLUGIN,
    SERVICE_CLEAR_SCHEDULE,
    SERVICE_CLEAR_STORAGE,
    SERVICE_GET_DISPLAY_DATA,
    SERVICE_PERSIST_PLUGIN,
    SERVICE_REMOVE_MESSAGE,
    SERVICE_ROTATE_DISPLAY,
    SERVICE_SEND_MESSAGE,
    SERVICE_SET_SCHEDULE,
    SERVICE_START_SCHEDULE,
    SERVICE_STOP_SCHEDULE,
)
from .coordinator import (
    IkeaObegransadLedConfigEntry,
    IkeaObegransadLedDataUpdateCoordinator,
)

_LOGGER = logging.getLogger(__name__)


def _graph(value: Any) -> list[int]:
    """A graph: integers, as a list or as a comma-separated string."""
    if isinstance(value, str):
        value = [part for part in value.split(",") if part.strip()]
    if not isinstance(value, list | tuple):
        msg = "a graph is a comma-separated list of integers"
        raise vol.Invalid(msg)
    try:
        return [int(str(part).strip()) for part in value]
    except ValueError as err:
        msg = "a graph is a comma-separated list of integers"
        raise vol.Invalid(msg) from err


def _schedule(value: Any) -> str:
    """A schedule: a JSON array, as a string or as a list."""
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError as err:
            msg = "the schedule is not valid JSON"
            raise vol.Invalid(msg) from err
    if not isinstance(value, list):
        msg = 'the schedule is a JSON array like [{"pluginId": 2, "duration": 60}]'
        raise vol.Invalid(msg)
    return json.dumps(value, separators=(",", ":"))


ENTRY_SCHEMA = vol.Schema({vol.Optional(ATTR_CONFIG_ENTRY_ID): cv.string})
# The firmware reads message ids as integers.
MESSAGE_ID = vol.Any(vol.All(vol.Coerce(int), vol.Range(min=0)), cv.string)
SEND_MESSAGE_SCHEMA = ENTRY_SCHEMA.extend(
    {
        vol.Optional(ATTR_MESSAGE, default=""): cv.string,
        vol.Optional(ATTR_REPEAT, default=1): vol.Coerce(int),
        vol.Optional(ATTR_DELAY, default=70): vol.All(
            vol.Coerce(int), vol.Range(min=0)
        ),
        vol.Optional(ATTR_GRAPH): _graph,
        vol.Optional(ATTR_MINY): vol.Coerce(int),
        vol.Optional(ATTR_MAXY): vol.Coerce(int),
        vol.Optional(ATTR_MESSAGE_ID): MESSAGE_ID,
    }
)
REMOVE_MESSAGE_SCHEMA = ENTRY_SCHEMA.extend({vol.Required(ATTR_MESSAGE_ID): MESSAGE_ID})
SET_SCHEDULE_SCHEMA = ENTRY_SCHEMA.extend({vol.Required(ATTR_SCHEDULE): _schedule})
ROTATE_DISPLAY_SCHEMA = ENTRY_SCHEMA.extend(
    {
        vol.Optional(ATTR_DIRECTION, default=DIRECTION_RIGHT): vol.In(
            [DIRECTION_RIGHT, DIRECTION_LEFT]
        )
    }
)


def _coordinator(
    hass: HomeAssistant, call: ServiceCall
) -> IkeaObegransadLedDataUpdateCoordinator:
    """The lamp of the call: the one named, or the only one set up."""
    entries: list[IkeaObegransadLedConfigEntry] = (
        hass.config_entries.async_loaded_entries(DOMAIN)
    )
    if entry_id := call.data.get(ATTR_CONFIG_ENTRY_ID):
        entry = next((e for e in entries if e.entry_id == entry_id), None)
        if entry is None:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="entry_not_loaded",
                translation_placeholders={"entry_id": entry_id},
            )
        return entry.runtime_data
    if not entries:
        raise ServiceValidationError(
            translation_domain=DOMAIN, translation_key="no_loaded_entry"
        )
    if len(entries) > 1:
        raise ServiceValidationError(
            translation_domain=DOMAIN, translation_key="entry_required"
        )
    return entries[0].runtime_data


async def _send_message(
    coordinator: IkeaObegransadLedDataUpdateCoordinator, call: ServiceCall
) -> None:
    message: str = call.data[ATTR_MESSAGE]
    graph: list[int] | None = call.data.get(ATTR_GRAPH)
    if not message and not graph:
        raise ServiceValidationError(
            translation_domain=DOMAIN, translation_key="empty_message"
        )
    message_id = call.data.get(ATTR_MESSAGE_ID)
    if isinstance(message_id, str):
        _LOGGER.warning(
            "Message id %r is not a number: the lamp reads it as 0", message_id
        )
    await coordinator.client.set_plugin_by_name(MESSAGE_PLUGIN)
    await coordinator.client.send_message(
        text=message,
        repeat=call.data[ATTR_REPEAT],
        delay=call.data[ATTR_DELAY],
        graph=graph,
        miny=call.data.get(ATTR_MINY),
        maxy=call.data.get(ATTR_MAXY),
        message_id=message_id,
    )


async def _remove_message(
    coordinator: IkeaObegransadLedDataUpdateCoordinator, call: ServiceCall
) -> None:
    await coordinator.client.remove_message(call.data[ATTR_MESSAGE_ID])


async def _set_schedule(
    coordinator: IkeaObegransadLedDataUpdateCoordinator, call: ServiceCall
) -> None:
    await coordinator.client.set_schedule(call.data[ATTR_SCHEDULE])
    await coordinator.async_request_refresh()


async def _start_schedule(
    coordinator: IkeaObegransadLedDataUpdateCoordinator,
    call: ServiceCall,  # noqa: ARG001
) -> None:
    await coordinator.client.start_schedule()
    await coordinator.async_request_refresh()


async def _stop_schedule(
    coordinator: IkeaObegransadLedDataUpdateCoordinator,
    call: ServiceCall,  # noqa: ARG001
) -> None:
    await coordinator.client.stop_schedule()
    await coordinator.async_request_refresh()


async def _clear_schedule(
    coordinator: IkeaObegransadLedDataUpdateCoordinator,
    call: ServiceCall,  # noqa: ARG001
) -> None:
    await coordinator.client.clear_schedule()
    await coordinator.async_request_refresh()


async def _rotate_display(
    coordinator: IkeaObegransadLedDataUpdateCoordinator, call: ServiceCall
) -> None:
    await coordinator.async_websocket_command(
        coordinator.websocket.rotate_display(call.data[ATTR_DIRECTION])
    )


async def _persist_plugin(
    coordinator: IkeaObegransadLedDataUpdateCoordinator,
    call: ServiceCall,  # noqa: ARG001
) -> None:
    await coordinator.async_websocket_command(coordinator.websocket.persist_plugin())


async def _clear_storage(
    coordinator: IkeaObegransadLedDataUpdateCoordinator,
    call: ServiceCall,  # noqa: ARG001
) -> None:
    await coordinator.client.clear_storage()


async def _get_display_data(
    coordinator: IkeaObegransadLedDataUpdateCoordinator,
    call: ServiceCall,  # noqa: ARG001
) -> ServiceResponse:
    data = await coordinator.client.get_display_data()
    return {"data": list(data)}


type Handler = Callable[
    [IkeaObegransadLedDataUpdateCoordinator, ServiceCall],
    Awaitable[ServiceResponse | None],
]

#: Each service action: its handler, schema and whether it returns data.
SERVICES: dict[str, tuple[Handler, vol.Schema, SupportsResponse]] = {
    SERVICE_SEND_MESSAGE: (_send_message, SEND_MESSAGE_SCHEMA, SupportsResponse.NONE),
    SERVICE_REMOVE_MESSAGE: (
        _remove_message,
        REMOVE_MESSAGE_SCHEMA,
        SupportsResponse.NONE,
    ),
    SERVICE_SET_SCHEDULE: (_set_schedule, SET_SCHEDULE_SCHEMA, SupportsResponse.NONE),
    SERVICE_START_SCHEDULE: (_start_schedule, ENTRY_SCHEMA, SupportsResponse.NONE),
    SERVICE_STOP_SCHEDULE: (_stop_schedule, ENTRY_SCHEMA, SupportsResponse.NONE),
    SERVICE_CLEAR_SCHEDULE: (_clear_schedule, ENTRY_SCHEMA, SupportsResponse.NONE),
    SERVICE_ROTATE_DISPLAY: (
        _rotate_display,
        ROTATE_DISPLAY_SCHEMA,
        SupportsResponse.NONE,
    ),
    SERVICE_PERSIST_PLUGIN: (_persist_plugin, ENTRY_SCHEMA, SupportsResponse.NONE),
    SERVICE_CLEAR_STORAGE: (_clear_storage, ENTRY_SCHEMA, SupportsResponse.NONE),
    SERVICE_GET_DISPLAY_DATA: (
        _get_display_data,
        ENTRY_SCHEMA,
        SupportsResponse.OPTIONAL,
    ),
}


def _wrap(
    hass: HomeAssistant, handler: Handler
) -> Callable[[ServiceCall], Awaitable[ServiceResponse]]:
    async def service(call: ServiceCall) -> ServiceResponse:
        coordinator = _coordinator(hass, call)
        try:
            return await handler(coordinator, call)
        except IkeaObegransadLedError as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="communication_error",
                translation_placeholders={"error": str(err)},
            ) from err

    return service


@callback
def async_setup_services(hass: HomeAssistant) -> None:
    """Register the service actions."""
    for name, (handler, schema, supports_response) in SERVICES.items():
        hass.services.async_register(
            DOMAIN,
            name,
            _wrap(hass, handler),
            schema=schema,
            supports_response=supports_response,
        )
