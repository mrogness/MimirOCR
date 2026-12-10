"""Kraken 7 adapter regressions; no ML libraries or model downloads required."""
from dataclasses import dataclass, field
from pathlib import Path
import sys
from types import ModuleType, SimpleNamespace

from PIL import Image
import pytest

from backend.domain.page import Page
from backend.domain.project_config import ProjectConfig
from backend.workers.protocol import decode, encode
from backend.workers.segmenter import engine


@dataclass
class BaselineLine:
    id: str
    boundary: list
    baseline: list = field(default_factory=list)
    tags: dict = field(default_factory=dict)
    regions: list = field(default_factory=list)


@dataclass
class Region:
    id: str
    boundary: list


@dataclass
class Segmentation:
    lines: list = field(default_factory=list)
    regions: dict = field(default_factory=dict)
    line_orders: list = field(default_factory=list)


def line(identifier, x, y):
    return BaselineLine(
        id=identifier,
        boundary=[(x, y), (x + 20, y), (x + 20, y + 10), (x, y + 10)],
        baseline=[(x, y + 8), (x + 20, y + 8)],
        tags={"type": [{"type": "default"}]},
        regions=["text-region"],
    )


@pytest.fixture
def kraken_api(monkeypatch):
    """Model-free stand-ins for the public APIs used by the engine."""
    modules = {}
    for name in ("kraken", "kraken.configs", "kraken.containers", "kraken.tasks",
                 "kraken.ketos", "kraken.ketos.util", "kraken.lib", "kraken.lib.segmentation"):
        module = ModuleType(name)
        modules[name] = module
        monkeypatch.setitem(sys.modules, name, module)

    modules["kraken.containers"].Segmentation = Segmentation
    modules["kraken.configs"].SegmentationInferenceConfig = SimpleNamespace

    def to_ptl_device(device):
        if device in ("cpu", "mps", "auto"):
            return device, "auto"
        if device.startswith("cuda:"):
            return "gpu", [int(device.split(":")[1])]
        raise ValueError(f"Invalid device: {device}")

    modules["kraken.ketos.util"].to_ptl_device = to_ptl_device
    return modules


@pytest.mark.parametrize("model_path", [None, "/models/test.safetensors"])
def test_load_default_or_explicit_model_once(kraken_api, monkeypatch, model_path):
    loaded = []
    model = object()

    def load_model(path):
        loaded.append(path)
        return model

    kraken_api["kraken.tasks"].SegmentationTaskModel = SimpleNamespace(load_model=load_model)
    monkeypatch.delenv("MIMIR_SEGMENTER_MODEL", raising=False)
    if model_path:
        monkeypatch.setenv("MIMIR_SEGMENTER_MODEL", model_path)
    assert engine.create_segmenter() is model
    assert loaded == [model_path]


def test_neural_order_is_applied_without_mutating_geometry_or_source_order():
    lines = [line("bottom", 10, 50), line("top", 10, 10), line("middle", 10, 30)]
    seg = Segmentation(lines=lines, line_orders=[[0, 1, 2], [1, 2, 0]])
    ordered = engine._ordered_segmentation(seg, strict=False)
    assert ordered.lines == [lines[1], lines[2], lines[0]]
    assert ordered.lines[0] is lines[1]
    assert ordered.line_orders == []
    assert seg.lines is lines
    assert seg.line_orders == [[0, 1, 2], [1, 2, 0]]


@pytest.mark.parametrize("order", [[0], [0, 0], [-1, 0], [0, 2]])
def test_invalid_neural_order_cannot_drop_or_duplicate_lines(order):
    seg = Segmentation(lines=[line("a", 0, 0), line("b", 0, 20)], line_orders=[order])
    with pytest.raises(ValueError, match="every line exactly once"):
        engine._ordered_segmentation(seg, strict=False)


