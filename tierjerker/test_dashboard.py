import tempfile
import unittest
from pathlib import Path

import dashboard as ui
import store


class LocalChart(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "local.db"
        self.db = store.connect(self.path)
        self.addCleanup(self.db.close)
        ui.setup(self.db)

    def test_categories(self):
        cases = [
            ("solar_power", "power", "Solar"),
            ("battery_power", "power", "Battery"),
            ("battery_temp", "temperature", "Temperature"),
            ("usage", "energy", "Energy"),
            ("cpu", None, "Other"),
        ]
        for name, kind, group in cases:
            self.assertEqual(ui.group("sensor." + name, kind), group)

    def test_cache_only(self):
        ui.label(
            self.db,
            "sensor.test",
            {
                "friendly_name": "Room",
                "device_class": "temperature",
                "unit_of_measurement": "°C",
            },
        )
        store.insert(
            self.db, [("sensor.test", 1000, "20"), ("sensor.test", 2000, "unavailable")]
        )
        self.db.execute(
            "INSERT INTO batches VALUES ('not-readable','offline',1,2000,2)"
        )
        self.db.commit()
        pending = [("sensor.test", 1000, "20"), ("sensor.test", 3000, "0")]
        entry = ui.catalog(self.db, ["sensor.test"], pending)[0]
        self.assertEqual(
            (entry["value"], entry["name"], entry["unit"]), (0, "Room", "°C")
        )
        chart = ui.chart(self.path, "sensor.test", 1, 4000, pending)
        self.assertEqual(chart["points"], [[1, 20], [2, None], [3, 0]])
        self.assertEqual(chart["count"], 2)

    def test_peak_and_range(self):
        store.insert(
            self.db,
            [("a", i * 1000, str(500 if i == 335 else i % 8)) for i in range(10000)],
        )
        result = ui.chart(self.path, "a", 24, ui.HOUR, [])
        self.assertEqual(
            (result["low"], result["high"], result["count"]), (0, 500, 10000)
        )
        self.assertIn([335, 500], result["points"])
        self.assertLess(len(result["points"]), 2006)
        self.assertEqual(ui.chart(self.path, "a", 1, 3 * ui.HOUR, [])["count"], 0)
        with self.assertRaises(ValueError):
            ui.chart(self.path, "a", -1, ui.HOUR, [])

    def test_unavailable(self):
        store.insert(self.db, [("a", 10, "unknown")])
        self.assertIsNone(ui.catalog(self.db, ["a"], [])[0]["value"])
        self.assertIsNone(ui.chart(self.path, "a", 1, 20, [])["high"])
