"""Model-specific settings, with configuration-only writes.

The command never carries power, start, pause, appointment or memory flags.
"""
from dataclasses import dataclass
from midealocal.devices.db.message import MessageDBBase
from midealocal.message import MessageType, ListTypes

MODEL = "38132381"
SUBTYPE = 16944
PROGRAMS = {
    0x00: "Algodão", 0x03: "Mix", 0x04: "Sintéticos", 0x70: "Esterilizar",
    0x09: "Centrifugar", 0x16: "Secar", 0x02: "Rápido", 0x15: "Desodorizar",
    0x01: "Super Eco", 0x05: "Delicado", 0x73: "Pesado", 0x0F: "Edredom",
    0x77: "Limpeza do tambor", 0xFE: "Favorito",
}
TEMPERATURE = {1:"Fria", 2:"20 °C", 3:"30 °C", 4:"40 °C", 9:"50 °C", 5:"60 °C", 7:"70 °C"}
SPIN = {v: ("Sem centrifugação" if v==0 else f"{rpm} rpm") for v,rpm in enumerate((0,400,600,800,1000,1200,1400))}
DRYING = {0:"Sem secagem",1:"Automático",4:"30 min",5:"60 min",6:"90 min",7:"120 min",11:"180 min"}
DEODORIZE = {3:"10 min",1:"20 min",2:"30 min",4:"40 min"}
OPTIONS = {label:code for code,label in DRYING.items() if code in (0,4,5,6)}
MINUTES = {0:0,4:30,5:60,6:90,7:120,11:180}
FLAGS = {"prewash":1,"extra_rinse":2,"stain":8,"steam":16,"turbo":32}
ALL_FLAGS = 0x3B
# Ordered legal values. Physical panel provided the per-program limits.
# Manual and automatic drying verified on the appliance.
T_FULL=(1,2,3,4,9,5)
T_40=(1,2,3,4)
S_FULL=tuple(range(7))
S_800=tuple(range(4))
D_FULL=(0,1,4,5,6,7,11)
FULL=(T_FULL,S_FULL,D_FULL,ALL_FLAGS)
CAPABILITIES = {
    0x00:FULL,0x03:FULL,0x73:FULL,0xFE:FULL,
    0x04:(T_40,tuple(range(6)),D_FULL,0x23),
    0x70:((),S_FULL,(),2),
    0x09:((),tuple(range(1,7)),(),0),
    0x16:((),S_FULL,(1,4,5,6,7,11),0),
    0x02:((1,2,3),S_800,(0,1),2),
    0x15:((),(),(3,1,2,4),0),
    0x01:(T_FULL,S_FULL,(),0x22),
    0x05:(T_40,S_800,(),2),
    0x0F:(T_40,S_800,(),2),
    0x77:((),(),(),0),
}
VERIFIED_PROGRAMS = {p:frozenset(c[2]) for p,c in CAPABILITIES.items() if c[2]}

@dataclass(frozen=True)
class Report:
    raw: bytes
    protocol: int
    @property
    def program(self): return self.raw[4]
    @property
    def code(self): return self.raw[6]&15
    @property
    def option(self): return self.labels("drying").get(self.code)
    @property
    def total(self): return int.from_bytes(self.raw[17:19],"little")
    @property
    def normal(self):
        return (self.raw[1] == 1 and self.raw[3] == 0 and self.program in CAPABILITIES)
    @property
    def safe(self):
        return (self.normal and self.raw[2] == 1 and bool(self.raw[31]&4)
                and not (self.raw[13]&2))
    @property
    def allowed_options(self): return list(self.choices("drying"))
    @property
    def comparable(self):
        return (self.raw[3:6], self.raw[6]&0xF0, self.raw[7:16],
                self.raw[20:24], self.raw[25:32])
    def labels(self,field):
        if field=="program": return PROGRAMS
        if field=="temperature": return TEMPERATURE
        if field=="spin": return SPIN
        if field=="drying": return DEODORIZE if self.program==0x15 else DRYING
        if field in FLAGS:return {0:"Desativado",1:"Ativado"}
        raise ValueError("Unknown parameter")
    def value(self,field):
        if field=="program":return self.program
        if field=="temperature":return self.raw[7]
        if field=="spin":return self.raw[8]
        if field=="drying":return self.code
        if field in FLAGS:return int(bool(self.raw[25]&FLAGS[field]))
        raise ValueError("Unknown parameter")
    def choices(self,field):
        caps=CAPABILITIES.get(self.program,((),(),(),0))
        if field=="program":codes=PROGRAMS if self.normal else ()
        elif field=="temperature":codes=caps[0]
        elif field=="spin":codes=(0,1,2,3,5) if self.program==0x02 and self.code==1 and self.raw[8]==5 else caps[1]
        elif field=="drying":codes=caps[2]
        elif field in FLAGS:codes=(0,1) if caps[3]&FLAGS[field] else ()
        else:raise ValueError("Unknown parameter")
        return {self.labels(field)[c]:c for c in codes}

def parse(body,protocol):
    body=bytes(body)
    if len(body)<32 or body[0] not in (2,3,4) or body[1] not in (0,1):
        return None
    return Report(body,protocol)

