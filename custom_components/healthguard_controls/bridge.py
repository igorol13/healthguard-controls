"""One observer and one serialized writer over the existing Midea connection."""
import asyncio
import time
from midealocal.devices.db.message import MessageDBResponse, MessageStart
from .protocol import MODEL, SUBTYPE, parse, ParameterCommand, confirmed_parameter, CAPABILITIES, FLAGS, MINUTES, CycleCommand, cycle_settings_match, resume_target
from .profiles import ProfileSettings, apply_profile

def snapshot(report):
    if not report or not report.normal:
        raise ValueError("No supported configuration")
    t,s,d,f=CAPABILITIES[report.program]
    return ProfileSettings.from_report(report,temperature=bool(t),spin=bool(s),drying=bool(d),flag_mask=f)

def validate_profile(settings,cap=120):
    caps=CAPABILITIES.get(settings.program)
    if not caps:raise ValueError("Unsupported profile program")
    if settings.program==0x02 and settings.drying==1:caps=(caps[0],(0,1,2,3,5),caps[2],caps[3])
    if settings.program!=0x15 and MINUTES.get(settings.drying,0)>cap:raise ValueError("Manual drying limit exceeded")
    for val,allowed in zip((settings.temperature,settings.spin,settings.drying),caps[:3]):
        if (val is None and allowed) or (val is not None and val not in allowed):
            raise ValueError("Profile contains a setting not allowed for this program")
    if settings.flag_mask!=caps[3]:raise ValueError("Invalid profile flags")