def test_strict_order_handles_region_dataclasses_and_overrides_neural_order():
    lines = [line("left-bottom", 2, 30), line("right-top", 55, 2), line("left-top", 2, 2)]
    seg = Segmentation(
        lines=lines,
        regions={"text": [
            Region("right", [(50, 0), (90, 0), (90, 50), (50, 50)]),
            Region("left", [(0, 0), (40, 0), (40, 50), (0, 50)]),
        ]},
        line_orders=[[1, 0, 2]],
    )
    ordered = engine._ordered_segmentation(seg, strict=True)
    assert [item.id for item in ordered.lines] == ["left-top", "left-bottom", "right-top"]
    assert ordered.line_orders == []
    assert ordered.lines[0] is lines[2]


@pytest.mark.parametrize("lines", [[], [line("a", 0, 20), line("b", 0, 0)]])
def test_no_additional_order_preserves_kraken_order(lines):
    seg = Segmentation(lines=lines)
    assert engine._ordered_segmentation(seg, strict=False) is seg


@pytest.mark.parametrize("device,accelerator,devices", [
    ("cpu", "cpu", "auto"), ("mps", "mps", "auto"),
    ("cuda", "gpu", [0]), ("cuda:2", "gpu", [2]),
])
def test_segment_preserves_crops_geometry_and_metadata_across_ipc(
    kraken_api, monkeypatch, tmp_path, device, accelerator, devices,
):
    source = tmp_path / "page.png"
    Image.new("L", (100, 100), 255).save(source)
    config = ProjectConfig(temp_dir=str(tmp_path / "crops"), device=device)
    config.ingestion.binarization_threshold = 170
    config.segmentation.seg_raises_error = True
    monkeypatch.setenv("MIMIR_SEGMENTATION_THREADS", "3")
    lines = [line("bottom", 10, 40), line("top", 10, 10)]
    seg = Segmentation(lines=lines, line_orders=[[1, 0]])
    seen = []

    def predict(*, im, config):
        seen.append(config)
        assert im.getpixel((0, 0)) == 255
        return seg

    def extract_polygons(im, bounds):
        assert isinstance(bounds, Segmentation)
        assert im.mode == "L" and im.getpixel((0, 0)) == 0
        for item in bounds.lines:
            # Inverted extraction output: threshold boundaries exercise both
            # inversion and line binarization before Calamari receives a crop.
            crop = Image.new("L", (4, 1))
            crop.putdata([255, 86, 85, 0])
            yield crop, item

    kraken_api["kraken.lib.segmentation"].extract_polygons = extract_polygons
    page = Page(id="page-1", page_number=7, image_path=str(source), width=100, height=100)
    result = engine.segment(page, config, SimpleNamespace(predict=predict))
    assert (result.id, result.page_number, result.image_path) == ("page-1", 7, str(source))
    assert len(seen) == 1
    assert (seen[0].accelerator, seen[0].device) == (accelerator, devices)
    assert seen[0].num_threads == 3 and seen[0].raise_on_error is True
    assert [item.id for item in result.lines] == ["page-1_line_1", "page-1_line_2"]
    assert result.lines[0].bbox == {"x_min": 10, "y_min": 10, "x_max": 30, "y_max": 20}
    for index, item in enumerate(result.lines, start=1):
        assert item.baseline_info["source_order"] == index
        assert item.baseline_info["baseline"]
        assert item.baseline_info["tags"] == {"type": [{"type": "default"}]}
        assert item.baseline_info["regions"] == ["text-region"]
        assert Path(item.image_path).name == f"{index:06d}.png"
        with Image.open(item.image_path) as crop:
            assert crop.mode == "1"
            assert [crop.getpixel((x, 0)) for x in range(4)] == [0, 0, 0, 255]
    restored = Page.model_validate(decode(encode({"version": 1, "page": result.model_dump()}))["page"])
    assert restored.lines[0].baseline_info["id"] == "top"
    assert restored.lines[0].baseline_info["boundary"] == [[10, 10], [30, 10], [30, 20], [10, 20]]
    assert [item.id for item in restored.ordered_lines()] == [item.id for item in result.lines]
    assert result.metadata["segmentation"]["line_count"] == 2


