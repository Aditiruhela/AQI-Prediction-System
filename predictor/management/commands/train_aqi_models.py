from datetime import datetime
from django.core.management.base import BaseCommand
from django.db import transaction

from predictor.ml.training.train_forecaster import train_and_evaluate_pipeline
from predictor.models import DataSource, ModelEvaluation, ModelVersion


class Command(BaseCommand):
    help = 'Train, compare baselines, evaluate, and register multi-horizon local ML AQI forecasting models.'

    def handle(self, *args, **options):
        self.stdout.write('Training & evaluating multi-horizon AQI forecasting pipeline...')
        meta = train_and_evaluate_pipeline()

        with transaction.atomic():
            DataSource.objects.update_or_create(
                code='local_ml',
                defaults={
                    'name': 'BreatheIQ Local ML Forecaster',
                    'source_type': 'local_ml_forecast',
                    'attribution': 'Trained locally on Open-Meteo CAMS + ERA5 multi-year historical data.',
                    'license_info': 'MIT / CC-BY-4.0 source data',
                },
            )
            ModelVersion.objects.filter(is_active=True).update(is_active=False)
            mv = ModelVersion.objects.create(
                version_tag=meta['version_tag'],
                algorithm='Per-Horizon Selected (HistGradientBoosting / Ridge / RF / Baseline)',
                target_name='cpcb_aqi',
                horizons_hours=meta['horizons_hours'],
                feature_schema=meta['feature_columns'],
                dataset_coverage=meta['dataset_coverage'],
                artifact_path=meta['artifact_file'],
                library_versions=meta['library_versions'],
                known_limitations='\n'.join(meta['known_limitations']),
                is_active=True,
                trained_at=datetime.fromisoformat(meta['trained_at']),
            )

            eval_objs = []
            for h_str, h_info in meta['horizons'].items():
                h = int(h_str)
                ov = h_info['test_metrics']['overall']
                eval_objs.append(
                    ModelEvaluation(
                        model_version=mv,
                        horizon_hours=h,
                        split_name='test',
                        city_scope='ALL',
                        category_scope='ALL',
                        mae=ov['mae'],
                        rmse=ov['rmse'],
                        r2=ov['r2'],
                        persistence_mae=ov.get('persistence_mae'),
                        seasonal_naive_mae=ov.get('seasonal_naive_mae'),
                        skill_vs_persistence_pct=ov.get('skill_vs_persistence_pct'),
                        residual_q10=h_info.get('residual_q10'),
                        residual_q90=h_info.get('residual_q90'),
                        sample_count=ov.get('sample_count', 0),
                        inference_latency_ms=h_info.get('inference_latency_ms'),
                    )
                )
                for city_name, cm in h_info['test_metrics']['by_city'].items():
                    eval_objs.append(
                        ModelEvaluation(
                            model_version=mv,
                            horizon_hours=h,
                            split_name='test',
                            city_scope=city_name,
                            category_scope='ALL',
                            mae=cm['mae'],
                            rmse=cm['rmse'],
                            r2=cm['r2'],
                            persistence_mae=cm.get('persistence_mae'),
                            seasonal_naive_mae=cm.get('seasonal_naive_mae'),
                            skill_vs_persistence_pct=cm.get('skill_vs_persistence_pct'),
                            sample_count=cm.get('sample_count', 0),
                        )
                    )
            ModelEvaluation.objects.bulk_create(eval_objs)

        self.stdout.write(
            self.style.SUCCESS(
                f'Model {meta["version_tag"]} trained & registered ({meta["artifact_size_kb"]} KB).'
            )
        )
