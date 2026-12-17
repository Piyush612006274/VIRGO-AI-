import io
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image

from virgo.capabilities import vision


def test_prepare_normalizes_and_resizes(tmp_path):
    source = tmp_path / 'image.png'
    Image.new('RGBA', (2500, 100), (255, 0, 0, 255)).save(source)
    with Image.open(io.BytesIO(vision.prepare_image(source))) as image:
        assert image.format == 'JPEG'
        assert image.size == (2048, 82)
        assert image.mode == 'RGB'


def test_invalid_and_oversized_images_are_reported(tmp_path):
    source = tmp_path / 'bad.png'
    source.write_bytes(b'not an image')
    assert not vision.analyze_image(source, 'describe')['ok']
    source.write_bytes(b'x' * (vision.MAX_BYTES + 1))
    assert '8 MB' in vision.analyze_image(source, 'describe')['message']


def test_vision_reports_missing_local_model(tmp_path):
    source = tmp_path / 'image.png'
    Image.new('RGB', (10, 10), 'red').save(source)
    result = vision.analyze_image(source, 'What color?')
    assert result == {'ok': False, 'message': 'Local image understanding is not configured.'}