def test_empty_page_and_wrong_payload_are_distinguished(kraken_api, tmp_path):
    source = tmp_path / "blank.png"
    Image.new("L", (40, 40), 255).save(source)
    kraken_api["kraken.lib.segmentation"].extract_polygons = lambda im, bounds: iter(())
    config = ProjectConfig(temp_dir=str(tmp_path / "crops"))
    page = Page(id="blank", page_number=0, image_path=str(source))
    result = engine.segment(page, config, SimpleNamespace(predict=lambda **_: Segmentation()))
    assert result.lines == []
    assert result.metadata["segmentation"]["line_count"] == 0
    with pytest.raises(TypeError, match="Kraken 7 must return Segmentation"):
        engine.segment(page, config, SimpleNamespace(predict=lambda **_: {"lines": []}))


def test_masked_pixels_are_used_for_both_detection_and_recognition_crops(kraken_api, tmp_path):
    from backend.domain.ocr_masks import OcrMasks

    source = tmp_path / "masked.png"
    Image.new("RGB", (100, 100), "black").save(source)
    config = ProjectConfig(temp_dir=str(tmp_path / "crops"))
    config.ingestion.page_masks = OcrMasks.model_validate({"default_mask": {
        "exclude": [{"x0": 0, "y0": 0, "x1": .5, "y1": 1}],
    }})
    seen = []

    def predict(*, im, config):
        seen.append(im)
        assert im.getpixel((10, 10)) == (255, 255, 255)
        assert im.getpixel((70, 10)) == (0, 0, 0)
        return Segmentation(lines=[line("crossing-mask", 10, 10)])

    def extract_polygons(im, bounds):
        assert im.getpixel((10, 10)) == 0  # inverted white mask
        assert im.getpixel((70, 10)) == 255
        yield im.crop((0, 0, 100, 20)), bounds.lines[0]

    kraken_api["kraken.lib.segmentation"].extract_polygons = extract_polygons
    page = Page(id="masked", page_number=0, image_path=str(source), width=100, height=100)
    result = engine.segment(page, config, SimpleNamespace(predict=predict))
    assert len(seen) == 1 and result.image_path == str(source)
    with Image.open(result.lines[0].image_path) as crop:
        assert crop.getpixel((10, 10)) == 255
        assert crop.getpixel((70, 10)) == 0
    with Image.open(source) as original:
        assert original.getpixel((10, 10)) == (0, 0, 0)


def test_fully_excluded_page_skips_inference(kraken_api, tmp_path):
    from backend.domain.ocr_masks import OcrMasks

    source = tmp_path / "excluded.png"
    Image.new("RGB", (20, 20), "black").save(source)
    config = ProjectConfig()
    config.ingestion.page_masks = OcrMasks.model_validate({"default_mask": {
        "exclude": [{"x0": 0, "y0": 0, "x1": 1, "y1": 1}],
    }})
    kraken_api["kraken.lib.segmentation"].extract_polygons = lambda *_: pytest.fail("must not extract")
    model = SimpleNamespace(predict=lambda **_: pytest.fail("must not infer"))
    page = Page(id="empty", page_number=0, image_path=str(source))
    assert engine.segment(page, config, model).lines == []


