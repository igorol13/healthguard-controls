"""Common entity lifecycle."""
from homeassistant.helpers.entity import Entity

class HealthguardEntity(Entity):
    _attr_has_entity_name=True
    _attr_should_poll=False
    def __init__(self,controller,key,name):
        self.controller=controller
        self.bridge=controller.bridge
        self._attr_unique_id=controller.native_id+"_"+key
        self._attr_name=name
    @property
    def device_info(self):return self.controller.device_info
    async def async_added_to_hass(self):
        self.controller.callbacks.add(self.async_write_ha_state)
        self.async_on_remove(lambda:self.controller.callbacks.discard(self.async_write_ha_state))
