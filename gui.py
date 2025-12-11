# gui.py
import tkinter as tk
from tkinter import filedialog, ttk, messagebox
from pathlib import Path
import threading
import webbrowser
import logging
import traceback

from ocr.runner import run_ocr
from review_ui.server import run_review
from translate.translator import translate_file
from render.renderer import render_translated

logging.basicConfig(
    level=logging.INFO,
    format="[%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("gui")


class App:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("Text2EN Tool")

        # 4 个选项
        self.file_var = tk.StringVar()
        self.lang_var = tk.StringVar(value="ch")      # 默认 ch
        self.backend_var = tk.StringVar(value="openai")  # 默认 openai
        self.outdir_var = tk.StringVar()              # 默认空 = 同目录

        # pipeline 状态
        self.ocr_json_path: Path | None = None
        self.confirmed_json_path: Path | None = None
        self.translated_json_path: Path | None = None

        self._build_ui()

    def _build_ui(self):
        pad = 5

        # 行 0：选择文件
        row = 0
        tk.Label(self.root, text="输入文件 (PDF / 图片)：").grid(
            row=row, column=0, sticky="e", padx=pad, pady=pad
        )
        tk.Entry(self.root, textvariable=self.file_var, width=50).grid(
            row=row, column=1, padx=pad, pady=pad, sticky="we"
        )
        tk.Button(self.root, text="浏览...", command=self.browse_file).grid(
            row=row, column=2, padx=pad, pady=pad
        )

        # 行 1：OCR 语言
        row += 1
        tk.Label(self.root, text="识别语言 (PaddleOCR lang)：").grid(
            row=row, column=0, sticky="e", padx=pad, pady=pad
        )
        lang_box = ttk.Combobox(
            self.root,
            textvariable=self.lang_var,
            values=["ch", "en", "japan", "korean", "latin"],
            width=10,
            state="readonly",
        )
        lang_box.grid(row=row, column=1, sticky="w", padx=pad, pady=pad)

        # 行 2：翻译后端
        row += 1
        tk.Label(self.root, text="翻译后端：").grid(
            row=row, column=0, sticky="e", padx=pad, pady=pad
        )
        backend_box = ttk.Combobox(
            self.root,
            textvariable=self.backend_var,
            values=["openai", "hf", "echo"],
            width=10,
            state="readonly",
        )
        backend_box.grid(row=row, column=1, sticky="w", padx=pad, pady=pad)

        # 行 3：输出目录
        row += 1
        tk.Label(self.root, text="输出目录（可选）：").grid(
            row=row, column=0, sticky="e", padx=pad, pady=pad
        )
        tk.Entry(self.root, textvariable=self.outdir_var, width=50).grid(
            row=row, column=1, padx=pad, pady=pad, sticky="we"
        )
        tk.Button(self.root, text="浏览...", command=self.browse_outdir).grid(
            row=row, column=2, padx=pad, pady=pad
        )

        # 行 4：按钮
        row += 1
        self.btn_start = tk.Button(
            self.root,
            text="① 开始识别 + 弹出OCR审核页面",
            command=self.start_ocr_and_review,
        )
        self.btn_start.grid(row=row, column=0, columnspan=3, padx=pad, pady=pad, sticky="we")

        row += 1
        self.btn_finish = tk.Button(
            self.root,
            text="② 审核完成后 → 翻译并导出",
            command=self.finish_translate_and_render,
        )
        self.btn_finish.grid(row=row, column=0, columnspan=3, padx=pad, pady=pad, sticky="we")

        # 行 5：状态栏
        row += 1
        self.status_var = tk.StringVar(value="就绪")
        tk.Label(self.root, textvariable=self.status_var, anchor="w").grid(
            row=row, column=0, columnspan=3, sticky="we", padx=pad, pady=pad
        )

        self.root.columnconfigure(1, weight=1)

    # ========= 事件处理 =========

    def browse_file(self):
        path = filedialog.askopenfilename(
            title="选择 PDF 或图片",
            filetypes=[
                ("PDF files", "*.pdf"),
                ("Image files", "*.png;*.jpg;*.jpeg;*.bmp;*.tif;*.tiff;*.webp"),
                ("All files", "*.*"),
            ],
        )
        if path:
            self.file_var.set(path)

    def browse_outdir(self):
        d = filedialog.askdirectory(title="选择输出目录")
        if d:
            self.outdir_var.set(d)

    def set_status(self, text: str):
        self.status_var.set(text)
        self.root.update_idletasks()

    def start_ocr_and_review(self):
        """按钮 ①：跑 OCR，并启动浏览器进行人工审核"""
        file_path = self.file_var.get().strip()
        if not file_path:
            messagebox.showwarning("提示", "请先选择输入文件")
            return

        p = Path(file_path)
        if not p.exists():
            messagebox.showerror("错误", f"文件不存在：{p}")
            return

        lang = self.lang_var.get().strip() or "ch"
        backend = self.backend_var.get().strip() or "openai"

        # 禁用按钮避免重复点
        self.btn_start.config(state="disabled")
        self.set_status("正在进行 OCR 识别...")

        def worker():
            try:
                # 1) OCR
                ocr_json = run_ocr(str(p), out_json=None, lang=lang)
                self.ocr_json_path = Path(ocr_json)

                # 2) 预计算 confirmed.json 路径
                self.confirmed_json_path = self.ocr_json_path.with_name(
                    f"{self.ocr_json_path.stem}_confirmed.json"
                )

                logger.info(f"OCR 完成: {self.ocr_json_path}")
                self.set_status(f"OCR 完成，结果：{self.ocr_json_path.name}")

                # 3) 启动 review UI（在后台线程里跑 Flask）
                def run_review_server():
                    try:
                        run_review(str(self.ocr_json_path), None)
                    except Exception as e:
                        logger.error("review UI 出错: %s", e)
                        traceback.print_exc()

                threading.Thread(target=run_review_server, daemon=True).start()

                # 打开浏览器
                webbrowser.open("http://127.0.0.1:5000/")

                self.set_status("已打开浏览器，请完成 OCR 文本审核，然后回来点击 ② 翻译并导出。")

            except Exception as e:
                logger.error("OCR 或启动审核界面时出错: %s", e)
                traceback.print_exc()
                messagebox.showerror("错误", f"OCR / 审核界面启动失败：\n{e}")
            finally:
                self.btn_start.config(state="normal")

        threading.Thread(target=worker, daemon=True).start()

    def finish_translate_and_render(self):
        """按钮 ②：用户在浏览器中点完 Finish & Save All 后，再点击这个按钮"""
        if not self.ocr_json_path:
            messagebox.showwarning("提示", "请先执行 ① OCR 识别和审核。")
            return

        if not self.confirmed_json_path or not self.confirmed_json_path.exists():
            messagebox.showwarning(
                "提示",
                "未找到确认后的 JSON 文件。\n\n"
                "请确保在浏览器的 OCR 审核界面中点击了 “Finish & Save All” 再重试。",
            )
            return

        backend = self.backend_var.get().strip() or "openai"
        file_path = Path(self.file_var.get().strip())

        # 输出目录
        outdir_str = self.outdir_var.get().strip()
        if outdir_str:
            out_dir = Path(outdir_str)
        else:
            out_dir = file_path.parent
        out_dir.mkdir(parents=True, exist_ok=True)

        # 最终输出文件名：<原名>_EN.<ext>
        out_en = out_dir / f"{file_path.stem}_EN{file_path.suffix}"

        self.btn_finish.config(state="disabled")
        self.set_status("正在翻译并渲染输出...")

        def worker():
            try:
                # 1) 翻译
                translated_json = translate_file(
                    str(self.confirmed_json_path),
                    out_json=None,
                    backend=backend,
                )
                self.translated_json_path = Path(translated_json)
                logger.info(f"翻译完成: {self.translated_json_path}")

                # 2) 渲染输出
                final_path = render_translated(
                    str(self.translated_json_path),
                    out_path=str(out_en),
                )
                logger.info(f"导出完成: {final_path}")

                self.set_status(f"完成！输出：{final_path}")
                messagebox.showinfo("完成", f"已生成翻译后的文件：\n{final_path}")

            except Exception as e:
                logger.error("翻译或渲染出错: %s", e)
                traceback.print_exc()
                messagebox.showerror("错误", f"翻译或导出失败：\n{e}")
            finally:
                self.btn_finish.config(state="normal")

        threading.Thread(target=worker, daemon=True).start()


def main():
    root = tk.Tk()
    app = App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
