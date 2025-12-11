# ocr/runner.py
import json
import logging
from pathlib import Path

from paddleocr import PaddleOCR
from PIL import Image

from page_utils import prepare_pages  # 之前已经有的函数

logger = logging.getLogger(__name__)

_ocr_engines: dict[str, PaddleOCR] = {}


def get_ocr_engine(lang: str = "ch") -> PaddleOCR:
    """
    根据 lang 生成/缓存对应的 PaddleOCR 实例。
    如果你用的是 paddlex 的 doc_ocr pipeline，这里可以按 lang 选择不同 config。
    """
    global _ocr_engines
    if lang in _ocr_engines:
        return _ocr_engines[lang]

    logger.info(f"Initializing PaddleOCR engine (lang={lang}) ...")

    # TODO: 如果你原来有特定的初始化方式，比如 paddlex_config=..., 就把这句改成你自己的。
    # 对 PaddleOCR 经典版本是：PaddleOCR(use_angle_cls=True, lang=lang)
    engine = PaddleOCR(
        use_angle_cls=True,
        lang=lang,  # 若你的版本不支持 lang 参数，可以先去掉这一行
    )

    _ocr_engines[lang] = engine
    return engine


def _items_from_pipeline_result(page_index: int, raw):
    """
    适配 PaddleOCR 3.x pipeline 的输出:
    raw: [Result, ...]
    Result.json 里大致是:
      {"res": {"rec_polys": [...], "rec_texts": [...], "rec_scores": [...], ...}}
    """
    items = []
    if not raw:
        logger.warning("Page %s: empty OCR result (pipeline)", page_index)
        return items

    first = raw[0]
    if not hasattr(first, "json"):
        logger.debug("Page %s: first element has no .json, skip pipeline parser", page_index)
        return items

    j = first.json
    if isinstance(j, dict) and "res" in j:
        j = j["res"]

    polys = j.get("rec_polys") or j.get("dt_polys") or []
    texts = j.get("rec_texts") or []
    scores = j.get("rec_scores") or [1.0] * len(texts)

    for i, (poly, txt, score) in enumerate(zip(polys, texts, scores)):
        if poly is None or txt is None:
            continue

        # poly 可能是 [[x,y], ...] 或 [x_min, y_min, x_max, y_max]
        if poly and isinstance(poly[0], (int, float)):
            # [x_min, y_min, x_max, y_max] -> 4 点
            x_min, y_min, x_max, y_max = poly
            bbox = [
                [float(x_min), float(y_min)],
                [float(x_max), float(y_min)],
                [float(x_max), float(y_max)],
                [float(x_min), float(y_max)],
            ]
        else:
            # [[x, y], ...] / numpy 转 list
            bbox = [[float(p[0]), float(p[1])] for p in poly]

        items.append(
            {
                "id": f"{page_index}_{i}",
                "page_index": page_index,
                "bbox": bbox,
                "text": str(txt),
                "confirmed_text": str(txt),  # 初始等于识别文本
                "score": float(score),
                "deleted": False,
            }
        )
    logger.info("Page %s: parsed %d items from pipeline result", page_index, len(items))
    return items


def _items_from_legacy_result(page_index: int, raw):
    """
    兼容老版 paddleocr 2.x 的输出:
      [[[x,y]...], (text, score)], ...
    """
    items = []
    if not raw:
        logger.warning("Page %s: empty OCR result (legacy)", page_index)
        return items

    # 有些版本会再包一层 [result]，这里做个展开
    if isinstance(raw[0], list) and raw and raw[0] and isinstance(raw[0][0], list) and len(raw) == 1:
        lines = raw[0]
    else:
        lines = raw

    for i, line in enumerate(lines):
        if not line or len(line) < 2:
            continue
        box = line[0]
        txt, score = line[1]
        bbox = [[float(p[0]), float(p[1])] for p in box]
        items.append(
            {
                "id": f"{page_index}_{i}",
                "page_index": page_index,
                "bbox": bbox,
                "text": str(txt),
                "confirmed_text": str(txt),  # 初始等于识别文本
                "score": float(score),
                "deleted": False,
            }
        )

    logger.info("Page %s: parsed %d items from legacy result", page_index, len(items))
    return items


def _convert_one_page(page: dict, raw):
    """把某一页的 OCR 原始输出转成统一 JSON 结构里的 page 对象"""
    page_index = page["page_index"]
    img_path = Path(page["image_path"])

    # 先尝试 3.x pipeline 解析，失败再回退到老格式
    items = _items_from_pipeline_result(page_index, raw)
    if not items and raw and isinstance(raw, list) and isinstance(raw[0], list):
        # 看起来像旧格式，再走一遍老解析
        items = _items_from_legacy_result(page_index, raw)

    # 加入图片宽高信息
    width, height = Image.open(img_path).size

    return {
        "page_index": page_index,
        "image_path": str(img_path),
        "width": width,
        "height": height,
        "items": items,
    }


def run_ocr(input_path: str, out_json: str | None = None, lang: str = "ch"):
    """
    对 input 做分页渲染，逐页跑 OCR，然后写出 <input>_ocr.json
    """
    input_path = Path(input_path).resolve()
    pages = prepare_pages(input_path)

    engine = get_ocr_engine(lang=lang)
    page_results = []

    for page in pages:
        img_path = page["image_path"]
        logger.info("Running OCR on page %s: %s", page["page_index"], img_path)
        raw = engine.ocr(str(img_path))
        page_result = _convert_one_page(page, raw)
        page_results.append(page_result)

    meta = {
        "input_path": str(input_path),
        "input_name": input_path.name,
        "input_ext": input_path.suffix.lower(),
        "page_count": len(page_results),
        "ocr_lang": lang,
        "version": "0.1",
    }

    doc = {
        "meta": meta,
        "pages": page_results,
    }

    if out_json is None:
        out_json = str(input_path.with_suffix("")) + "_ocr.json"

    out_json = Path(out_json)
    out_json.parent.mkdir(parents=True, exist_ok=True)

    with out_json.open("w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=2)

    logger.info("OCR JSON saved to %s", out_json)
    return str(out_json)