@pytest.mark.parametrize("layout", ["source-lines", "reading"])
@pytest.mark.parametrize("spread", ["single", "split-spread"])
def test_explicit_regions_keep_order_geometry_and_pdf_order(
    kraken_api, tmp_path, line_client, layout, spread,
):
    import fitz
    from backend.api.schemas import ExportPdfRequest
    from backend.domain.ocr_masks import OcrMasks
    from backend.exporting.pdf import build_pdf
    from backend.persistence import repository
    from backend.persistence.models import Project as DbProject

    source = tmp_path / "newspaper.png"
    Image.new("RGB", (200, 100), "black").save(source)
    config = ProjectConfig(temp_dir=str(tmp_path / "crops"))
    config.ingestion.page_masks = OcrMasks.model_validate({"default_mask": {"include": [
        {"x0": .6, "y0": .2, "x1": 1, "y1": 1},
        {"x0": 0, "y0": 0, "x1": .4, "y1": .8},
    ]}})
    seen = []

    def predict(*, im, config):
        seen.append(im.size)
        return Segmentation(lines=[line("bottom", 26, 56), line("top", 26, 26)], line_orders=[[1, 0]])

    def extract_polygons(im, bounds):
        for item in bounds.lines:
            x, y = item.boundary[0]
            yield im.crop((x, y, x + 20, y + 10)), item

    kraken_api["kraken.lib.segmentation"].extract_polygons = extract_polygons
    page = Page(id="ordered", page_number=0, image_path=str(source), width=200, height=100)
    model = SimpleNamespace(predict=predict, seg_models=[SimpleNamespace(input=(1, 3, 1800, 0))])
    result = engine.segment(page, config, model)
    assert seen == [(112, 132), (112, 132)]
    assert [item.baseline_info["text_region"] for item in result.lines] == [1, 1, 2, 2]
    assert [item.baseline_info["source_order"] for item in result.lines] == [1, 2, 3, 4]
    assert [item.bbox["x_min"] for item in result.lines] == [130, 130, 10, 10]
    assert [item.bbox["y_min"] for item in result.lines] == [30, 60, 10, 40]
    assert result.lines[0].baseline_info["baseline"] == [(130, 38), (150, 38)]
    expected = ["RightFirst", "RightSecond", "LeftFirst", "LeftSecond"]
    for item, text in zip(result.lines, expected):
        item.ocr_text = text
    assert result.text == "\n".join(expected)

    _, sessions = line_client
    with sessions() as db:
        project = db.get(DbProject, 1)
        repository.replace_project_pages_and_lines(db, project, [result])
        pages = repository.list_project_pages(db, 1)
        assert [row.text_region for row in sorted(pages[0].lines, key=lambda row: row.line_order)] == [1, 1, 2, 2]
        artifact = build_pdf("Newspaper", pages, ExportPdfRequest(layout_mode=layout, spread_mode=spread))
        with fitz.open(stream=artifact.buffer.getvalue(), filetype="pdf") as document:
            text = " ".join(page.get_text() for page in document)
            assert [text.index(word) for word in expected] == sorted(text.index(word) for word in expected)


@pytest.mark.parametrize("bad_geometry", [
    {"baseline": None}, {"baseline": []}, {"baseline": [(5, 5)]},
    {"baseline": [(5, 5), (8, 5)]}, {"baseline": [(5, 5), (5, 5)]},
    {"baseline": [(float("nan"), 5), (30, 5)]},
    {"boundary": None}, {"boundary": []}, {"boundary": [(1, 1), (2, 2)]},
    {"boundary": [(1, 1), (2, 2), (3, 3)]},
])
def test_invalid_detection_does_not_discard_later_lines(
    kraken_api, tmp_path, bad_geometry, caplog,
):
    from dataclasses import replace
    from backend.pipeline.artifacts import _page_payload

    source = tmp_path / "bad-line.png"
    Image.new("L", (100, 100), 0).save(source)
    bad = replace(line("bad", 5, 5), **bad_geometry)
    good = line("good", 10, 40)
    seen = []

    def extractor(image, bounds):
        assert len(bounds.lines) == 1
        seen.append(bounds.lines[0].id)
        yield image.crop((10, 40, 30, 50)), bounds.lines[0]

    kraken_api["kraken.lib.segmentation"].extract_polygons = extractor
    page = Page(id="bad-lines", page_number=2, image_path=str(source), width=100, height=100)
    config = ProjectConfig(temp_dir=str(tmp_path / "lines"))
    result = engine.segment(page, config, SimpleNamespace(predict=lambda **_: Segmentation(lines=[bad, good])))
    assert seen == ["good"]
    assert len(result.lines) == 1
    assert result.lines[0].baseline_info["id"] == "good"
    assert result.lines[0].baseline_info["source_order"] == 1
    assert result.metadata["segmentation"]["skipped_line_count"] == 1
    assert result.metadata["segmentation"]["skipped_lines"][0]["line_id"] == "bad"
    assert _page_payload(result)["segmentation"]["skipped_line_count"] == 1
    assert "Page 3" in caplog.text and "bad" in caplog.text


