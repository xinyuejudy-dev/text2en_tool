# render/renderer.py
import json
import logging
from pathlib import Path
from typing import List, Tuple

from PIL import Image, ImageDraw, ImageFont, ImageStat

from config import DEFAULT_FONT_PATH, BG_MODE

logger = logging.getLogger(__name__)


def _bbox_to_rect(bbox) -> Tuple[int, int, int, int]:
    xs = [pt[0] for pt in bbox]
    ys = [pt[1] for pt in bbox]
    x0, y0, x1, y1 = min(xs), min(ys), max(xs), max(ys)
    return int(x0), int(y0), int(x1), int(y1)


def _get_bg_color(img: Image.Image, rect: Tuple[int, int, int, int]):
    if BG_MODE == "auto":
        x0, y0, x1, y1 = rect
        x0 = max(0, x0)
        y0 = max(0, y0)
        x1 = min(img.width, x1)
        y1 = min(img.height, y1)
        if x1 <= x0 or y1 <= y0:
            return (255, 255, 255)
        region = img.crop((x0, y0, x1, y1))
        stat = ImageStat.Stat(region)
        mean = stat.mean
        return tuple(int(c) for c in mean[:3])
    else:
        return (255, 255, 255)


def _load_font(size: int) -> ImageFont.ImageFont:
    if DEFAULT_FONT_PATH and Path(DEFAULT_FONT_PATH).exists():
        try:
            return ImageFont.truetype(DEFAULT_FONT_PATH, size=size)
        except Exception:
            pass
    # fallback
    return ImageFont.load_default()


def _wrap_text(text: str, draw: ImageDraw.ImageDraw, font, max_width: int) -> List[str]:
    """
    先按单词换行；如果某一行仍然超宽，则退化为按字符换行。
    这样既能保持正常英文排版，又能在格子特别窄时挤下长单词。
    """
    text = text or ""
    if not text:
        return [""]

    words = text.split()
    if not words:
        # 没有空格：直接按字符换行
        return _wrap_text_chars(text, draw, font, max_width)

    # 1) 单词级换行
    lines: List[str] = []
    current = words[0]
    for w in words[1:]:
        test_line = current + " " + w
        bbox = draw.textbbox((0, 0), test_line, font=font)
        w_px = bbox[2] - bbox[0]
        if w_px <= max_width:
            current = test_line
        else:
            lines.append(current)
            current = w
    lines.append(current)

    # 2) 检查是否有行仍然超出宽度
    for line in lines:
        bbox = draw.textbbox((0, 0), line, font=font)
        if (bbox[2] - bbox[0]) > max_width:
            # 有行太宽：退化为字符级换行
            return _wrap_text_chars(text, draw, font, max_width)

    return lines


def _wrap_text_chars(text: str, draw: ImageDraw.ImageDraw, font, max_width: int) -> List[str]:
    """
    字符级换行：用于没有空格、或单词太长的情况。
    保证每一行宽度 <= max_width。
    """
    lines: List[str] = []
    current = ""
    for ch in text:
        test_line = current + ch
        bbox = draw.textbbox((0, 0), test_line, font=font)
        w_px = bbox[2] - bbox[0]
        if w_px <= max_width or not current:
            current = test_line
        else:
            lines.append(current)
            current = ch
    if current:
        lines.append(current)
    return lines



