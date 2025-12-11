# review_ui/server.py
import json
import logging
from pathlib import Path
from typing import Optional, Dict, Any, List

from flask import (
    Flask,
    render_template,
    request,
    redirect,
    url_for,
    send_file,
    abort,
)

logger = logging.getLogger(__name__)

app = Flask(__name__)

# 全局状态：当前加载的 OCR 文档 & 路径信息
_doc_state: Dict[str, Any] = {
    "doc": None,               # 完整 JSON dict
    "ocr_json_path": None,     # Path
    "confirmed_json_path": None,  # Path
}


# ============== 工具函数：加载 / 合并 / 保存 JSON ==============


def _ensure_page_item_defaults(doc: Dict[str, Any]) -> None:
    """
    给 doc.pages[i].items[j] 补全 page_index / confirmed_text / deleted 等字段
    """
    pages: List[Dict[str, Any]] = doc.get("pages", [])
    for i, page in enumerate(pages):
        if "page_index" not in page:
            page["page_index"] = i
        items = page.get("items", []) or []
        for item in items:
            item.setdefault("page_index", page["page_index"])
            # confirmed_text 为空或不存在时，用原始 text 回填
            if not item.get("confirmed_text"):
                item["confirmed_text"] = item.get("text", "") or ""
            if "deleted" not in item:
                item["deleted"] = False


def _merge_confirmed_into_doc(doc: Dict[str, Any], confirmed: Dict[str, Any]) -> None:
    """
    把 confirmed_json 里的 confirmed_text / deleted 合并回原始 doc 结构
   （按 page_index + item.id 对应）
    """
    pages = doc.get("pages", [])
    c_pages = confirmed.get("pages", [])

    page_map: Dict[int, Dict[str, Any]] = {p.get("page_index", i): p for i, p in enumerate(pages)}

    for cp in c_pages:
        pi = cp.get("page_index")
        if pi not in page_map:
            continue
        page = page_map[pi]
        items = page.get("items", []) or []
        item_by_id = {it.get("id"): it for it in items if "id" in it}

        for cit in cp.get("items", []) or []:
            cid = cit.get("id")
            if not cid or cid not in item_by_id:
                continue
            tgt = item_by_id[cid]
            if "confirmed_text" in cit:
                tgt["confirmed_text"] = cit["confirmed_text"]
            if "deleted" in cit:
                tgt["deleted"] = cit["deleted"]


def _load_doc(ocr_json_path: str, confirmed_json_path: Optional[str] = None) -> Dict[str, Any]:
    """
    读取 OCR JSON，并（可选）合并已存在的 confirmed JSON。
    """
    ocr_path = Path(ocr_json_path).resolve()
    if not ocr_path.is_file():
        raise FileNotFoundError(ocr_path)

    with ocr_path.open("r", encoding="utf-8") as f:
        doc = json.load(f)

    if "pages" not in doc:
        raise ValueError("Invalid OCR JSON: missing 'pages' field")

    _ensure_page_item_defaults(doc)

    # 如果有 confirmed_json，就加载并 merge
    if confirmed_json_path is None:
        confirmed_path = ocr_path.with_name(f"{ocr_path.stem}_confirmed.json")
    else:
        confirmed_path = Path(confirmed_json_path).resolve()

    if confirmed_path.is_file():
        try:
            with confirmed_path.open("r", encoding="utf-8") as f:
                c_doc = json.load(f)
            _merge_confirmed_into_doc(doc, c_doc)
            logger.info("Merged existing confirmed JSON: %s", confirmed_path)
        except Exception as e:
            logger.warning("Failed to merge confirmed JSON %s: %s", confirmed_path, e)

    _doc_state["doc"] = doc
    _doc_state["ocr_json_path"] = ocr_path
    _doc_state["confirmed_json_path"] = confirmed_path

    return doc


def _save_confirmed() -> Path:
    """
    把当前 doc 的确认结果写入 *_confirmed.json。
    """
    doc = _doc_state.get("doc")
    if doc is None:
        raise RuntimeError("No document loaded")

    confirmed_path = _doc_state.get("confirmed_json_path")
    if confirmed_path is None:
        confirmed_path = Path(_doc_state["ocr_json_path"]).with_name(
            Path(_doc_state["ocr_json_path"]).stem + "_confirmed.json"
        )

    out_path: Path = Path(confirmed_path)
    pages = doc.get("pages", [])

    out_doc: Dict[str, Any] = {
        "meta": doc.get("meta", {}),
        "pages": [],
    }

    for page in pages:
        out_page = {
            "page_index": page.get("page_index"),
            "width": page.get("width"),
            "height": page.get("height"),
            "image_path": page.get("image_path"),
            "items": [],
        }
        for item in page.get("items", []) or []:
            out_item = {
                "id": item.get("id"),
                "page_index": item.get("page_index", page.get("page_index")),
                "bbox": item.get("bbox"),
                "text": item.get("text", ""),
                "confirmed_text": item.get("confirmed_text", ""),
                "score": float(item.get("score", 1.0)),
                "deleted": bool(item.get("deleted", False)),
            }
            out_page["items"].append(out_item)

        out_doc["pages"].append(out_page)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", encoding="utf-8") as f:
        json.dump(out_doc, f, ensure_ascii=False, indent=2)

    logger.info("Confirmed JSON saved to %s", out_path)
    return out_path