@pytest.mark.parametrize("failure", ["Baseline length below minimum 5px", "unexpected extractor bug"])
def test_extractor_geometry_error_is_isolated_but_unexpected_errors_propagate(
    kraken_api, tmp_path, failure,
):
    source = tmp_path / "extraction.png"
    Image.new("L", (100, 100), 0).save(source)
    detections = [line("first", 10, 5), line("broken", 10, 25), line("last", 10, 45)]
    calls = []

    def extractor(image, bounds):
        for detection in bounds.lines:
            calls.append(detection.id)
            if detection.id == "broken":
                raise ValueError(failure)
            yield image.crop((10, 5, 30, 15)), detection

    kraken_api["kraken.lib.segmentation"].extract_polygons = extractor
    page = Page(id="extract", page_number=0, image_path=str(source))
    config = ProjectConfig(temp_dir=str(tmp_path / "lines"))
    model = SimpleNamespace(predict=lambda **_: Segmentation(lines=detections))
    if failure == "unexpected extractor bug":
        with pytest.raises(ValueError, match=failure):
            engine.segment(page, config, model)
        assert calls == ["first", "broken"]
    else:
        result = engine.segment(page, config, model)
        assert calls == ["first", "broken", "last"]
        assert [item.baseline_info["id"] for item in result.lines] == ["first", "last"]
        assert result.metadata["segmentation"]["skipped_line_count"] == 1


def test_strict_extraction_reports_page_and_region_for_invalid_geometry(kraken_api, tmp_path):
    source = tmp_path / "strict.png"
    Image.new("L", (100, 100), 0).save(source)
    bad = line("short", 10, 10)
    bad.baseline = [(10, 18), (12, 18)]
    kraken_api["kraken.lib.segmentation"].extract_polygons = lambda *_: pytest.fail("must validate first")
    config = ProjectConfig(temp_dir=str(tmp_path / "lines"))
    config.segmentation.seg_raises_error = True
    page = Page(id="strict", page_number=3, image_path=str(source))
    with pytest.raises(ValueError, match="Page 4, region full page, line short: Baseline length"):
        engine.segment(page, config, SimpleNamespace(predict=lambda **_: Segmentation(lines=[bad])))


def test_padding_clip_keeps_translated_geometry_inside_original_region():
    from backend.workers.segmenter.extraction import prepare_line

    raw = BaselineLine(id="edge", baseline=[(0, 25), (111, 25)],
                       boundary=[(0, 10), (112, 10), (112, 45), (0, 45)])
    prepared = prepare_line(raw, (16, 16, 96, 96))
    translated = engine._translate_line(prepared, 120 - 16, 20 - 16)
    assert translated.baseline == [(120, 29), (199, 29)]
    assert translated.boundary == [(120, 20), (199, 20), (199, 49), (120, 49)]
    assert raw.baseline == [(0, 25), (111, 25)]


def test_bbox_geometry_and_exact_five_pixel_baselines_remain_supported():
    from backend.workers.segmenter.extraction import prepare_line

    @dataclass
    class BBoxLine:
        bbox: tuple

    assert prepare_line(BBoxLine((-1, 2, 30, 40)), (0, 0, 20, 20)).bbox == (0, 2, 19, 19)
    detection = line("five", 5, 5)
    detection.baseline = [(5, 13), (10, 13)]
    assert prepare_line(detection, (0, 0, 100, 100)).baseline == [(5, 13), (10, 13)]


