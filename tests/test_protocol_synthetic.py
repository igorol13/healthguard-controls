"""Offline tests using generated synthetic DB report bodies, never appliance captures."""
from __future__ import annotations

import os
from pathlib import Path
import sys
import types
import unittest

ROOT = Path(os.environ.get("HEALTHGUARD_TEST_ROOT", Path(__file__).resolve().parents[1]))
package = types.ModuleType("healthguard_controls")
package.__path__ = [str(ROOT / "custom_components" / "healthguard_controls")]
sys.modules.setdefault("healthguard_controls", package)

from healthguard_controls.bridge import Bridge, snapshot, validate_profile
from healthguard_controls.protocol import (
    CAPABILITIES,
    FLAGS,
    PROGRAMS,
    ParameterCommand,
    confirmed_parameter,
    parse,
)

# Synthetic minimum report composed entirely from documented protocol constants.
# Arbitrary totals and zero-filled unrelated bytes are test data, not device logs.
def synthetic_report(
    program: int,
    *,
    temperature: int = 4,
    spin: int = 3,
    drying: int = 0,
    flags: int = 0,
    total: int = 60,
    status: int = 1,
    powered: bool = True,
    remote: bool = True,
    mode: int = 0,
    scheduled: bool = False,
):
    body = bytearray(32)
    body[0] = 3
    body[1] = int(powered)
    body[2] = status
    body[3] = mode
    body[4] = program
    body[5] = 2
    body[6] = 0x20 | drying
    body[7] = temperature
    body[8] = spin
    body[13] = (2 if scheduled else 0) | (8 if flags & 32 else 0)
    body[17:19] = total.to_bytes(2, "little")
    body[25] = flags
    body[31] = 4 if remote else 0
    return parse(body, 0)


# Valid synthetic starting states, one per supported program.
STARTS = {
    0x00: (4, 3, 0),
    0x03: (4, 3, 0),
    0x04: (4, 3, 0),
    0x70: (7, 3, 0),
    0x09: (0, 3, 0),
    0x16: (0, 3, 1),
    0x02: (1, 3, 0),
    0x15: (0, 255, 1),
    0x01: (1, 3, 0),
    0x05: (3, 3, 0),
    0x73: (4, 3, 0),
    0x0F: (3, 3, 0),
    0x77: (5, 255, 0),
    0xFE: (4, 3, 0),
}


