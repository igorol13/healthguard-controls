"""Program-dependent controls and the profile selector."""
from homeassistant.components.select import SelectEntity
from homeassistant.exceptions import HomeAssistantError
from .entity import HealthguardEntity
from .protocol import PROGRAMS
from .bridge import snapshot

FIELDS={
    "drying":("drying_time","Tempo de secagem"),
    "program":("program","Programa"),
    "temperature":("temperature","Temperatura"),
    "spin":("spin","Centrifugação"),
    "extra_rinse":("extra_rinse","Enxágue extra"),
    "turbo":("turbo","Turbo"),
    "prewash":("prewash","Pré-lavagem"),
    "stain":("stain","Tira manchas"),
    "steam":("steam","Vapor"),
}
PARALLEL_UPDATES=1
async def async_setup_entry(hass,entry,async_add_entities):
    c=entry.runtime_data
    async_add_entities([Parameter(c,f,key,name) for f,(key,name) in FIELDS.items()]+[SavedProfile(c)])
class Parameter(HealthguardEntity,SelectEntity):
    def __init__(self,c,field,key,name):
        super().__init__(c,key,name)
        self.field=field
    @property
    def available(self):
        return bool(self.bridge.available and self.bridge.choices(self.bridge.report,self.field))
    @property
    def options(self):
        r=self.bridge.report
        return list(self.bridge.choices(r,self.field)) if r else (list(PROGRAMS.values()) if self.field=="program" else [])
    @property
    def current_option(self):
        r=self.bridge.report
        if not r:return None
        value=r.labels(self.field).get(r.value(self.field))
        return value if value in self.options else None
    @property
    def extra_state_attributes(self):
        r=self.bridge.report
        return {"verified_program_only":True,"safe_editing":self.available,
                "reported_value":r.labels(self.field).get(r.value(self.field)) if r else None}
    async def async_select_option(self,option):
        try:await self.bridge.select(option,self.field)
        except (ValueError,TimeoutError) as err:raise HomeAssistantError(str(err)) from err
class SavedProfile(HealthguardEntity,SelectEntity):
    def __init__(self,c):super().__init__(c,"saved_profile","Perfis personalizados")
    @property
    def available(self):return bool(self.bridge.available and self.controller.book.names)
    @property
    def options(self):return self.controller.book.names
    @property
    def current_option(self):
        name=self.controller.selected
        try:
            if name and self.bridge.readable and self.controller.book.get(name)==snapshot(self.bridge.report):return name
        except ValueError:pass
        return None
    async def async_select_option(self,option):
        try:await self.controller.apply(option)
        except (ValueError,TimeoutError) as err:raise HomeAssistantError(str(err)) from err
