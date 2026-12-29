"""Invalid geometry cannot become a report, PLC decision, or missing-part alarm."""

from __future__ import annotations

import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtGui import QGuiApplication

from hmi_app.plc import InspectionOutcome, LiveInspectionState
from hmi_app.vista_backend import VistaController


def _output(state="SEARCH", *, datum=True, fresh=False, held=False, measurement=False):
    return SimpleNamespace(
        state=state, status_text="test output", center_rel=(20., 30.) if fresh else None,
        stab_info={
            "measurement_datum_valid": datum, "baseplate_fresh": fresh,
            "baseplate_held": held, "measurement_valid": measurement,
            # These stale legacy hints must not override explicit new evidence.
            "glass_presence_confirmed": True, "glass_presence_checked_frame": 0,
            "engine_frame_index": 0,
            "current_offset_display": {"dx": 1., "dy": 2., "unit": "mm"},
            "inspection_metrics": [{"label": "X OFFSET", "value": "1.00 mm", "passed": True}],
        },
    )


class BackendEvidenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QGuiApplication.instance() or QGuiApplication([])

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.environment = mock.patch.dict(os.environ, {"VG_VISTA_DATA_DIR": self.temporary.name})
        self.environment.start()
        self.controller = VistaController(Path(__file__).resolve().parents[1])

    def tearDown(self):
        self.controller.shutdown()
        self.environment.stop()
        self.temporary.cleanup()

    def test_invalid_notch_overrides_stale_result_and_never_reaches_report_or_plc(self):
        output = _output("PASS", datum=False, fresh=True, measurement=True)
        self.assertFalse(self.controller._glass_present_from_out(output))
        self.assertIsNone(self.controller._evidence_outcome(output, True))
        self.controller._baseplate_missing_since = 1.
        self.controller._baseplate_missing_elapsed = 100.
        self.assertEqual(0., self.controller._update_baseplate_presence(output, True))
        self.assertIsNone(self.controller._baseplate_missing_since)

        with mock.patch.object(self.controller._report_store, "record_result") as report, mock.patch.object(self.controller._plc_service, "submit_terminal_result") as terminal, mock.patch.object(self.controller._plc_service, "update_live_telemetry") as telemetry, mock.patch.object(self.controller, "_play_baseplate_alarm_if_enabled") as alarm:
            self.controller._update_cycle_and_record(output, True, True)
            self.controller._record_terminal_result(output, "PASS")
            self.controller._record_baseplate_missing(output)
            self.controller._update_live_display(output, 99, True, True)
            self.controller._publish_live_telemetry(output, 99, True)

        report.assert_not_called()
        terminal.assert_not_called()
        alarm.assert_not_called()
        self.assertEqual("SEARCH", self.controller.statusCode)
        self.assertEqual([], self.controller._inspection_metrics)
        live = telemetry.call_args.args[0]
        self.assertEqual(LiveInspectionState.SEARCHING, live.state)
        self.assertIsNone(live.delta_x_mm)
        self.assertIsNone(live.baseplate_detected)

    def test_retained_plate_cannot_commit_a_terminal_result(self):
        output = _output("FAIL", datum=True, fresh=False, held=True, measurement=True)
        self.assertTrue(self.controller._glass_present_from_out(output))
        self.assertIsNone(self.controller._evidence_outcome(output, True))
        with mock.patch.object(self.controller, "_commit_report") as commit:
            self.controller._update_cycle_and_record(output, True, True)
            self.controller._record_terminal_result(output, "FAIL")
        commit.assert_not_called()

    def test_valid_notch_with_missing_plate_retains_timer_and_missing_result(self):
        output = _output()
        self.assertTrue(self.controller._glass_present_from_out(output))
        self.assertEqual("BASEPLATE", self.controller._evidence_outcome(output, True))
        with mock.patch("hmi_app.vista_backend.time.monotonic", side_effect=[100., 106.]):
            self.assertEqual(0., self.controller._update_baseplate_presence(output, True))
            self.assertEqual(6., self.controller._update_baseplate_presence(output, True))
        self.controller._baseplate_missing_elapsed = 6.
        self.controller._track_alarm_after_s = 2.
        with mock.patch.object(self.controller, "_commit_report") as commit:
            self.controller._update_cycle_and_record(output, True, False)
        self.assertEqual(InspectionOutcome.BASEPLATE_NOT_FOUND, commit.call_args.kwargs["outcome"])

    def test_search_for_datum_with_a_fresh_plate_is_not_missing_plate_evidence(self):
        for datum in (False, True):
            with self.subTest(datum=datum):
                output = _output(datum=datum, fresh=True)
                self.assertIsNone(self.controller._evidence_outcome(output, True))
                self.assertEqual(0., self.controller._update_baseplate_presence(output, True))

    def test_valid_fresh_result_still_commits(self):
        for state in ("PASS", "FAIL"):
            with self.subTest(state=state):
                output = _output(state, datum=True, fresh=True, measurement=True)
                self.assertEqual(state, self.controller._evidence_outcome(output, True))
                with mock.patch.object(self.controller, "_commit_report") as commit:
                    self.controller._update_cycle_and_record(output, True, True)
                self.assertEqual(state, commit.call_args.kwargs["result"])

    def test_flag_absent_legacy_result_and_missing_part_contract_are_preserved(self):
        legacy_result = SimpleNamespace(state="PASS", stab_info=None)
        self.assertTrue(self.controller._glass_present_from_out(legacy_result))
        self.assertEqual("PASS", self.controller._evidence_outcome(legacy_result, True))
        legacy_missing = SimpleNamespace(state="SEARCH", stab_info={
            "glass_presence_confirmed": True,
            "glass_presence_checked_frame": 0, "engine_frame_index": 0,
        })
        self.assertTrue(self.controller._glass_present_from_out(legacy_missing))
        self.assertEqual("BASEPLATE", self.controller._evidence_outcome(legacy_missing, True))


if __name__ == "__main__":
    unittest.main()
