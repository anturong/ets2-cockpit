"""QA：src/keymap.py 与 src/telemetry_schema.py 的契约单测（仅用标准库 unittest）。"""

from __future__ import annotations

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))

import keymap  # noqa: E402
import telemetry_schema  # noqa: E402

REQUIRED_ACTIONS = {
    "headlight", "high_beam", "hazard", "left_signal", "right_signal",
    "wiper_up", "wiper_down", "horn", "air_horn", "retarder_up",
    "retarder_down", "handbrake", "ignition", "door_lock",
}
REQUIRED_FIELDS = {
    "speed_kmh", "rpm", "gear", "fuel_pct", "fuel_l", "damage_pct",
    "odometer_km", "trip_distance_km", "nav_remaining_km", "nav_eta_min",
    "speed_limit", "destination_city", "current_city", "truck_name",
    "lights_on", "handbrake", "retarder_level",
}
VALID_TYPES = {"momentary", "toggle", "step"}


class KeymapTest(unittest.TestCase):

    def test_all_required_actions_present(self) -> None:
        self.assertEqual(len(keymap.KEYMAP), 14)
        self.assertTrue(REQUIRED_ACTIONS <= set(keymap.KEYMAP))
        for name, spec in keymap.KEYMAP.items():
            self.assertIsInstance(spec.get("vk"), int)
            self.assertIsInstance(spec.get("label"), str)
            self.assertTrue(spec["label"], f"{name} 缺少中文名")
            self.assertIn(spec.get("action_type"), VALID_TYPES)
            self.assertIsInstance(spec.get("note"), str)
            self.assertTrue(spec["note"], f"{name} 缺少说明")

    def test_vk_range(self) -> None:
        for name, spec in keymap.KEYMAP.items():
            vk = spec["vk"]
            self.assertFalse(isinstance(vk, bool), f"{name} 的 vk 不能是 bool")
            self.assertTrue(1 <= vk <= 254, f"{name} 的 vk={vk} 越界")

    def test_no_duplicate_vk(self) -> None:
        seen = {}
        for name, spec in keymap.KEYMAP.items():
            vk = spec["vk"]
            self.assertNotIn(vk, seen, f"{name} 与 {seen.get(vk)} 共用 vk={vk}")
            seen[vk] = name

    def test_build_simulated_key_default_structure(self) -> None:
        result = keymap.build_simulated_key(76)
        self.assertEqual(result, {
            "KeyCode": 76, "Win": False, "Ctrl": False,
            "Alt": False, "Shift": False,
        })
        self.assertEqual(list(result),
                         ["KeyCode", "Win", "Ctrl", "Alt", "Shift"])

    def test_modifiers_take_effect(self) -> None:
        result = keymap.build_simulated_key(117, {
            "WIN": True, "ctrl": True, "alt": False, "shift": True, "unknown": True,
        })
        self.assertEqual(result, {
            "KeyCode": 117, "Win": True, "Ctrl": True,
            "Alt": False, "Shift": True,
        })
        self.assertNotIn("unknown", result)

    def test_invalid_vk_raises_value_error(self) -> None:
        for bad in (0, 255, -1, 1.5, True, "76"):
            with self.subTest(vk=bad), self.assertRaises(ValueError):
                keymap.build_simulated_key(bad)

    def test_each_action_can_build_key(self) -> None:
        for name, spec in keymap.KEYMAP.items():
            key = keymap.build_simulated_key(spec["vk"], spec.get("modifiers"))
            self.assertEqual(key["KeyCode"], spec["vk"], name)
            self.assertFalse(any(key[f] for f in ("Win", "Ctrl", "Alt", "Shift")), name)


class TelemetrySchemaTest(unittest.TestCase):

    def test_required_fields_present(self) -> None:
        self.assertTrue(REQUIRED_FIELDS <= set(telemetry_schema.FIELDS))
        self.assertEqual(len(telemetry_schema.FIELDS), 18)
        for name, spec in telemetry_schema.FIELDS.items():
            for key in ("simhub_path", "type", "unit", "fallback", "views"):
                self.assertIn(key, spec, f"{name} 缺少 {key}")
            self.assertTrue(spec["simhub_path"].startswith("DataCorePlugin.GameData."))
            self.assertIn(spec["type"], {"number", "string", "bool"})
            self.assertIsInstance(spec["views"], list)
            self.assertTrue(spec["views"], f"{name} 未声明 views")

    def test_fallback_type_matches_field_type(self) -> None:
        for name, spec in telemetry_schema.FIELDS.items():
            value = spec["fallback"]
            if spec["type"] == "number":
                self.assertIsInstance(value, (int, float), name)
                self.assertNotIsInstance(value, bool, name)
            elif spec["type"] == "string":
                self.assertIsInstance(value, str, name)
            else:
                self.assertIsInstance(value, bool, name)

    def test_simhub_expression(self) -> None:
        self.assertEqual(telemetry_schema.simhub_expression("speed_kmh"),
                         "truncate([DataCorePlugin.GameData.NewData.SpeedKmh])")
        self.assertEqual(telemetry_schema.simhub_expression("destination_city"),
                         "[DataCorePlugin.GameData.NewData.CityDestination]")
        self.assertEqual(telemetry_schema.simhub_expression("lights_on"),
                         "[DataCorePlugin.GameData.NewData.Lights]")
        for name, spec in telemetry_schema.FIELDS.items():
            expr = telemetry_schema.simhub_expression(name)
            override = spec.get("expression")
            if isinstance(override, str) and override.strip():
                # S1 修复后：字段级换算表达式优先（如 fuel_pct 用 Fuel/FuelMax）。
                self.assertEqual(expr, override, name)
            elif spec["type"] == "number":
                self.assertEqual(expr, f"truncate([{spec['simhub_path']}])", name)
            else:
                self.assertEqual(expr, f"[{spec['simhub_path']}]", name)
        # 单独锁定 fuel_pct 的换算公式，防止回退到不存在的 FuelPercent 属性。
        fuel_expr = telemetry_schema.simhub_expression("fuel_pct")
        self.assertIn("FuelMax", fuel_expr)
        self.assertIn("isnull", fuel_expr)
        self.assertNotIn("FuelPercent", fuel_expr)

    def test_unknown_field_raises_key_error(self) -> None:
        with self.assertRaises(KeyError):
            telemetry_schema.simhub_expression("no_such_field")

    def test_unverified_fields_are_honestly_marked(self) -> None:
        expected = {"fuel_pct", "trip_distance_km", "current_city", "lights_on"}
        actual = {name for name, spec in telemetry_schema.FIELDS.items()
                  if spec.get("verified") is False}
        self.assertEqual(actual, expected)
        for name in actual:
            self.assertTrue(telemetry_schema.FIELDS[name].get("note"), name)


if __name__ == "__main__":
    unittest.main()
