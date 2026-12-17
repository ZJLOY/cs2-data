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

    def test_night_guard_and_resume(self):
        from day_clock import route
        sat = datetime(2026, 12, 12, tzinfo=MSK)
        for hm, mode in [((0,0),"harvest"), ((6,4),"harvest"), ((6,6),"skip"),
                         ((7,19),"skip"), ((7,32),"harvest"), ((8,0),"day")]:
            self.assertEqual(route(sat.replace(hour=hm[0],minute=hm[1]),dict(day.CFG,continuous=False)),mode)

    def test_night_spacing_and_legacy_status(self):
        from day_clock import night_due
        start = datetime(2026,12,12,1,25,tzinfo=MSK)
        old = {"updated":"2026-12-12 01:25 МСК"}
        for status in (old, {"night_started":start.timestamp()}):
            for m in (0,30,54,55,60,99,100):
                t = start + timedelta(minutes=m)
                self.assertEqual(night_due(t,day.CFG,status),m>=55)
                self.assertEqual(night_due(t,day.CFG,status,True),m>=100)
        self.assertTrue(night_due(start.replace(hour=12),day.CFG,old))

    def test_night_timer_without_cron(self):
        from day_clock import route,night_due
        start = datetime(2026,12,12,0,9,tzinfo=MSK)
        status={"night_started":0}
        runs=[]
        for i in range(48):
            now=start+timedelta(minutes=i*30)
            if route(now,dict(day.CFG,continuous=False))=="harvest" and night_due(now,day.CFG,status):
                runs.append((now.hour,now.minute))
                status["night_started"]=now.timestamp()
        self.assertEqual(runs, [(h,9) for h in range(6)]+[(7,39)])