class ParameterCommand(MessageDBBase):
    """Single, program-validated write; all unrelated command slots untouched."""
    def __init__(self,report,field,option):
        if not report.safe or option not in report.choices(field):
            raise ValueError("Not a verified standby setting")
        super().__init__(report.protocol,MessageType.set,ListTypes.X02)
        val=report.choices(field)[option]
        self.params=bytearray([255]*21)
        self.params[20]=63
        if field=="program":self.params[3]=val
        elif field=="temperature":self.params[6]=val
        elif field=="spin":self.params[7]=val
        elif field=="drying":self.params[5]=0xF0|val
        elif field in FLAGS:
            mask=FLAGS[field]
            # Flags outside the known group cannot be modified safely.
            if report.raw[25]&0xC0 or report.raw[13]&2:
                raise ValueError("Unsupported flag state")
            self.params[15]=(report.raw[25]&0x3F&~mask)|(mask if val else 0)
            if field=="turbo":
                # Only the legacy turbo flag; never re-encode appointment or memory.
                if report.raw[13]&~8:raise ValueError("Unsupported legacy flag state")
                self.params[12]=8 if val else 0
        else:raise ValueError("Unknown parameter")
    @property
    def _body(self):return self.params

class DryingCommand(ParameterCommand):
    def __init__(self,report,option):
        super().__init__(report,"drying",option)

def confirmed_parameter(before,after,field,option):
    if not after or not after.safe or option not in before.choices(field):
        return False
    val=before.choices(field)[option]
    if after.value(field)!=val or after.raw[13]&2:return False
    if field=="program":
        return after.program==val
    # Safety-critical and user-editable controls must match except the field written.
    if after.program!=before.program:return False
    for name in ("temperature","spin","drying",*FLAGS):
        if name==field:continue
        if name=="spin" and field=="drying" and before.program==0x02:
            if (val==1 and after.raw[8]==5) or (val==0 and after.raw[8] in S_800):continue
        if before.value(name)!=after.value(name):return False
    if (before.raw[13]^after.raw[13]) & (~8 if field=="turbo" else 0xFF):return False
    if (before.raw[25]^after.raw[25]) & ~(FLAGS.get(field,0)):return False
    if before.raw[14:16]!=after.raw[14:16]:return False
    if field!="extra_rinse" and before.raw[6]&0xF0 != after.raw[6]&0xF0:return False
    if field!="steam" and before.raw[5]!=after.raw[5]:return False
    return True

def confirmed(before,after,option):
    if not confirmed_parameter(before,after,"drying",option):return False
    if before.program in (0x04,0xFE) and before.code in MINUTES and after.code in MINUTES:
        return after.total==before.total-MINUTES[before.code]+MINUTES[after.code]
    return True


def cycle_settings_match(wanted, actual):
    if not actual or not actual.normal or actual.program!=wanted.program:
        return False
    return (wanted.raw[7:9]==actual.raw[7:9] and wanted.code==actual.code
            and wanted.raw[25]&0x3F==actual.raw[25]&0x3F
            and bool(wanted.raw[13]&8)==bool(actual.raw[13]&8)
            and not actual.raw[13]&2)

def resume_target(current, previous=None):
    """Only restore the proven rinse loss from our own pause, never a different cycle."""
    if previous is None:return current
    if current.program!=previous.program or current.raw[7:9]!=previous.raw[7:9] or current.code!=previous.code:
        raise ValueError("Paused configuration changed unexpectedly")
    if cycle_settings_match(previous,current):return current
    # Physically verified on Sintéticos: a pause can drop exactly the extra rinse.
    if (current.program==0x04 and (previous.raw[25]&0x3F)==((current.raw[25]&0x3F)|2)
            and (previous.raw[25]^current.raw[25])==2
            and bool(previous.raw[13]&8)==bool(current.raw[13]&8)
            and previous.raw[6]>>4==1+(current.raw[6]>>4)):
        return previous
    raise ValueError("Unverified change while paused; inspect the machine before continuing")

class CycleCommand(MessageDBBase):
    """Explicit start/resume carrying confirmed settings; no power or schedule."""
    def __init__(self,current,action,target=None):
        if action not in ("start","resume") or not current.normal or current.raw[2]!=(1 if action=="start" else 3):
            raise ValueError("Cycle action unavailable")
        if not current.raw[31]&4 or current.raw[13]&~8:
            raise ValueError("Remote disabled or unknown legacy flags")
        wanted=target or current
        if wanted.program!=current.program or wanted.raw[13]&~8 or wanted.raw[25]&~0x3B:
            raise ValueError("Unsupported cycle parameters")
        t,s,d,f=CAPABILITIES[wanted.program]
        if wanted.raw[25]&~f:raise ValueError("Unsupported cycle function")
        super().__init__(current.protocol,MessageType.set,ListTypes.X02)
        self.params=bytearray([255]*21)
        self.params[1]=1
        if action=="start":self.params[3]=wanted.program
        if d:self.params[5]=0xF0|wanted.code
        if t:self.params[6]=wanted.raw[7]
        if s:self.params[7]=wanted.raw[8]
        self.params[12]=wanted.raw[13]&8
        self.params[15]=wanted.raw[25]&0x3F
        self.params[20]=63
    @property
    def _body(self):return self.params
