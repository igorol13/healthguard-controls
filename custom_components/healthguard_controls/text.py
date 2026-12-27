"""Free-text name for a new or existing profile."""
from homeassistant.components.text import TextEntity,TextMode
from .entity import HealthguardEntity
from .profiles import MAX_NAME_LENGTH
async def async_setup_entry(hass,entry,async_add_entities):
    async_add_entities([ProfileName(entry.runtime_data)])
class ProfileName(HealthguardEntity,TextEntity):
    _attr_native_max=MAX_NAME_LENGTH
    _attr_native_min=0
    _attr_mode=TextMode.TEXT
    def __init__(self,c):super().__init__(c,"profile_name","Nome do perfil")
    @property
    def native_value(self):return self.controller.profile_name
    async def async_set_value(self,value):
        self.controller.profile_name=value
        self.controller.notify()
