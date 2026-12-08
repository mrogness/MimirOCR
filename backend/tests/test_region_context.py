"""Preserve region detail, extraction offsets, and bounded model input sizes."""
from types import SimpleNamespace

from PIL import Image
import pytest

from backend.workers.segmenter.region_context import MAX_REGION_MODEL_PIXELS, add_region_context, region_canvas_size


@pytest.mark.parametrize("specs,expected_size", [
    ([(1, 3, 1800, 0)], (232, 1800)),
    ([(1, 3, 0, 1800)], (1800, 132)),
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


def test_newspaper_paragraph_retains_native_scale_instead_of_full_page_height():
    """Regress a 537x674 selection previously reduced to about 165x208 model pixels."""
    model = SimpleNamespace(seg_models=[SimpleNamespace(input=(1, 3, 1800, 0))])
    image = Image.new("RGB", (537, 674), "black")
    canvas = add_region_context(image, (4125, 5809), model, 16)
    assert canvas.size == (569, 1800)
    assert canvas.crop((16, 16, 553, 690)).tobytes() == image.tobytes()
    assert 1800 / canvas.height == 1  # Model receives the paragraph at native scale.


@pytest.mark.parametrize("fixed_axis", ["height", "width"])
@pytest.mark.parametrize("region_size", [(4000, 20), (4000, 6000), (20, 20)])
def test_extreme_regions_bound_resized_model_area_without_cutting_source(fixed_axis, region_size):
    """Budget wide headings and long columns, including the transposed-model case."""
    spec = (1, 3, 1800, 0) if fixed_axis == "height" else (1, 3, 0, 1800)
    region = region_size if fixed_axis == "height" else region_size[::-1]
    page = (4125, 5809) if fixed_axis == "height" else (5809, 4125)
    model = SimpleNamespace(seg_models=[SimpleNamespace(input=spec)])
    width, height = region_canvas_size(region, page, model, 16)
    assert width >= region[0] + 32 and height >= region[1] + 32
    scale = 1800 / (height if fixed_axis == "height" else width)
    assert scale <= 1
    assert width * height * scale ** 2 <= MAX_REGION_MODEL_PIXELS


def test_small_source_page_retains_existing_scale_and_unknown_models_keep_context():
    """Do not change existing small-page behavior or guess custom-model resizing."""
    model = SimpleNamespace(seg_models=[SimpleNamespace(input=(1, 3, 1800, 0))])
    assert region_canvas_size((360, 30), (400, 600), model, 16) == (392, 632)
    assert region_canvas_size((537, 674), (4125, 5809), object(), 16) == (4157, 5841)
