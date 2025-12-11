# page_utils.py
import logging
from pathlib import Path
from typing import List, Dict

from PIL import Image
import fitz  # PyMuPDF

from config import PAGES_DIR_SUFFIX

logger = logging.getLogger(__name__)


def prepare_pages(input_path: Path) -> List[Dict]:
    """
    将输入文件统一转成逐页 PNG，并返回页面信息：
    [
      {"page_index": 0, "image_path": "...", "width": w, "height": h},
      ...
    ]
    """
    input_path = Path(input_path).resolve()
    if not input_path.exists():
        raise FileNotFoundError(f"Input not found: {input_path}")

    pages_dir = input_path.parent / f"{input_path.stem}{PAGES_DIR_SUFFIX}"
    pages_dir.mkdir(exist_ok=True)

    ext = input_path.suffix.lower()
    pages_info: List[Dict] = []

    if ext in [".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff", ".webp"]:
        logger.info(f"Treat {input_path} as single-page image")
        img = Image.open(input_path).convert("RGB")
        width, height = img.size
        page_path = pages_dir / "page_000.png"
        img.save(page_path)
        pages_info.append(
            {
                "page_index": 0,
                "image_path": str(page_path),
                "width": width,
                "height": height,
            }
        )
    elif ext == ".pdf":
        logger.info(f"Splitting PDF into pages: {input_path}")
        doc = fitz.open(str(input_path))
        for i, page in enumerate(doc):
            # 2x 放大，保证文字清晰
            matrix = fitz.Matrix(2, 2)
            pix = page.get_pixmap(matrix=matrix, alpha=False)
            page_path = pages_dir / f"page_{i:03d}.png"
            pix.save(str(page_path))
            width, height = pix.width, pix.height
            pages_info.append(
                {
                    "page_index": i,
                    "image_path": str(page_path),
                    "width": width,
                    "height": height,
                }
            )
        doc.close()
    else:
        raise ValueError(f"Unsupported input extension: {ext}")

    logger.info(f"Prepared {len(pages_info)} page images under {pages_dir}")
    return pages_info
