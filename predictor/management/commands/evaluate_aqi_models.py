import json
from pathlib import Path
from django.conf import settings
from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = 'Display recorded evaluation metrics and baseline comparisons for the trained ML artifacts.'

    def handle(self, *args, **options):
        meta_path = Path(settings.ML_ARTIFACTS_DIR) / 'model_metadata.json'
        if not meta_path.exists():
            self.stderr.write('No trained model_metadata.json found. Run train_aqi_models first.')
            return
        meta = json.loads(meta_path.read_text(encoding='utf-8'))
        summary = {
            'version_tag': meta['version_tag'],
            'trained_at': meta['trained_at'],
            'artifact_size_kb': meta['artifact_size_kb'],
            'horizons': {
                h: {
                    'selected_model': info['selected_model'],
                    'beats_baselines': info['beats_baselines'],
                    'test_overall': info['test_metrics']['overall'],
                    'inference_latency_ms': info['inference_latency_ms'],
                }
                for h, info in meta['horizons'].items()
            },
        }
        self.stdout.write(json.dumps(summary, indent=2))