class ProtocolTests(unittest.TestCase):
    def test_program_matrix_and_commands(self):
        self.assertEqual(set(PROGRAMS), set(STARTS))
        self.assertEqual(set(CAPABILITIES), set(STARTS))
        for program, (temp, spin, dry) in STARTS.items():
            report = synthetic_report(program, temperature=temp, spin=spin, drying=dry)
            self.assertTrue(report.safe)
            validate_profile(snapshot(report))
            for field in ("program", "temperature", "spin", "drying", *FLAGS):
                for option in report.choices(field):
                    with self.subTest(program=program, field=field, option=option):
                        command = ParameterCommand(report, field, option)
                        # Power, start/stop, and appointment time bytes untouched.
                        self.assertEqual(command.body[1:3], b"\xff\xff")
                        self.assertEqual(command.body[14:16], b"\xff\xff")
                        if field != "turbo":
                            self.assertEqual(command.body[13], 0xff)
                        else:
                            self.assertIn(command.body[13], (0, 8))

    def test_program_policy(self):
        self.assertEqual(len(PROGRAMS), 14)
        self.assertFalse(synthetic_report(0x70).choices("temperature"))
        self.assertFalse(synthetic_report(0x77).choices("temperature"))
        self.assertFalse(synthetic_report(0x77).choices("spin"))
        self.assertFalse(synthetic_report(0x05).choices("drying"))
        self.assertFalse(synthetic_report(0x01).choices("drying"))
        self.assertNotIn(0, synthetic_report(0x09).choices("spin").values())
        self.assertNotIn(6, synthetic_report(0x04).choices("spin").values())
        self.assertEqual(set(synthetic_report(0x02).choices("drying").values()), {0, 1})
        self.assertEqual(set(synthetic_report(0x04).choices("drying").values()), {0, 1, 4, 5, 6, 7, 11})

    def test_configuration_guard(self):
        unsafe = (
            dict(powered=False),
            dict(remote=False),
            dict(status=2),
            dict(status=3),
            dict(status=6),
            dict(mode=1),
            dict(scheduled=True),
        )
        for kw in unsafe:
            with self.subTest(kw=kw):
                report = synthetic_report(0, **kw)
                self.assertFalse(report.safe)
                with self.assertRaises(ValueError):
                    ParameterCommand(report, "program", "Mix")
        report = synthetic_report(0x99)
        self.assertFalse(report.safe)
        self.assertIsNone(parse(bytes(30), 0))
        with self.assertRaises(ValueError):
            ParameterCommand(report, "program", "Mix")

    def test_wire_encoding(self):
        report = synthetic_report(0)
        self.assertEqual(ParameterCommand(report, "program", "Mix").body[4], 3)
        self.assertEqual(ParameterCommand(report, "temperature", "20 °C").body[7], 2)
        self.assertEqual(ParameterCommand(report, "spin", "1200 rpm").body[8], 5)
        self.assertEqual(ParameterCommand(report, "drying", "120 min").body[6], 0xf7)
        for flag, mask in FLAGS.items():
            cmd = ParameterCommand(report, flag, "Ativado")
            self.assertEqual(cmd.body[16], mask)
        report = synthetic_report(0, flags=1)
        cmd = ParameterCommand(report, "extra_rinse", "Ativado")
        self.assertEqual(cmd.body[16], 3)

    def test_confirmation_refuses_unrelated_change(self):
        before = synthetic_report(0, temperature=4, spin=3)
        good = synthetic_report(0, temperature=4, spin=5)
        unrelated = synthetic_report(0, temperature=2, spin=5)
        self.assertTrue(confirmed_parameter(before, good, "spin", "1200 rpm"))
        self.assertFalse(confirmed_parameter(before, unrelated, "spin", "1200 rpm"))

    def test_quick_auto_interaction(self):
        before = synthetic_report(0x02, drying=0, spin=3)
        auto = synthetic_report(0x02, drying=1, spin=5)
        reduced_spin = synthetic_report(0x02, drying=1, spin=3)
        self.assertTrue(confirmed_parameter(before, auto, "drying", "Automático"))
        self.assertTrue(confirmed_parameter(auto, reduced_spin, "spin", "800 rpm"))
        self.assertTrue(confirmed_parameter(auto, before, "drying", "Sem secagem"))
        self.assertIn(5, auto.choices("spin").values())
        self.assertIn(3, auto.choices("spin").values())
        self.assertNotIn(5, before.choices("spin").values())

    def test_deodorize_codes(self):
        mapping = {3: "10 min", 1: "20 min", 2: "30 min", 4: "40 min"}
        before = synthetic_report(0x15, drying=1, temperature=0, spin=255)
        self.assertEqual(before.choices("drying"), {v: k for k, v in mapping.items()})
        for code, label in mapping.items():
            with self.subTest(code=code):
                after = synthetic_report(0x15, drying=code, temperature=0, spin=255)
                self.assertTrue(confirmed_parameter(before, after, "drying", label))

    def test_invalid_options_not_written(self):
        report = synthetic_report(0x77)
        for field, option in (("temperature", "60 °C"), ("drying", "30 min"),
                              ("spin", "800 rpm"), ("steam", "Ativado")):
            with self.assertRaises(ValueError):
                ParameterCommand(report, field, option)
        with self.assertRaises(ValueError):
            ParameterCommand(synthetic_report(0x16), "drying", "150 min")

    def test_drying_cap_is_opt_in(self):
        report = synthetic_report(0x16, temperature=0, drying=1)
        for cap in (30, 60, 90, 120, 180):
            bridge = Bridge(lambda: None, cap)
            options = bridge.choices(report, "drying")
            self.assertIn("Automático", options)
            self.assertNotIn("150 min", options)
            self.assertEqual("180 min" in options, cap == 180)
            for label in options:
                if label.endswith(" min"):
                    self.assertLessEqual(int(label.split()[0]), cap)
        self.assertNotIn("180 min", Bridge(lambda: None).choices(report, "drying"))
        self.assertIn(
            "40 min",
            Bridge(lambda: None, 30).choices(synthetic_report(0x15), "drying"),
        )


if __name__ == "__main__":
    unittest.main()
