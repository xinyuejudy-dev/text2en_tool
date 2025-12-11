# cli.py
import argparse
import logging
from pathlib import Path
from typing import Optional

from config import LOG_LEVEL
from ocr.runner import run_ocr
from review_ui.server import run_review
from translate.translator import translate_file
from render.renderer import render_translated


def setup_logging():
    logging.basicConfig(
        level=getattr(logging, LOG_LEVEL.upper(), logging.INFO),
        format="[%(levelname)s] %(name)s: %(message)s",
    )


def cmd_ocr(args):
    run_ocr(args.input, args.out_json)


def cmd_review(args):
    run_review(
        ocr_json_path=args.from_json,
        confirmed_json_path=args.out_json,
        host=args.host,
        port=args.port,
    )


def cmd_translate(args):
    translate_file(
        confirmed_json_path=args.confirmed_json,
        out_json=args.out_json,
        backend=args.backend,
    )


def cmd_render(args):
    render_translated(
        translated_json_path=args.translated_json,
        out_path=args.out,
    )


def cmd_run(args):
    """
    一键流程（到人工审核处停住）：
    1) OCR
    2) 启动 review Web UI
    后续你手动关掉 server 再运行 translate/render。
    """
    input_path = Path(args.input).resolve()
    ocr_json = run_ocr(str(input_path), None)
    print(f"[RUN] OCR finished: {ocr_json}")
    print("[RUN] Starting review UI. After confirming, close the server (Ctrl+C) and run:")
    print(f"  python cli.py translate {Path(ocr_json).with_name(Path(ocr_json).stem + '_confirmed.json')}")
    print("  python cli.py render <translated.json>")
    run_review(ocr_json_path=ocr_json, confirmed_json_path=None)


def main():
    setup_logging()

    parser = argparse.ArgumentParser(prog="tool", description="PDF/Image OCR→EN tool")
    subparsers = parser.add_subparsers(dest="command", required=True)

    # ocr
    p_ocr = subparsers.add_parser("ocr", help="Run PaddleOCR on input")
    p_ocr.add_argument("input", help="Input PDF or image")
    p_ocr.add_argument("--out-json", help="Output OCR json path", default=None)
    p_ocr.set_defaults(func=cmd_ocr)

    # review
    p_review = subparsers.add_parser("review", help="Run review UI")
    p_review.add_argument("input", help="Original input (for reference, not used much)")
    p_review.add_argument(
        "--from",
        dest="from_json",
        required=True,
        help="OCR json file (from Step A)",
    )
    p_review.add_argument(
        "--out-json",
        help="Confirmed json path (default: *_confirmed.json)",
        default=None,
    )
    p_review.add_argument("--host", default="127.0.0.1")
    p_review.add_argument("--port", type=int, default=5000)
    p_review.set_defaults(func=cmd_review)

    # translate
    p_trans = subparsers.add_parser("translate", help="Translate to English")
    p_trans.add_argument("confirmed_json", help="Confirmed json file")
    p_trans.add_argument(
        "--out-json",
        help="Translated json path (default: *_translated.json)",
        default=None,
    )
    p_trans.add_argument(
        "--backend",
        choices=["echo", "openai", "hf"],
        default="hf",  # 你也可以保持 echo 作为默认
        help="Translator backend: echo / openai / hf(local HuggingFace)",
    )
    p_trans.set_defaults(func=cmd_translate)

    # render
    p_render = subparsers.add_parser("render", help="Render translated file to EN output")
    p_render.add_argument("translated_json", help="Translated json file")
    p_render.add_argument(
        "--out",
        help="Output EN file path (default: <stem>_EN.<ext>)",
        default=None,
    )
    p_render.set_defaults(func=cmd_render)

    # run (一键，到 review 停止)
    p_run = subparsers.add_parser("run", help="One-shot: ocr + review (stop at review)")
    p_run.add_argument("input", help="Input PDF or image")
    p_run.set_defaults(func=cmd_run)

    args = parser.parse_args()
    try:
        args.func(args)
    except Exception as e:
        logging.getLogger(__name__).exception("Error running command")
        raise SystemExit(1) from e


if __name__ == "__main__":
    main()
