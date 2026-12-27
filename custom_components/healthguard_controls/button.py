"""Explicit profile management and cycle actions (never automatic)."""
from homeassistant.components.button import ButtonEntity
from homeassistant.exceptions import HomeAssistantError
from .entity import HealthguardEntity

ACTIONS={"save":"Salvar perfil","overwrite":"Sobrescrever perfil","delete":"Excluir perfil","start":"Iniciar ciclo","pause":"Pausar ciclo","resume":"Continuar ciclo"}
async def async_setup_entry(hass,entry,async_add_entities):
    async_add_entities([Action(entry.runtime_data,k,v) for k,v in ACTIONS.items()])
class Action(HealthguardEntity,ButtonEntity):
    def __init__(self,c,key,name):
        super().__init__(c,key,name)
        self.action=key
    @property
    def available(self):
        c=self.controller
        if self.action in ("start","pause","resume"):return self.bridge.cycle_available(self.action)
        name=c.profile_name.strip()
        exists=any(n.casefold()==name.casefold() for n in c.book.names)
        if self.action=="delete":return bool(name and exists)
        return bool(name and self.bridge.readable and (exists if self.action=="overwrite" else not exists))
    async def async_press(self):
        if not self.available:raise HomeAssistantError("Ação indisponível")
        try:
            if self.action=="save":await self.controller.save()
            elif self.action=="overwrite":await self.controller.save(overwrite=True)
            elif self.action=="delete":await self.controller.delete()
            else:await self.bridge.cycle(self.action)
        except (ValueError,TimeoutError) as err:raise HomeAssistantError(str(err)) from err