def _draw_text_in_box(
    draw: ImageDraw.ImageDraw,
    text: str,
    rect: Tuple[int, int, int, int],
    min_font_size: int = 4,
    max_font_size: int = 40,
) -> bool:
    x0, y0, x1, y1 = rect
    box_w = max(1, x1 - x0)
    box_h = max(1, y1 - y0)

    for size in range(max_font_size, min_font_size - 1, -1):
        font = _load_font(size)
        lines = _wrap_text(text, draw, font, box_w)
        if not lines:
            continue

        line_heights = []
        max_line_w = 0
        for line in lines:
            bbox = draw.textbbox((0, 0), line, font=font)
            w_px = bbox[2] - bbox[0]
            h_px = bbox[3] - bbox[1]
            max_line_w = max(max_line_w, w_px)
            line_heights.append(h_px)

        if not line_heights:
            continue

        spacing = int(line_heights[0] * 0.2)
        total_h = sum(line_heights) + spacing * (len(lines) - 1)

        if max_line_w <= box_w and total_h <= box_h:
            # 居中绘制
            cur_y = y0 + (box_h - total_h) / 2
            for line, h_px in zip(lines, line_heights):
                bbox = draw.textbbox((0, 0), line, font=font)
                w_px = bbox[2] - bbox[0]
                x = x0 + (box_w - w_px) / 2
                draw.text((x, cur_y), line, font=font, fill=(0, 0, 0))
                cur_y += h_px + spacing
            return True

    # 实在放不下：用最小字号强行画一遍 + 截断
    font = _load_font(min_font_size)
    lines = _wrap_text(text, draw, font, box_w)
    if not lines:
        return False
    # 仅保留前几行
    line_heights = []
    max_line_w = 0
    for line in lines:
        bbox = draw.textbbox((0, 0), line, font=font)
        w_px = bbox[2] - bbox[0]
        h_px = bbox[3] - bbox[1]
        max_line_w = max(max_line_w, w_px)
        line_heights.append(h_px)
    spacing = int(line_heights[0] * 0.2)
    total_h = sum(line_heights) + spacing * (len(lines) - 1)
    # 如果高度超出，直接裁掉多余行
    while total_h > box_h and len(lines) > 1:
        lines = lines[:-1]
        line_heights = line_heights[:-1]
        total_h = sum(line_heights) + spacing * (len(lines) - 1)

    cur_y = y0
    for line, h_px in zip(lines, line_heights):
        bbox = draw.textbbox((0, 0), line, font=font)
        w_px = bbox[2] - bbox[0]
        x = x0 + (box_w - w_px) / 2
        draw.text((x, cur_y), line, font=font, fill=(0, 0, 0))
        cur_y += h_px + spacing

    return False  # 标记为有 warning


def render_translated(
    translated_json_path: str,
    out_path: str | None = None,
    min_font_size: int = 4,
    max_font_size: int = 40,
) -> str:
    """
    输入 translated.json + 对应 page PNG，生成全英文输出文件。
    - PDF -> EN PDF
    - 图片 -> EN 图片
    """
    path = Path(translated_json_path).resolve()
    if not path.exists():
        raise FileNotFoundError(path)

    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)

    meta = data["meta"]
    input_ext = meta.get("input_ext", ".pdf")
    pages_data = data["pages"]

    rendered_images: List[Image.Image] = []
    warnings = []

    for page in pages_data:
        img_path = Path(page["image_path"])
        img = Image.open(img_path).convert("RGB")
        draw = ImageDraw.Draw(img)

        for item in page["items"]:
            if item.get("deleted"):
                continue
            text = item.get("translated_text") or ""
            if not text:
                continue
            rect = _bbox_to_rect(item["bbox"])
            bg_color = _get_bg_color(img, rect)
            draw.rectangle(rect, fill=bg_color)

            ok = _draw_text_in_box(
                draw,
                text,
                rect,
                min_font_size=min_font_size,
                max_font_size=max_font_size,
            )
            if not ok:
                warnings.append(
                    {
                        "page_index": page["page_index"],
                        "id": item["id"],
                        "text": text,
                    }
                )

        rendered_images.append(img)

    if out_path is None:
        # 默认输出 <stem>_EN.<ext>
        parent = path.parent
        stem_base = path.stem.replace("_translated", "")
        out_path = str(parent / f"{stem_base}_EN{input_ext}")

    out_path = str(Path(out_path).resolve())

    if input_ext == ".pdf":
        logger.info(f"Saving {len(rendered_images)} pages to EN PDF: {out_path}")
        first, *rest = rendered_images
        first.save(out_path, "PDF", save_all=True, append_images=rest)
    else:
        if len(rendered_images) == 1:
            logger.info(f"Saving EN image: {out_path}")
            rendered_images[0].save(out_path)
        else:
            # 多页图片 -> 多张输出（例如 a_EN_000.png）
            base = Path(out_path)
            for i, img in enumerate(rendered_images):
                img_out = base.with_name(f"{base.stem}_{i:03d}{base.suffix}")
                logger.info(f"Saving EN image: {img_out}")
                img.save(img_out)

    if warnings:
        logger.warning(f"Text fitting warnings: {len(warnings)} items")
        # 简单打印几个
        for w in warnings[:10]:
            logger.warning(f"Page {w['page_index']}, id={w['id']}: text too long")

    return out_path
