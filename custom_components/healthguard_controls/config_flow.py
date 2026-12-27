"""Configure the exact model and user-adjustable manual drying cap."""
import voluptuous as vol
from homeassistant import config_entries
from . import DOMAIN
from .protocol import MODEL,SUBTYPE
class HealthguardFlow(config_entries.ConfigFlow,domain=DOMAIN):
    VERSION=1
    async def async_step_user(self,user_input=None):
        matching=[e for e in self.hass.config_entries.async_entries("midea") if str(e.data.get("model"))==MODEL and str(e.data.get("subtype"))==str(SUBTYPE)]
        if len(matching)!=1:return self.async_abort(reason="device_not_found")
        native=matching[0]
        await self.async_set_unique_id(native.entry_id)
        self._abort_if_unique_id_configured()
        return self.async_create_entry(title="HealthGuard - controles",data={"native_entry_id":native.entry_id})
    @staticmethod
    def async_get_options_flow(config_entry):
        return HealthguardOptions()
class HealthguardOptions(config_entries.OptionsFlow):
    async def async_step_init(self,user_input=None):
        if user_input is not None:return self.async_create_entry(title="",data=user_input)
        return self.async_show_form(step_id="init",data_schema=vol.Schema({vol.Required("max_drying_minutes",default=self.config_entry.options.get("max_drying_minutes",120)):vol.In([30,60,90,120,180])}))