# ===================== Flask 路由 =====================


@app.route("/")
def index():
    """
    直接重定向到第 0 页
    """
    doc = _doc_state.get("doc")
    if doc is None:
        return "No document loaded. Please start this server via run_review(ocr_json_path).", 500

    pages = doc.get("pages", [])
    if not pages:
        return "Document has no pages.", 500

    return redirect(url_for("page_detail", page_index=0))


@app.route("/page/<int:page_index>", methods=["GET", "POST"])
def page_detail(page_index: int):
    doc = _doc_state.get("doc")
    if doc is None:
        abort(404)

    pages: List[Dict[str, Any]] = doc.get("pages", [])
    if page_index < 0 or page_index >= len(pages):
        abort(404)

    page = pages[page_index]

    if request.method == "POST":
        action = request.form.get("action", "save")

        # 旧 items 以 id 做索引，方便保留原始 text / score
        old_items: List[Dict[str, Any]] = page.get("items", []) or []
        old_by_id: Dict[str, Dict[str, Any]] = {
            it.get("id"): it for it in old_items if it.get("id") is not None
        }

        new_items: List[Dict[str, Any]] = []
        idx = 0
        form = request.form

        # 按 items[0], items[1], ... 依序从表单重建 items 列表
        while True:
            prefix = f"items[{idx}]"
            item_id = form.get(f"{prefix}[id]")
            if item_id is None:
                break  # 没有更多行

            confirmed_text = form.get(f"{prefix}[confirmed_text]", "")
            deleted_flag = form.get(f"{prefix}[deleted]")
            bbox_str = form.get(f"{prefix}[bbox]")
            score_str = form.get(f"{prefix}[score]")

            # 解析 bbox
            bbox = None
            if bbox_str:
                try:
                    bbox = json.loads(bbox_str)
                except Exception as e:
                    logger.warning("Failed to parse bbox for item %s: %s", item_id, e)

            # score
            score = 1.0
            if score_str:
                try:
                    score = float(score_str)
                except Exception:
                    pass

            # 原始 OCR text：旧 item 用旧值，新 item 用 confirmed_text
            orig_text = confirmed_text
            if item_id in old_by_id:
                orig_text = old_by_id[item_id].get("text", confirmed_text)

            new_item = {
                "id": item_id,
                "page_index": page.get("page_index"),
                "bbox": bbox,
                "text": orig_text,
                "confirmed_text": confirmed_text,
                "score": score,
                "deleted": bool(deleted_flag),
            }
            new_items.append(new_item)
            idx += 1

        # 用重建后的列表替换本页 items
        page["items"] = new_items

        _save_confirmed()

        # 保存后刷新当前页
        return redirect(url_for("page_detail", page_index=page_index))

    total_pages = len(pages)
    return render_template(
        "page.html",
        page=page,
        total_pages=total_pages,
    )


@app.route("/page_image/<int:page_index>")
def page_image(page_index: int):
    """
    返回第 page_index 页的 PNG/JPG，用于右侧预览。
    """
    doc = _doc_state.get("doc")
    if doc is None:
        abort(404)

    pages: List[Dict[str, Any]] = doc.get("pages", [])
    if page_index < 0 or page_index >= len(pages):
        abort(404)

    page = pages[page_index]
    img_path = page.get("image_path")
    if not img_path:
        abort(404)

    img_path = Path(img_path)
    if not img_path.is_file():
        abort(404)

    return send_file(str(img_path))


# ===================== 对外入口函数 =====================


def run_review(
    ocr_json_path: str,
    confirmed_json_path: Optional[str] = None,
    host: str = "127.0.0.1",
    port: int = 5000,
    debug: bool = False,
) -> None:
    """
    在命令行或 GUI 中调用：
        from review_ui.server import run_review
        run_review("xxx_ocr.json")
    """
    logging.basicConfig(
        level=logging.INFO,
        format="[%(levelname)s] %(name)s: %(message)s",
    )

    _load_doc(ocr_json_path, confirmed_json_path)
    logger.info("Review UI starting at http://%s:%d", host, port)
    app.run(host=host, port=port, debug=debug)


if __name__ == "__main__":
    # 方便单独调试：例如
    # python -m review_ui.server path/to/file_ocr.json
    import sys

    if len(sys.argv) < 2:
        print("Usage: python -m review_ui.server <ocr_json> [confirmed_json]")
        sys.exit(1)

    ocr = sys.argv[1]
    confirmed = sys.argv[2] if len(sys.argv) > 2 else None
    run_review(ocr, confirmed_json_path=confirmed, debug=True)
