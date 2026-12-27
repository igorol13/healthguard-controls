"""HealthGuard controls sharing one native appliance connection."""
from homeassistant.const import Platform
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from .controller import Controller

DOMAIN="healthguard_controls"
PLATFORMS=[Platform.SELECT,Platform.TEXT,Platform.BUTTON]
async def async_setup_entry(hass:HomeAssistant,entry:ConfigEntry)->bool:
    controller=Controller(hass,entry)
    await controller.setup()
    entry.runtime_data=controller
    entry.async_on_unload(entry.add_update_listener(_reload))
    try:await hass.config_entries.async_forward_entry_setups(entry,PLATFORMS)
    except Exception:
        controller.close()
        raise
    return True
async def _reload(hass,entry):
    await hass.config_entries.async_reload(entry.entry_id)
async def async_unload_entry(hass:HomeAssistant,entry:ConfigEntry)->bool:
    ok=await hass.config_entries.async_unload_platforms(entry,PLATFORMS)
    if ok:entry.runtime_data.close()
    return ok
