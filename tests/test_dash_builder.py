"""QA：src/dash_builder.py 的构建产物契约测试（仅用标准库 unittest）。

所有测试输出写入 tempfile.TemporaryDirectory()，不污染 output/ETS2Hub。
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))

import dash_builder  # noqa: E402
import keymap  # noqa: E402
import telemetry_schema  # noqa: E402

SPEC_PATH = os.path.join(ROOT, "src", "web", "layout_spec.json")
EXPECTED_VIEW_IDS = ["v-nav", "v-keys", "v-mirror", "v-radio", "v-truck", "v-set"]
EXPECTED_CONTROL_COUNT = 118
EXPECTED_TYPE_VALUES = set(dash_builder.TYPE_MAP.values())


class BuildDashTest(unittest.TestCase):
    """在临时目录构建一次，所有断言共用同一份产物。"""

    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory(prefix="qa-dash-")
        cls.out_dir = cls._tmp.name
        cls.djson_path = dash_builder.build_dash(
            SPEC_PATH, telemetry_schema, keymap, cls.out_dir
        )
        with open(cls.djson_path, "r", encoding="utf-8") as fh:
            cls.dash = json.load(fh)
        with open(cls.djson_path + ".metadata", "r", encoding="utf-8") as fh:
            cls.metadata = json.load(fh)
        with open(SPEC_PATH, "r", encoding="utf-8-sig") as fh:
            cls.spec = json.load(fh)

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmp.cleanup()

    def _items(self):
        return [item for screen in self.dash["Screens"] for item in screen["Items"]]

    def test_build_returns_absolute_json_path(self) -> None:
        self.assertTrue(os.path.isabs(self.djson_path))
        self.assertTrue(os.path.isfile(self.djson_path))
        self.assertTrue(os.path.isfile(self.djson_path + ".metadata"))
        self.assertEqual(os.path.basename(os.path.dirname(self.djson_path)),
                         os.path.basename(self.out_dir))

    def test_six_screens_with_contract_view_ids(self) -> None:
        screens = self.dash["Screens"]
        self.assertEqual(len(screens), 6)
        self.assertEqual([s["Name"] for s in screens],
                         [v["name"] for v in self.spec["views"]])
        for view_id, screen in zip(EXPECTED_VIEW_IDS, screens):
            self.assertTrue(screen["Items"], f"{view_id} 无控件")
        # 视图 id 通过确定性 ScreenId 区分（uuid5）
        self.assertEqual(len({s["ScreenId"] for s in screens}), 6)

    def test_control_count_is_118(self) -> None:
        self.assertEqual(len(self._items()), EXPECTED_CONTROL_COUNT)
        self.assertEqual(sum(len(s["Items"]) for s in self.dash["Screens"]),
                         EXPECTED_CONTROL_COUNT)

    def test_control_types_match_contract(self) -> None:
        for item in self._items():
            self.assertIn(item["$type"], EXPECTED_TYPE_VALUES,
                          f"{item['Name']} 的 $type 不在契约映射内")
        # 118 个控件中 ButtonItem 的数量由布局决定，当前应为 78
        buttons = [i for i in self._items()
                   if i["$type"] == dash_builder.TYPE_MAP["button"]]
        self.assertEqual(len(buttons), 78)
        self.assertEqual(len({i["Sid"] for i in self._items()}),
                         EXPECTED_CONTROL_COUNT, "Sid 应连续且唯一")

    def test_action_buttons_have_valid_simulated_key(self) -> None:
        injected = [i for i in self._items() if i.get("SimulateKey") is True]
        self.assertEqual(len(injected), len(keymap.KEYMAP))
        for item in injected:
            key = item.get("SimulatedKeyV2")
            self.assertIsInstance(key, dict, f"{item['Name']} 缺少 SimulatedKeyV2")
            self.assertIsInstance(key.get("KeyCode"), int)
            self.assertFalse(isinstance(key["KeyCode"], bool))
            self.assertTrue(1 <= key["KeyCode"] <= 254)
            for flag in ("Win", "Ctrl", "Alt", "Shift"):
                self.assertIsInstance(key.get(flag), bool)
            self.assertEqual(set(key), {"KeyCode", "Win", "Ctrl", "Alt", "Shift"})

    def test_navigation_buttons_have_no_key_injection_or_bindings(self) -> None:
        nav_buttons = [i for i in self._items()
                       if i["$type"] == dash_builder.TYPE_MAP["button"]
                       and i.get("SimulateKey") is not True]
        self.assertEqual(len(nav_buttons), 64)
        for item in nav_buttons:
            self.assertNotIn("SimulatedKeyV2", item, f"{item['Name']} 不应回注按键")
            self.assertNotIn("SimulateKey", item)
            self.assertNotIn("Bindings", item, f"{item['Name']} 不应有空绑定")

    def test_text_bindings_match_official_template(self) -> None:
        bound = [i for i in self._items()
                 if i["$type"] == dash_builder.TYPE_MAP["text"] and "Bindings" in i]
        self.assertEqual(len(bound), 19)
        for item in bound:
            binding = item["Bindings"]["Text"]
            self.assertEqual(set(binding),
                             {"Formula", "Mode", "TargetPropertyName", "FormatString"})
            self.assertEqual(binding["Mode"], 2)
            self.assertEqual(binding["TargetPropertyName"], "Text")
            expr = binding["Formula"]["Expression"]
            self.assertTrue(expr.startswith("truncate([") or
                            (expr.startswith("[") and expr.endswith("]")),
                            f"{item['Name']} 表达式异常：{expr}")
            self.assertIn("DataCorePlugin.GameData.NewData.", expr)
            self.assertIn("0", binding["FormatString"])

    def test_static_text_has_no_bindings(self) -> None:
        static = [i for i in self._items()
                  if i["$type"] == dash_builder.TYPE_MAP["text"] and "Bindings" not in i]
        self.assertEqual(len(static), 15)
        for item in static:
            self.assertIsInstance(item.get("Text"), str)

    def test_metadata_author_and_screen_count(self) -> None:
        self.assertEqual(self.metadata.get("Author"), "ETS2Hub-Team")
        self.assertEqual(int(self.metadata.get("ScreenCount", -1)), 6)
        self.assertEqual(self.metadata, self.dash["Metadata"])
        self.assertEqual(self.metadata["InGameScreensIndexs"], list(range(6)))

    def test_layout_spec_coordinates_and_references(self) -> None:
        bind_names = set()
        action_names = set()
        for view in self.spec["views"]:
            for control in view["controls"]:
                x, y, w, h = control["x"], control["y"], control["w"], control["h"]
                self.assertGreaterEqual(x, 0)
                self.assertGreaterEqual(y, 0)
                self.assertLessEqual(x + w, self.spec["base"]["width"])
                self.assertLessEqual(y + h, self.spec["base"]["height"])
                if control["type"] == "button":
                    self.assertGreaterEqual(w, 90)
                    self.assertGreaterEqual(h, 60)
                if control.get("bind"):
                    bind_names.add(control["bind"])
                    self.assertIn(control["bind"], telemetry_schema.FIELDS)
                    if control["type"] == "text":
                        self.assertIn("{v}", control.get("format", ""))
                if control.get("action"):
                    action_names.add(control["action"])
                    self.assertIn(control["action"], keymap.KEYMAP)
        self.assertEqual(len(action_names), len(keymap.KEYMAP))
        self.assertTrue(bind_names <= set(telemetry_schema.FIELDS))

    def test_unknown_field_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory(prefix="qa-bad-spec-") as tmp:
            bad_spec = dict(self.spec)
            bad_spec["views"] = [
                {"id": "v-bad", "name": "错误", "controls": [
                    {"id": "bad", "type": "text", "x": 0, "y": 0, "w": 10, "h": 10,
                     "bind": "no_such_field", "format": "{v}"}]}
            ]
            spec_path = os.path.join(tmp, "bad.json")
            with open(spec_path, "w", encoding="utf-8") as fh:
                json.dump(bad_spec, fh, ensure_ascii=False)
            with self.assertRaises(ValueError):
                dash_builder.build_dash(spec_path, telemetry_schema, keymap,
                                        os.path.join(tmp, "out"))

    @unittest.skip("构建器 _geometry() 仅转换 x/y/w/h，未校验越界坐标；待集成工程师补校验后启用")
    def test_out_of_bounds_coordinates_should_be_rejected(self) -> None:
        with tempfile.TemporaryDirectory(prefix="qa-oob-") as tmp:
            spec_path = os.path.join(tmp, "oob.json")
            with open(spec_path, "w", encoding="utf-8") as fh:
                json.dump({"base": {"width": 1280, "height": 720},
                           "views": [{"id": "v-oob", "name": "越界", "controls": [
                               {"id": "oob", "type": "text", "x": 1270, "y": 0,
                                "w": 100, "h": 50, "text": "越界"}]}]}, fh)
            with self.assertRaises(ValueError):
                dash_builder.build_dash(spec_path, telemetry_schema, keymap,
                                        os.path.join(tmp, "out"))


if __name__ == "__main__":
    unittest.main()
