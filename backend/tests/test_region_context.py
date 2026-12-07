"""Preserve OCR crop pixels and page-scale context across supported input shapes."""
from types import SimpleNamespace

from PIL import Image
import pytest

from backend.workers.segmenter.region_context import add_region_context


@pytest.mark.parametrize("specs,expected_size", [
    ([(1, 3, 1800, 0)], (232, 3632)),
    ([(1, 3, 0, 1800)], (2432, 132)),
    ([(1, 3, 1800, 1200)], (2432, 3632)),
    ([(1, 3, 0, 0)], (232, 132)),
    ([(1, 3, 1800, 0), (1, 3, 0, 1200)], (2432, 3632)),
    ([None], (2432, 3632)),
    ([], (2432, 3632)),
])
def test_context_keeps_crop_pixels_offsets_and_model_specs(specs, expected_size):
    model = SimpleNamespace(seg_models=[SimpleNamespace(input=spec) for spec in specs])
    image = Image.new("RGB", (200, 100), "black")
    image.putpixel((199, 99), (100, 150, 200))
    canvas = add_region_context(image, (2400, 3600), model, 16)
    assert canvas.size == expected_size
    assert canvas.crop((16, 16, 216, 116)).tobytes() == image.tobytes()
    assert canvas.getpixel((0, 0)) == (255, 255, 255)
    assert canvas.getpixel((canvas.width - 1, canvas.height - 1)) == (255, 255, 255)
    assert [net.input for net in model.seg_models] == specs


def test_unknown_custom_model_retains_full_page_context_and_grayscale():
    canvas = add_region_context(Image.new("L", (20, 10), 42), (200, 300), object(), 16)
    assert canvas.size == (232, 332)
    assert canvas.mode == "L"
    assert canvas.getpixel((16, 16)) == 42
    assert canvas.getpixel((231, 331)) == 255
