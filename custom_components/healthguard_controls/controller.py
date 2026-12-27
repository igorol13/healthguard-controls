"""Runtime controller and HA persistent profile storage."""
import asyncio
from datetime import timedelta
from importlib.metadata import version,PackageNotFoundError
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers.storage import Store
from homeassistant.helpers.entity import DeviceInfo
from .bridge import Bridge
from .profiles import ProfileBook

class Controller:
    def __init__(self,hass,entry):
        self.hass=hass
        self.native_id=entry.data["native_entry_id"]
        self.store=Store(hass,1,f"healthguard_controls.{entry.entry_id}.profiles")
        self.callbacks=set()
        self.bridge=Bridge(self.notify,entry.options.get('max_drying_minutes',120))
        self.book=ProfileBook()
        self.profile_name=""
        self.selected=None
        self.compatible=False
        self.cancel=None
        self.store_lock=asyncio.Lock()
    async def setup(self):
        self.book=ProfileBook.from_storage(await self.store.async_load())
        try:self.compatible=(await self.hass.async_add_executor_job(version,"midea-local"))=="15.5.0"
        except PackageNotFoundError:self.compatible=False
        self.cancel=async_track_time_interval(self.hass,self.sync,timedelta(seconds=10))
        await self.sync(None)
    async def sync(self,_now):
        native=self.hass.config_entries.async_get_entry(self.native_id)
        self.bridge.bind(getattr(native,"runtime_data",None) if self.compatible and native else None)
        self.notify()
    def notify(self):
        if not self.hass.is_stopping:
            self.hass.loop.call_soon_threadsafe(self._notify)
    def _notify(self):
        for callback in tuple(self.callbacks):callback()
    def close(self):
        if self.cancel:self.cancel()
        self.bridge.unbind()
        self.callbacks.clear()
    @property
    def device_info(self):
        native=self.hass.config_entries.async_get_entry(self.native_id)
        return DeviceInfo(identifiers={("midea",str(native.data.get("device_id")))}) if native else None
    async def save(self,overwrite=False):
        async with self.store_lock:
            name=self.profile_name
            settings=await self.bridge.capture_profile()
            book=ProfileBook.from_storage(self.book.to_storage())
            book.save(name,settings,overwrite=overwrite)
            await self.store.async_save(book.to_storage())
            self.book=book
            self.selected=next(n for n in book.names if n.casefold()==name.strip().casefold())
            self.notify()
    async def apply(self,name):
        settings=self.book.get(name)
        await self.bridge.apply(settings)
        self.selected=name
        self.notify()
    async def delete(self):
        async with self.store_lock:
            book=ProfileBook.from_storage(self.book.to_storage())
            book.delete(self.profile_name)
            await self.store.async_save(book.to_storage())
            self.book=book
            if self.selected not in book.names:self.selected=None
            self.notify()
