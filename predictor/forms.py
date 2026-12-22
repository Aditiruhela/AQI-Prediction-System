"""Validated Django forms for BreatheIQ inputs (rejects negative/NaN/Inf/oversized inputs)."""

from __future__ import annotations

import math

from django import forms

from predictor.services.industrial_analysis_service import get_industry_choices


def _validate_non_negative_float(value):
    if value is None:
        return None
    if math.isnan(value) or math.isinf(value):
        raise forms.ValidationError('Value must be a finite number.')
    if value < 0:
        raise forms.ValidationError('Concentration cannot be negative.')
    if value > 50000:
        raise forms.ValidationError('Value exceeds realistic ambient measurement limits.')
    return value


class CitySearchForm(forms.Form):
    city = forms.CharField(
        max_length=100,
        min_length=2,
        required=True,
        widget=forms.TextInput(attrs={'placeholder': 'Search any Indian city or district (e.g. Mathura, Delhi)'}),
    )
    lat = forms.FloatField(required=False, widget=forms.HiddenInput())
    lon = forms.FloatField(required=False, widget=forms.HiddenInput())
    state = forms.CharField(max_length=120, required=False, widget=forms.HiddenInput())

    def clean_city(self):
        return ' '.join(self.cleaned_data['city'].strip().split())


class HealthAssessmentForm(forms.Form):
    AGE_CHOICES = [
        ('adult', 'Adult (18–64 years)'),
        ('child', 'Child / Adolescent (< 18 years)'),
        ('older_adult', 'Older Adult (65+ years)'),
    ]
    SMOKING_CHOICES = [
        ('never', 'Non-smoker / No regular smoke exposure'),
        ('former', 'Former smoker'),
        ('regular_secondhand', 'Regular secondhand smoke exposure'),
        ('current', 'Current smoker'),
    ]
    OCCUPATION_CHOICES = [
        ('indoor', 'Mostly indoor / office / home'),
        ('mixed', 'Mixed indoor & commuting'),
        ('outdoor', 'Outdoor worker (delivery, traffic, construction, agriculture)'),
        ('industrial', 'Industrial / factory / plant worker'),
    ]
    ACTIVITY_CHOICES = [
        ('sedentary', 'Light / Rest'),
        ('moderate', 'Moderate walking / daily travel'),
        ('vigorous', 'Vigorous outdoor exercise / heavy labor'),
    ]
    SYMPTOM_CHOICES = [
        ('mild_cough', 'Mild cough or throat irritation'),
        ('eye_nose_irritation', 'Watery eyes or nasal irritation'),
        ('fatigue_headache', 'Headache or fatigue outdoors'),
        ('chest_pain', 'Chest pain or pressure'),
        ('shortness_of_breath_rest', 'Shortness of breath at rest'),
        ('severe_wheezing', 'Severe wheezing'),
        ('dizziness_confusion', 'Dizziness or confusion'),
    ]

    city = forms.CharField(max_length=100, min_length=2, required=False, initial='Delhi')
    lat = forms.FloatField(required=False, widget=forms.HiddenInput())
    lon = forms.FloatField(required=False, widget=forms.HiddenInput())
    state = forms.CharField(max_length=120, required=False, widget=forms.HiddenInput())

    age_group = forms.ChoiceField(choices=AGE_CHOICES, initial='adult', required=False)
    has_asthma = forms.BooleanField(required=False, label='Existing asthma')
    has_respiratory_condition = forms.BooleanField(required=False, label='Other chronic respiratory condition (COPD, chronic bronchitis)')
    has_cardiovascular_condition = forms.BooleanField(required=False, label='Existing cardiovascular condition')
    smoking_status = forms.ChoiceField(choices=SMOKING_CHOICES, initial='never', required=False)
    daily_outdoor_hours = forms.FloatField(min_value=0.0, max_value=24.0, initial=2.0, required=False)
    industrial_working_hours = forms.FloatField(min_value=0.0, max_value=24.0, initial=0.0, required=False)
    occupational_exposure = forms.ChoiceField(choices=OCCUPATION_CHOICES, initial='mixed', required=False)
    activity_level = forms.ChoiceField(choices=ACTIVITY_CHOICES, initial='moderate', required=False)
    symptoms = forms.MultipleChoiceField(
        choices=SYMPTOM_CHOICES,
        required=False,
        widget=forms.CheckboxSelectMultiple,
    )

    # Optional manual override concentrations (in case user enters measured readings)
    manual_aqi = forms.FloatField(required=False, min_value=0.0, max_value=500.0)

    def clean_age_group(self):
        return self.cleaned_data.get('age_group') or 'adult'

    def clean_smoking_status(self):
        return self.cleaned_data.get('smoking_status') or 'never'

    def clean_daily_outdoor_hours(self):
        val = self.cleaned_data.get('daily_outdoor_hours')
        return 0.0 if val is None else val

    def clean_industrial_working_hours(self):
        val = self.cleaned_data.get('industrial_working_hours')
        return 0.0 if val is None else val

    def clean_occupational_exposure(self):
        return self.cleaned_data.get('occupational_exposure') or 'mixed'

    def clean_activity_level(self):
        return self.cleaned_data.get('activity_level') or 'moderate'


class IndustrialAnalysisForm(forms.Form):
    city = forms.CharField(max_length=100, min_length=2, required=False, initial='Delhi')
    lat = forms.FloatField(required=False, widget=forms.HiddenInput())
    lon = forms.FloatField(required=False, widget=forms.HiddenInput())
    state = forms.CharField(max_length=120, required=False, widget=forms.HiddenInput())

    industry_type = forms.ChoiceField(choices=get_industry_choices)
    exposure_hours = forms.FloatField(min_value=0.5, max_value=24.0, initial=8.0)

    # Optional manual measured pollutant concentrations
    pm25 = forms.FloatField(required=False, label='PM2.5 (µg/m³)', validators=[_validate_non_negative_float])
    pm10 = forms.FloatField(required=False, label='PM10 (µg/m³)', validators=[_validate_non_negative_float])
    no2 = forms.FloatField(required=False, label='NO₂ (µg/m³)', validators=[_validate_non_negative_float])
    so2 = forms.FloatField(required=False, label='SO₂ (µg/m³)', validators=[_validate_non_negative_float])
    co = forms.FloatField(required=False, label='CO (mg/m³)', validators=[_validate_non_negative_float])
    o3 = forms.FloatField(required=False, label='O₃ (µg/m³)', validators=[_validate_non_negative_float])


class ContactForm(forms.Form):
    name = forms.CharField(max_length=120, min_length=2, required=True)
    email = forms.EmailField(required=True)
    subject = forms.CharField(max_length=200, required=False)
    message = forms.CharField(max_length=2000, min_length=5, required=True, widget=forms.Textarea)