class Bridge:
    def __init__(self, notify, max_drying_minutes=120):
        self.notify=notify
        self.max_drying_minutes=max_drying_minutes
        self.device=self.original=self.wrapper=None
        self.report=None
        self.pause_target=None
        self.ts=0.0
        self.changed=asyncio.Event()
        self.lock=asyncio.Lock()
    def bind(self,device):
        if device is self.device:return
        self.unbind()
        if device is None or (str(device.model),device.subtype)!=(MODEL,SUBTYPE):return
        self.device=device
        self.original=device.process_message
        original=self.original
        def wrapped(msg):
            result=original(msg)
            try:
                obj=MessageDBResponse(msg)
                report=parse(obj.body,obj.protocol_version)
                if report is not None and self.device is device:
                    self.report,self.ts=report,time.monotonic()
                    if report.raw[2] in (0,1,4,5,6):self.pause_target=None
                    self.changed.set()
                    self.notify()
            except Exception:
                pass
            return result
        self.wrapper=wrapped
        device.process_message=wrapped
    def unbind(self):
        if self.device is not None and getattr(self.device,"process_message",None) is self.wrapper:
            self.device.process_message=self.original
        self.device=self.original=self.wrapper=self.report=None
        self.pause_target=None
        self.ts=0.0
    @property
    def readable(self):
        return bool(self.device and self.device.available and self.report and time.monotonic()-self.ts<90 and self.report.normal)
    @property
    def available(self):
        return bool(self.readable and self.report.safe)
    async def fresh(self,device,editing=True):
        if not device or not device.available:raise ValueError("Device unavailable")
        self.changed.clear()
        await asyncio.wait_for(device.refresh_status(check_protocol=True),timeout=12)
        await asyncio.wait_for(self.changed.wait(),timeout=5)
        if self.device is not device or not self.readable or (editing and not self.available):
            raise ValueError("Device unavailable, running, unsupported or remote disabled")
        return self.report
    def choices(self,report,field):
        options=report.choices(field)
        if field=='drying' and report.program!=0x15:options={label:code for label,code in options.items() if MINUTES.get(code,0)<=self.max_drying_minutes}
        return options
    async def _select(self,field,option):
        device=self.device
        before=await self.fresh(device)
        if option not in self.choices(before,field):raise ValueError("Option unavailable for this program")
        if before.value(field)==before.choices(field)[option]:return before
        cmd=ParameterCommand(before,field,option)
        assert cmd.body[1]==cmd.body[2]==0xff
        self.changed.clear()
        device.build_send(cmd)
        # An acknowledgement may precede the authoritative updated report.
        # Never resend a configuration command when acknowledgement is delayed.
        deadline=time.monotonic()+10
        poll_at=time.monotonic()+2
        polled=False
        while time.monotonic()<deadline:
            if self.device is not device or not device.available:
                raise ValueError("Device disconnected; no retry")
            after=self.report
            if after and after.normal and (after.raw[2]!=1 or after.raw[13]&2):
                raise ValueError("Machine left safe standby; no retry")
            if after and confirmed_parameter(before,after,field,option):
                return after
            self.changed.clear()
            if not polled and time.monotonic()>=poll_at:
                polled=True
                await asyncio.wait_for(device.refresh_status(check_protocol=True),timeout=8)
                continue
            try:await asyncio.wait_for(self.changed.wait(),timeout=min(1,max(.05,deadline-time.monotonic())))
            except TimeoutError:pass
        raise ValueError("Device did not confirm the requested setting; no retry")
    async def select(self,option,field="drying"):
        async with self.lock:
            return await self._select(field,option)
    async def capture_profile(self):
        async with self.lock:
            settings=snapshot(await self.fresh(self.device,editing=False))
            validate_profile(settings,self.max_drying_minutes)
            return settings
    async def apply(self,settings):
        async with self.lock:
            async def read():return snapshot(await self.fresh(self.device))
            async def write(step):
                report=await self.fresh(self.device)
                field=next(k for k,v in FLAGS.items() if v==step.mask) if step.field=="flag" else step.field
                if field=="spin" and report.program==0x02 and report.code==1 and step.value==5 and report.raw[8]!=5:
                    # Auto drying establishes the firmware default 1200 rpm; direct selection of 1200 is ignored.
                    await self._select("drying","Sem secagem")
                    await self._select("drying","Automático")
                    return
                option=next((k for k,v in report.choices(field).items() if v==step.value),None)
                if option is None:raise ValueError("Profile setting unavailable")
                await self._select(field,option)
            return await apply_profile(settings,read=read,write=write,validate=lambda settings:validate_profile(settings,self.max_drying_minutes))
    def cycle_available(self,action):
        return bool(self.readable and self.report.raw[2]=={"start":1,"pause":2,"resume":3}[action]
                    and self.report.raw[31]&4 and not self.report.raw[13]&2)
    async def cycle(self,action):
        """Explicit user action. Preserve the requested configuration across pause/resume."""
        async with self.lock:
            device=self.device
            before=await self.fresh(device,editing=False)
            if not self.cycle_available(action):raise ValueError("Cycle action unavailable")
            if action=="pause":
                # This physically verified native pause can transiently drop extra rinse.
                # Keep the prior configuration for the next explicit resume.
                self.pause_target=before
                msg=MessageStart(before.protocol)
                msg.start=False
                target=before
            else:
                target=resume_target(before,self.pause_target) if action=="resume" else before
                msg=CycleCommand(before,action,target)
            assert msg.body[1]==255 and msg.body[2]==(0 if action=="pause" else 1)
            self.changed.clear()
            device.build_send(msg)
            deadline=time.monotonic()+12
            poll_at=time.monotonic()+2
            polled=False
            expected=3 if action=="pause" else 2
            while time.monotonic()<deadline:
                if self.device is not device or not device.available:
                    raise ValueError("Device disconnected; no retry")
                after=self.report
                if after and after.normal and after.raw[2]==expected and after.program==before.program:
                    if action=="pause":
                        # A pause is acknowledged even when the known firmware rinse effect occurs.
                        # Resume validates the saved snapshot before restoring it.
                        self.notify()
                        return
                    if cycle_settings_match(target,after):
                        self.pause_target=None
                        self.notify()
                        return
                if after and after.raw[2] in (4,5,6):
                    raise ValueError("Cycle left expected state; no retry")
                self.changed.clear()
                if not polled and time.monotonic()>=poll_at:
                    polled=True
                    await asyncio.wait_for(device.refresh_status(check_protocol=True),timeout=8)
                    continue
                try:await asyncio.wait_for(self.changed.wait(),timeout=min(1,max(.05,deadline-time.monotonic())))
                except TimeoutError:pass
            raise ValueError("Cycle or settings not confirmed; check the appliance; no retry")
