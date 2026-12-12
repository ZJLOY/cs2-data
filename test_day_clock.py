from datetime import datetime, timedelta
from unittest import TestCase
from unittest.mock import patch

import day
from day_clock import MSK, daytime, due


class DayClockTests(TestCase):
    def test_week_and_night(self):
        monday = datetime(2026, 12, 7, tzinfo=MSK)
        for offset, start in enumerate([18, 14, 13, 14, 18, 8, 8]):
            for hour in range(24):
                now = monday + timedelta(days=offset, hours=hour)
                self.assertEqual(daytime(now, day.CFG), hour >= start)

    def test_shared_cooldown(self):
        now = datetime(2026, 12, 12, 11, tzinfo=MSK)
        self.assertTrue(due(now, day.CFG, {}))
        for seconds in (0, 1499, 1500, 1800):
            self.assertEqual(due(now, day.CFG, {"day_started": now.timestamp()-seconds}), seconds >= 1500)

    def test_skip_before_network_and_no_state_reset(self):
        state = {"day_started": 9999999999, "window_trial": [1]}
        with patch.object(day, "load", return_value=state), patch.object(day.sources, "csgotrader") as api:
            day.main()
            api.assert_not_called()
        self.assertEqual(state["window_trial"], [1])

    def test_bad_state(self):
        with patch.object(day, "load", return_value=None), self.assertRaises(SystemExit):
            day.main()