def test_three_regions_on_first_page_keep_page_scale_and_leave_other_pages_unchanged(kraken_api, tmp_path, caplog):
    """A short heading above two columns must not become an enormous 1800px-tall crop."""
    from backend.domain.ocr_masks import OcrMasks
    from backend.pipeline.artifacts import _page_payload

    source = tmp_path / "three-page-source.png"
    Image.new("RGB", (400, 600), "black").save(source)
    config = ProjectConfig(temp_dir=str(tmp_path / "crops"))
    config.ingestion.page_masks = OcrMasks.model_validate({"pages": {"1": {"include": [
        {"x0": .05, "y0": .05, "x1": .95, "y1": .1},
        {"x0": .05, "y0": .2, "x1": .45, "y1": .95},
        {"x0": .55, "y0": .2, "x1": .95, "y1": .95},
    ]}}})
    seen = []

    def predict(*, im, config):
        seen.append(im.size)
        # The default model fixes input height at 1800; bound the resulting width.
        assert 1800 * im.width / im.height <= 1200
        return Segmentation(lines=[line("valid", 26, 26)])

    def extractor(image, bounds):
        for detection in bounds.lines:
            yield image.crop((26, 26, 46, 36)), detection

    kraken_api["kraken.lib.segmentation"].extract_polygons = extractor
    model = SimpleNamespace(predict=predict, seg_models=[SimpleNamespace(input=(1, 3, 1800, 0))])
    caplog.set_level("INFO", logger=engine.__name__)
    results = [engine.segment(Page(id=f"page-{number}", page_number=number, image_path=str(source)), config, model)
               for number in range(3)]
    assert seen == [(392, 632), (192, 632), (191, 632), (400, 600), (400, 600)]
    assert [len(page.lines) for page in results] == [3, 1, 1]
    assert [item.baseline_info["text_region"] for item in results[0].lines] == [1, 2, 3]
    assert all("text_region" not in page.lines[0].baseline_info for page in results[1:])
    first = results[0].lines[0]
    assert first.bbox == {"x_min": 30, "y_min": 40, "x_max": 50, "y_max": 50}
    timings = _page_payload(results[0])["segmentation"]["region_timings"]
    assert [entry["canvas_size"] for entry in timings] == [list(size) for size in seen[:3]]
    assert all(entry["inference_seconds"] >= 0 and entry["extraction_seconds"] >= 0 for entry in timings)
    assert "Page 1, region 1: starting prediction" in caplog.text
    assert "Page 1, region 3: extracted 1 lines" in caplog.text


def test_newspaper_selection_uses_bounded_context_and_keeps_page_geometry(kraken_api, tmp_path):
    """Exercise the recorded 537x674 paragraph selection through detection and extraction."""
    from backend.domain.ocr_masks import OcrMasks

    source = tmp_path / "newspaper.png"
    Image.new("RGB", (4125, 5809), "black").save(source)
    config = ProjectConfig(temp_dir=str(tmp_path / "crops"))
    config.ingestion.page_masks = OcrMasks.model_validate({"pages": {"1": {"include": [{
        "x0": 0.17381937531110006, "y0": 0.17446444346289752,
        "x1": 0.3042461268043803, "y1": 0.2906953953180212,
    }]}}})

    def predict(*, im, config):
        assert im.size == (569, 1800)
        assert im.getpixel((16, 16)) == (0, 0, 0)
        assert im.getpixel((16, 690)) == (255, 255, 255)
        return Segmentation(lines=[line("valid", 26, 26)])

    def extractor(image, bounds):
        yield image.crop((26, 26, 46, 36)), bounds.lines[0]

    kraken_api["kraken.lib.segmentation"].extract_polygons = extractor
    model = SimpleNamespace(predict=predict, seg_models=[SimpleNamespace(input=(1, 3, 1800, 0))])
    result = engine.segment(Page(id="page-0", page_number=0, image_path=str(source)), config, model)
    assert result.lines[0].bbox == {"x_min": 728, "y_min": 1024, "x_max": 748, "y_max": 1034}
    assert result.lines[0].baseline_info["text_region"] == 1
    assert result.metadata["segmentation"]["region_timings"][0]["canvas_size"] == [569, 1800]
