"""Named HealthGuard settings, independent of Home Assistant and transport.

Only program and ordinary settings are serializable. Power, start/resume,
appointment, raw frames and credentials cannot be stored or replayed.
The HA caller owns persistence, freshness, the device lock, and model validation.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from collections.abc import Awaitable, Callable, Mapping
from typing import Any

MAX_PROFILES = 64
MAX_NAME_LENGTH = 80
KNOWN_FLAGS = 0x3B  # prewash, extra rinse, stain, steam, turbo
_FIELDS = {"program", "temperature", "spin", "drying", "flags", "flag_mask"}


def _code(value: object, maximum: int, name: str) -> None:
    if type(value) is not int or not 0 <= value <= maximum:
        raise ValueError(f"Invalid {name} code")


@dataclass(frozen=True)
class ProfileSettings:
    """A model-independent snapshot of the supported editable fields.

    None denotes an unsupported/not adjustable setting. flag_mask identifies
    which flags the selected program supports; flags contains their state.
    Callers must supply the per-program capabilities and enforce user/model
    constraints (e.g. the 120 minute manual drying limit) before applying.
    """

    program: int
    temperature: int | None = None
    spin: int | None = None
    drying: int | None = None
    flags: int = 0
    flag_mask: int = 0

    def __post_init__(self) -> None:
        _code(self.program, 254, "program")
        for name, maximum in (("temperature", 9), ("spin", 6), ("drying", 14)):
            value = getattr(self, name)
            if value is not None:
                _code(value, maximum, name)
        _code(self.flags, 255, "flags")
        _code(self.flag_mask, 255, "flag_mask")
        if self.flag_mask & ~KNOWN_FLAGS or self.flags & ~self.flag_mask:
            raise ValueError("Unsupported profile flags")

    @classmethod
    def from_report(
        cls, report: Any, *, temperature: bool = True, spin: bool = True,
        drying: bool = True, flag_mask: int = KNOWN_FLAGS
    ) -> ProfileSettings:
        """Capture only configuration from a fresh powered, normal-mode report.

        Capturing a report while washing is supported. The caller must ensure
        freshness; applying a profile has a separate requirement for standby.
        """
        raw = bytes(report.raw)
        if len(raw) < 32 or raw[0] not in (2, 3, 4) or raw[1] != 1 or raw[3] != 0:
            raise ValueError("No valid powered normal-mode report")
        _code(flag_mask, 255, "flag_mask")
        return cls(
            program=raw[4], temperature=raw[7] if temperature else None,
            spin=raw[8] if spin else None, drying=raw[6] & 0x0F if drying else None,
            flags=raw[25] & flag_mask, flag_mask=flag_mask,
        )

    @classmethod
    def from_dict(cls, data: Mapping[str, object]) -> ProfileSettings:
        if not isinstance(data, Mapping) or set(data) != _FIELDS:
            raise ValueError("Invalid profile settings schema")
        return cls(**data)

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


def normalize_name(name: str) -> str:
    if not isinstance(name, str):
        raise ValueError("Profile name must be text")
    name = name.strip()
    if not name or len(name) > MAX_NAME_LENGTH or not name.isprintable():
        raise ValueError(f"Profile name must be 1-{MAX_NAME_LENGTH} printable characters")
    return name


class ProfileBook:
    """Pure storage model. Persist to HA Store only after successful changes."""

    def __init__(self) -> None:
        self._profiles: dict[str, ProfileSettings] = {}

    @property
    def names(self) -> list[str]:
        return sorted(self._profiles, key=str.casefold)

    def _existing(self, name: str) -> str | None:
        key = normalize_name(name).casefold()
        return next((n for n in self._profiles if n.casefold() == key), None)

    def get(self, name: str) -> ProfileSettings:
        existing = self._existing(name)
        if existing is None:
            raise ValueError("Unknown profile")
        return self._profiles[existing]

    def save(self, name: str, settings: ProfileSettings, *, overwrite: bool = False) -> None:
        name = normalize_name(name)
        if not isinstance(settings, ProfileSettings):
            raise ValueError("Expected validated profile settings")
        existing = self._existing(name)
        if existing is not None:
            if overwrite is not True:
                raise ValueError("Profile already exists; explicitly allow overwrite")
            self._profiles[existing] = settings
        else:
            if len(self._profiles) >= MAX_PROFILES:
                raise ValueError("Maximum number of profiles reached")
            self._profiles[name] = settings

    def delete(self, name: str) -> None:
        existing = self._existing(name)
        if existing is None:
            raise ValueError("Unknown profile")
        del self._profiles[existing]

    def to_storage(self) -> dict[str, object]:
        return {"profiles": {name: self._profiles[name].to_dict() for name in self.names}}

    @classmethod
    def from_storage(cls, data: Mapping[str, object] | None) -> ProfileBook:
        book = cls()
        if data is None:
            return book
        if not isinstance(data, Mapping) or set(data) != {"profiles"} or not isinstance(data["profiles"], Mapping):
            raise ValueError("Invalid profile storage schema")
        for name, settings in data["profiles"].items():
            book.save(name, ProfileSettings.from_dict(settings))
        return book


@dataclass(frozen=True)
class ProfileStep:
    field: str
    value: int
    mask: int = 0


def profile_steps(settings: ProfileSettings) -> tuple[ProfileStep, ...]:
    """Program first (it may reset parameters), then individual settings."""
    steps = [ProfileStep("program", settings.program)]
    for field in (("temperature", "drying", "spin") if settings.program == 0x02 else ("temperature", "spin", "drying")):
        value = getattr(settings, field)
        if value is not None:
            steps.append(ProfileStep(field, value))
    for bit in (1, 2, 8, 16, 32):
        if settings.flag_mask & bit:
            steps.append(ProfileStep("flag", int(bool(settings.flags & bit)), bit))
    return tuple(steps)


def _matches(actual: ProfileSettings, step: ProfileStep) -> bool:
    if step.field == "flag":
        return bool(actual.flag_mask & step.mask) and bool(actual.flags & step.mask) == bool(step.value)
    return getattr(actual, step.field) == step.value


async def apply_profile(
    settings: ProfileSettings,
    *,
    read: Callable[[], Awaitable[ProfileSettings]],
    write: Callable[[ProfileStep], Awaitable[None]],
    validate: Callable[[ProfileSettings], None],
) -> ProfileSettings:
    """Apply a configuration, never start/schedule.

    The caller must hold one shared lock for the entire operation. read()
    must return freshly confirmed, safely editable standby state, raising
    if disconnected, running, scheduled or remote is disabled. validate()
    enforces the target's exact per-program capabilities before any write.
    write() must independently enforce those guards and send only one named
    configuration change. If any acknowledgement or validation fails, stop
    immediately; no rollback/retry or automatic cycle start.
    """
    validate(settings)
    applied: list[ProfileStep] = []
    for step in profile_steps(settings):
        current = await read()
        if not all(_matches(current, old) for old in applied):
            raise ValueError("Previously applied profile settings changed")
        if not _matches(current, step):
            await write(step)
            current = await read()
            if not all(_matches(current, old) for old in (*applied, step)):
                raise ValueError("Profile setting was not confirmed")
        applied.append(step)
    current = await read()
    if not all(_matches(current, step) for step in applied):
        raise ValueError("Profile configuration is incomplete")
    return current
