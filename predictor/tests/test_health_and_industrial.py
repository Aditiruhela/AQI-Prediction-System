from django.test import SimpleTestCase

from predictor.services.health_risk_service import assess_personalized_health_risk
from predictor.services.industrial_analysis_service import analyze_industrial_exposure


class HealthAndIndustrialTests(SimpleTestCase):
    def test_health_assessment_never_diagnoses_or_fabricates_percentages(self):
        res = assess_personalized_health_risk(
            current_aqi=240.0,
            forecast_peak_aqi=280.0,
            dominant_pollutant='PM2.5',
            pollutants={'PM2.5': 102.0},
            profile={
                'age_group': 'older_adult',
                'has_asthma': True,
                'has_cardiovascular_condition': True,
                'daily_outdoor_hours': 5,
                'activity_level': 'vigorous',
                'symptoms': ['mild_cough'],
            },
        )
        serialized = str(res)
        self.assertNotIn('You have asthma', serialized)
        self.assertNotIn('You have bronchitis', serialized)
        self.assertNotIn('You have lung cancer', serialized)
        self.assertNotIn('85%', serialized)
        self.assertIn('High', res['risk_tier'])
        self.assertTrue(len(res['explanations']) >= 4)
        self.assertEqual(len(res['group_recommendations']), 7)
        self.assertTrue(res['group_recommendations']['respiratory_conditions']['is_relevant_to_user'])

    def test_severe_symptoms_prevent_false_reassurance_at_low_aqi(self):
        res = assess_personalized_health_risk(
            current_aqi=25.0,
            dominant_pollutant='PM2.5',
            profile={'symptoms': ['chest_pain']},
        )
        self.assertTrue(res['severe_symptom_alert']['triggered'])
        self.assertEqual(res['risk_tier'], 'Urgent Symptom Evaluation Recommended')

    def test_industrial_analysis_does_not_alter_ambient_aqi(self):
        ambient = {
            'open_meteo': {
                'provider_name': 'Open-Meteo',
                'observed_at': '2026-12-22T14:00:00+05:30',
                'cpcb_aqi_result': {'aqi': 142.0, 'category': 'Moderately Polluted', 'color': '#f59e0b', 'dominant_pollutant': 'PM2.5'},
                'pollutants': {'PM2.5': 72.0},
                'hourly': [],
            },
            'cpcb_station': None,
        }
        a_cement = analyze_industrial_exposure(industry_type='Cement', ambient_context=ambient)
        a_textile = analyze_industrial_exposure(industry_type='Textile', ambient_context=ambient)
        self.assertEqual(a_cement['ambient_summary']['cpcb_aqi'], a_textile['ambient_summary']['cpcb_aqi'])
        self.assertNotEqual(a_cement['industry_profile']['label'], a_textile['industry_profile']['label'])

        manual = analyze_industrial_exposure(
            industry_type='Steel',
            ambient_context=ambient,
            manual_pollutants={'PM2.5': 95.0, 'PM10': 180.0, 'NO2': 50.0},
        )
        self.assertIsNotNone(manual['manual_analysis'])
        self.assertEqual(manual['manual_analysis']['cpcb_category'], 'Poor')
