from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from django.test import SimpleTestCase

from predictor.services.aqi_calculator import (
    calculate_cpcb_aqi,
    calculate_cpcb_aqi_from_hourly_series,
    calculate_us_aqi,
    classify_cpcb_aqi,
    classify_us_aqi,
    co_ug_m3_to_mg_m3,
    validate_concentration,
)

IST = ZoneInfo('Asia/Kolkata')


class AQICalculatorTests(SimpleTestCase):
    def test_decimal_breakpoints_no_false_500(self):
        # Previously PM2.5=30.5 or CO=1.05 fell between integer gaps and returned 500
        res = calculate_cpcb_aqi({'PM2.5': 30.5, 'PM10': 50.5, 'NO2': 40.5, 'SO2': 40.5, 'CO': 1.05})
        self.assertIsNotNone(res.aqi)
        self.assertGreater(res.aqi, 50.0)
        self.assertLess(res.aqi, 60.0)
        self.assertEqual(res.category, 'Satisfactory')

        res_mid = calculate_cpcb_aqi({'PM2.5': 60.5, 'PM10': 100.4, 'CO': 2.05})
        self.assertGreater(res_mid.aqi, 100.0)
        self.assertLess(res_mid.aqi, 120.0)
        self.assertEqual(res_mid.category, 'Moderately Polluted')

    def test_exact_cpcb_boundaries(self):
        cases = [
            (0.0, 0.0, 'Good'),
            (30.0, 50.0, 'Good'),
            (60.0, 100.0, 'Satisfactory'),
            (90.0, 200.0, 'Moderately Polluted'),
            (120.0, 300.0, 'Poor'),
            (250.0, 400.0, 'Very Poor'),
            (380.0, 500.0, 'Severe'),
        ]
        for pm25, expected_aqi, expected_cat in cases:
            res = calculate_cpcb_aqi({'PM2.5': pm25, 'PM10': 0.0, 'NO2': 0.0})
            self.assertAlmostEqual(res.aqi, expected_aqi, places=1)
            self.assertEqual(res.category, expected_cat)

    def test_exceeds_upper_breakpoint_flagged_cleanly(self):
        res = calculate_cpcb_aqi({'PM2.5': 650.0, 'PM10': 100.0, 'NO2': 40.0})
        self.assertEqual(res.aqi, 500.0)
        self.assertTrue(res.exceeds_published_range)
        self.assertEqual(res.category, 'Severe')

    def test_negative_nan_inf_rejection(self):
        for bad in (-0.1, -50, float('nan'), float('inf'), float('-inf')):
            with self.assertRaises(ValueError):
                validate_concentration(bad, 'PM2.5')
            with self.assertRaises(ValueError):
                calculate_cpcb_aqi({'PM2.5': bad, 'PM10': 20.0, 'NO2': 10.0})

    def test_co_unit_conversion(self):
        self.assertAlmostEqual(co_ug_m3_to_mg_m3(1000.0), 1.0, places=4)
        self.assertAlmostEqual(co_ug_m3_to_mg_m3(461.0), 0.461, places=4)

    def test_averaging_window_and_minimum_pollutant_rules(self):
        now = datetime(2026, 12, 22, 14, 0, tzinfo=IST)
        # Only 10 hours available -> insufficient for 16/24h CPCB rule
        short_series = [
            {'timestamp': now - timedelta(hours=i), 'PM2.5': 80.0, 'PM10': 120.0, 'NO2': 40.0}
            for i in range(10)
        ]
        res_short = calculate_cpcb_aqi_from_hourly_series(short_series, reference_time=now)
        self.assertFalse(res_short.is_official_compliant)
        self.assertIsNone(res_short.aqi)

        # 20 hours available for 3 pollutants incl. PM2.5 -> compliant!
        good_series = [
            {'timestamp': now - timedelta(hours=i), 'PM2.5': 60.0, 'PM10': 90.0, 'NO2': 40.0}
            for i in range(20)
        ]
        res_ok = calculate_cpcb_aqi_from_hourly_series(good_series, reference_time=now)
        self.assertTrue(res_ok.is_official_compliant)
        self.assertEqual(res_ok.calculation_mode, 'official_cpcb')
        self.assertAlmostEqual(res_ok.aqi, 100.0, places=1)

        # Gases only without PM2.5/PM10 -> cannot be official CPCB AQI
        gases_only = [
            {'timestamp': now - timedelta(hours=i), 'NO2': 40.0, 'SO2': 20.0, 'O3': 50.0}
            for i in range(20)
        ]
        res_no_pm = calculate_cpcb_aqi_from_hourly_series(gases_only, reference_time=now)
        self.assertFalse(res_no_pm.is_official_compliant)

        # Instantaneous mode is clearly flagged non-official
        inst = calculate_cpcb_aqi({'PM2.5': 75.0, 'PM10': 90.0, 'NO2': 30.0}, is_time_averaged=False)
        self.assertFalse(inst.is_official_compliant)
        self.assertEqual(inst.calculation_mode, 'instantaneous_estimate')

    def test_us_epa_2024_separate_from_cpcb(self):
        # PM2.5 = 25 ug/m3 is Good in CPCB (<=30) but Moderate in US EPA (>9.0)
        cpcb = calculate_cpcb_aqi({'PM2.5': 25.0, 'PM10': 40.0, 'NO2': 20.0})
        us = calculate_us_aqi({'PM2.5': 25.0, 'PM10': 40.0, 'NO2': 20.0})
        self.assertEqual(cpcb.category, 'Good')
        self.assertEqual(us.category, 'Moderate')
        self.assertEqual(classify_us_aqi(125)['label'], 'Unhealthy for Sensitive Groups')
        self.assertEqual(classify_cpcb_aqi(125)['label'], 'Moderately Polluted')

    def test_cpcb_worked_examples_and_max_8h_in_24h(self):
        # Worked example 1: PM2.5 = 75 -> (60..90 -> 100..200) -> midpoint 150.0
        r1 = calculate_cpcb_aqi({'PM2.5': 75.0, 'PM10': 50.0, 'NO2': 20.0})
        self.assertAlmostEqual(r1.aqi, 150.0, places=1)
        self.assertEqual(r1.dominant_pollutant, 'PM2.5')

        # Worked example 2: CO = 15 mg/m3 -> (10..17 -> 200..300) -> ~271.4
        r2 = calculate_cpcb_aqi({'PM2.5': 20.0, 'PM10': 30.0, 'CO': 15.0})
        self.assertAlmostEqual(r2.aqi, 271.4, places=1)
        self.assertEqual(r2.dominant_pollutant, 'CO')
        self.assertEqual(r2.category, 'Poor')

        # Daily 24h max-8h rule for O3: peak 8h spike earlier in 24h must govern daily AQI
        now = datetime(2026, 12, 22, 23, 0, tzinfo=IST)
        series = []
        for i in range(24):
            ts = now - timedelta(hours=23 - i)
            # Peak O3 (168 ug/m3 -> AQI 200) during midday hours 10..17, low afterwards
            o3_val = 168.0 if 10 <= ts.hour <= 17 else 30.0
            series.append({'timestamp': ts, 'PM2.5': 20.0, 'PM10': 30.0, 'O3': o3_val})
        nowcast = calculate_cpcb_aqi_from_hourly_series(series, reference_time=now, use_max_8h_in_24h=False)
        daily = calculate_cpcb_aqi_from_hourly_series(series, reference_time=now, use_max_8h_in_24h=True)
        self.assertLess(nowcast.aqi, 70.0)
        self.assertAlmostEqual(daily.aqi, 200.0, places=1)
