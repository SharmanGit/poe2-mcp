"""Unit tests for SharmanGit/poe2-mcp fork improvements."""

from __future__ import annotations

import time
import unittest
from pathlib import Path
from unittest.mock import patch

from src.knowledge.pob_known_gaps import format_pob_gaps_markdown, get_pob_gaps
from src.optimizer.anoint_search import (
    find_best_anoint,
    format_anoint_report,
    load_anointable_notables,
    with_anoint,
)
from src.optimizer.gear_upgrade import SkillMeasurer, _item_measure
from src.pob.attribution import LiveMeasurer, restore_build
from src.pob.headless import build_env


class TestLiveMeasurerAndRestore(unittest.TestCase):
    def test_unique_build_names_across_instances(self) -> None:
        class _Client:
            def __init__(self) -> None:
                self.names = []

            def load_build(self, xml: str, name: str) -> None:
                self.names.append(name)

            def ping(self) -> dict:
                return {"build_name": self.names[-1]}

        c1, c2 = _Client(), _Client()
        LiveMeasurer(c1, load_timeout=1.0, poll=0.01).load("<xml/>")
        LiveMeasurer(c2, load_timeout=1.0, poll=0.01).load("<xml/>")
        self.assertNotEqual(c1.names[0], c2.names[0])

    def test_survives_transient_ping_error(self) -> None:
        class _FlakyClient:
            def __init__(self) -> None:
                self.name = None
                self.pings = 0

            def load_build(self, xml: str, name: str) -> None:
                self.name = name

            def ping(self) -> dict:
                self.pings += 1
                if self.pings == 1:
                    raise RuntimeError("transient busy")
                return {"build_name": self.name}

        m = LiveMeasurer(_FlakyClient(), load_timeout=2.0, poll=0.01)
        m.load("<xml/>")
        self.assertEqual(m.loads, 1)

    def test_retries_and_increments_loads_at_half_timeout(self) -> None:
        class _DelayedClient:
            def __init__(self) -> None:
                self.calls = 0
                self.name = None

            def load_build(self, xml: str, name: str) -> None:
                self.calls += 1
                self.name = name

            def ping(self) -> dict:
                if self.calls >= 2:
                    return {"build_name": self.name}
                return {"build_name": "old"}

        c = _DelayedClient()
        m = LiveMeasurer(c, load_timeout=0.3, poll=0.02)
        m.load("<xml/>")
        self.assertEqual(m.loads, 2)
        self.assertEqual(c.calls, 2)

    def test_restore_build_skip_and_success_and_error(self) -> None:
        r_skip: dict = {}
        restore_build(None, "<x/>", "orig", r_skip, skip=True)
        self.assertFalse(r_skip["restored"])
        self.assertIn("skipped", r_skip["restore_error"])

        class _Ok:
            def load_build(self, xml: str, name: str) -> None:
                pass

        r_ok: dict = {}
        restore_build(_Ok(), "<x/>", "orig", r_ok)
        self.assertTrue(r_ok["restored"])

        class _Fail:
            def load_build(self, xml: str, name: str) -> None:
                raise RuntimeError("boom")

        r_err: dict = {}
        restore_build(_Fail(), "<x/>", "orig", r_err)
        self.assertFalse(r_err["restored"])
        self.assertIn("boom", r_err["restore_error"])


class TestHeadlessAndGearUpgrade(unittest.TestCase):
    def test_build_env_disables_port_fallback(self) -> None:
        env = build_env(49100, Path("C:/tmp/copy"), Path("C:/tmp/rt"), base={})
        self.assertEqual(env["POB_BRIDGE_PORT"], "49100")
        self.assertEqual(env["POB_BRIDGE_NO_FALLBACK"], "1")

    def test_item_measure_memoizes_identical_text(self) -> None:
        class _Runner:
            def __init__(self) -> None:
                self.calls = 0

            def item(self, text: str) -> tuple:
                self.calls += 1
                return {"CombinedDPS": 100.0}, ""

        runner = _Runner()
        meas = _item_measure(runner, lambda affixes: "ITEM:" + ",".join(affixes))
        self.assertEqual(meas(["a"])["CombinedDPS"], 100.0)
        self.assertEqual(meas(["a"])["CombinedDPS"], 100.0)
        self.assertEqual(meas(["b"])["CombinedDPS"], 100.0)
        self.assertEqual(runner.calls, 2)

    def test_skill_measurer_disables_fast_path_by_default(self) -> None:
        m = SkillMeasurer(object())
        self.assertFalse(m._fast_ok)


class TestAnointAndKnownGaps(unittest.TestCase):
    def test_with_anoint_uses_enchant_and_replaces_existing(self) -> None:
        item = "Rarity: RARE\nTest\nSolar Amulet\nImplicits: 1\n+14 to Spirit\n+40 to maximum Life"
        once = with_anoint(item, "Lasting Toxins")
        self.assertIn("{enchant}Allocates Lasting Toxins", once)
        self.assertIn("Implicits: 2", once)
        twice = with_anoint(once, "Crippling Toxins")
        self.assertEqual(twice.count("Allocates "), 1)
        self.assertIn("{enchant}Allocates Crippling Toxins", twice)
        self.assertIn("Implicits: 2", twice)

    def test_load_anointable_notables_keyword_filter(self) -> None:
        rows = load_anointable_notables(keywords=["poison"])
        self.assertGreater(len(rows), 5)

    def test_find_best_anoint_noise_floor_and_time_budget(self) -> None:
        minimal_xml = (
            "<PathOfBuilding><Tree activeSpec='1'><Spec nodes=''/></Tree>"
            "<Items activeItemSet='1'><Item id='1'>Rarity: RARE\nTest\nSolar Amulet\nImplicits: 0</Item>"
            "<ItemSet id='1'><Slot name='Amulet' itemId='1'/></ItemSet></Items></PathOfBuilding>"
        )

        class _FakeMeasurer:
            skill = "Poisonburst Arrow"
            loads = 0

            def measure(self, xml_text: str) -> dict:
                self.loads += 1
                if self.loads == 1:
                    return {"CombinedDPS": 100.0, "TotalEHP": 1000.0}
                if self.loads == 2:
                    return {"CombinedDPS": 110.0, "TotalEHP": 1000.0}
                time.sleep(0.05)
                return {"CombinedDPS": 120.0, "TotalEHP": 1050.0}

        with patch(
            "src.optimizer.anoint_search.load_anointable_notables",
            return_value=[
                {"node_id": 1, "name": "Alpha", "stats": ["+10% Poison"]},
                {"node_id": 2, "name": "Beta", "stats": ["+10% Evasion"]},
            ],
        ):
            r = find_best_anoint(
                client=None,
                xml_text=minimal_xml,
                restore=False,
                time_budget_s=0.03,
                measurer=_FakeMeasurer(),
            )
        self.assertGreater(r["noise_floor_pct"], 1.0)
        self.assertTrue(r["truncated"])
        md = format_anoint_report(r)
        self.assertIn("Warning:", md)
        self.assertIn("stopped early", md)

    def test_known_pob_gaps(self) -> None:
        self.assertEqual(len(get_pob_gaps("Infiltrator")), 3)
        self.assertIn("Runic Ward", format_pob_gaps_markdown("Infiltrator"))
        self.assertEqual(format_pob_gaps_markdown("Deadeye"), "")


if __name__ == "__main__":
    unittest.main()
