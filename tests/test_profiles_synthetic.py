"""Offline unit tests for named profiles; no device or Home Assistant access."""
import asyncio
import dataclasses
import json
import pathlib
import os
import sys
import types
import unittest

root = pathlib.Path(os.environ.get("HEALTHGUARD_TEST_ROOT", pathlib.Path(__file__).resolve().parents[1]))
pkg = types.ModuleType("healthguard_controls")
pkg.__path__ = [str(root / "custom_components" / "healthguard_controls")]
sys.modules.setdefault("healthguard_controls", pkg)

from healthguard_controls.profiles import (
    MAX_PROFILES, ProfileBook, ProfileSettings, ProfileStep, apply_profile, profile_steps,
)


class ProfileTests(unittest.TestCase):
    def setUp(self):
        self.settings = ProfileSettings(0, 4, 3, 5, 1, 3)

    def test_json_roundtrip(self):
        book = ProfileBook()
        book.save(" Roupa de cama ", self.settings)
        book.save("Favorito", ProfileSettings(254, 2, 4, 0, 0, 0))
        copy = ProfileBook.from_storage(json.loads(json.dumps(book.to_storage())))
        self.assertEqual(copy.names, ["Favorito", "Roupa de cama"])
        self.assertEqual(copy.get("roupa DE cama"), self.settings)
        copy.delete("roupa de cama")
        self.assertEqual(copy.names, ["Favorito"])

    def test_no_implicit_overwrite(self):
        book = ProfileBook()
        book.save("Roupa de cama", self.settings)
        replacement = ProfileSettings(4)
        with self.assertRaises(ValueError):
            book.save("ROUPA DE CAMA", replacement)
        self.assertEqual(book.get("Roupa de cama"), self.settings)
        book.save("ROUPA DE CAMA", replacement, overwrite=True)
        self.assertEqual(book.get("Roupa de cama"), replacement)

    def test_names_and_limit(self):
        book = ProfileBook()
        for name in ("", "   ", "a" * 81, "a\nb", "a\0b"):
            with self.assertRaises(ValueError):
                book.save(name, self.settings)
        for n in range(MAX_PROFILES):
            book.save(str(n), self.settings)
        with self.assertRaises(ValueError):
            book.save("overflow", self.settings)

    def test_no_credentials_start_or_schedule_schema(self):
        data = self.settings.to_dict()
        for unsafe in ("start", "delay", "power", "raw", "token", "key"):
            with self.assertRaises(ValueError):
                ProfileSettings.from_dict({**data, unsafe: 1})
        for settings in (
            dict(program=True), dict(program=255), dict(program=-1),
            dict(program=0, spin=7), dict(program=0, flags=128, flag_mask=128),
            dict(program=0, flags=2, flag_mask=1),
        ):
            with self.assertRaises(ValueError):
                ProfileSettings(**settings)

    def test_capture_running_without_scheduling(self):
        raw = bytearray(32)
        raw[0:5] = bytes([3, 1, 3, 0, 4])
        raw[6:9] = bytes([0xA5, 3, 4])
        raw[13:16] = bytes([2, 10, 0])
        raw[25] = 0x3B
        report = types.SimpleNamespace(raw=raw)
        self.assertEqual(
            ProfileSettings.from_report(report, flag_mask=3),
            ProfileSettings(4, 3, 4, 5, 3, 3),
        )
        self.assertEqual(
            ProfileSettings.from_report(report, temperature=False, spin=False, drying=False, flag_mask=0),
            ProfileSettings(4),
        )

    def test_program_first_and_only_known_settings(self):
        steps = profile_steps(self.settings)
        self.assertEqual(steps, (
            ProfileStep("program", 0), ProfileStep("temperature", 4),
            ProfileStep("spin", 3), ProfileStep("drying", 5),
            ProfileStep("flag", 1, 1), ProfileStep("flag", 0, 2),
        ))


class ApplyTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.current = ProfileSettings(4, 2, 4, 0, 2, 3)
        self.target = ProfileSettings(0, 4, 3, 5, 1, 3)
        self.calls = []
        self.reads = 0

    async def read(self):
        self.reads += 1
        return self.current

    async def write(self, step):
        self.calls.append(step)
        if step.field == "program":
            self.current = ProfileSettings(step.value, 1, 5, 0, 2, 3)
        elif step.field == "flag":
            flags = self.current.flags
            flags = flags | step.mask if step.value else flags & ~step.mask
            self.current = dataclasses.replace(self.current, flags=flags)
        else:
            self.current = dataclasses.replace(self.current, **{step.field: step.value})

    async def test_apply_confirm_and_noop(self):
        result = await apply_profile(self.target, read=self.read, write=self.write, validate=lambda x: None)
        self.assertEqual(result, self.target)
        self.assertEqual(tuple(self.calls), profile_steps(self.target))
        self.assertGreaterEqual(self.reads, 2 * len(self.calls))
        self.calls.clear()
        await apply_profile(self.target, read=self.read, write=self.write, validate=lambda x: None)
        self.assertFalse(self.calls)

    async def test_rejected_target_does_not_write(self):
        def reject(target):
            raise ValueError("invalid capability")
        with self.assertRaises(ValueError):
            await apply_profile(self.target, read=self.read, write=self.write, validate=reject)
        self.assertFalse(self.calls)
        self.assertEqual(self.reads, 0)

    async def test_mismatch_stops(self):
        async def no_ack(step):
            self.calls.append(step)
        with self.assertRaises(ValueError):
            await apply_profile(self.target, read=self.read, write=no_ack, validate=lambda x: None)
        self.assertEqual(self.calls, [ProfileStep("program", 0)])

    async def test_external_changes_stop(self):
        async def change_program(step):
            await self.write(step)
            if step.field == "temperature":
                self.current = dataclasses.replace(self.current, program=4)
        with self.assertRaises(ValueError):
            await apply_profile(self.target, read=self.read, write=change_program, validate=lambda x: None)
        self.assertEqual([x.field for x in self.calls], ["program", "temperature"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
