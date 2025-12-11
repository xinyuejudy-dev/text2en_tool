# text2en_tool

一个基于 **PaddleOCR** 的一体化工具，用来把 **PDF / 图片** 中的多语言文字（尤其是中日文化验单）：

> **识别 → 人工校对 → 翻译成英文 → 覆盖原文字 → 导出全英文文件**

适合处理：检查报告、化验单、科研图片中的中文/日文注释等，希望在不破坏版面和图表的前提下，得到一份“视觉上与原文件一致，但文字全部为英文”的版本。

---

## 功能特性（Features）

- 支持输入：
  - 单页图片：`jpg/png`
  - 多页 PDF：自动分页渲染为图片
- 输出：
  - 图片 → 图片（后缀 `_EN.jpg/.png`）
  - PDF → PDF（后缀 `_EN.pdf`）
  - 尽可能保持原版式、表格和非文字图像内容
- OCR：
  - 使用 **PaddleOCR** / PaddleX 文档模型
  - 每一页识别结果结构统一：
    ```json
    {
      "page_index": 0,
      "image_path": "examples/xxx_pages/page_000.png",
      "width": 2480,
      "height": 3508,
      "items": [
        {
          "id": "p0_l0",
          "page_index": 0,
          "bbox": [[x1, y1], [x2, y2], [x3, y3], [x4, y4]],
          "text": "原始识别文本",
          "confirmed_text": "用户确认文本（可选）",
          "score": 0.99,
          "deleted": false
        },
        ...
      ]
    }
    ```
- 人工校对（Web UI）：
  - 左右布局：
    - 左侧：所有 bbox 对应的文字列表（`Text (confirmed)` 可编辑、支持删除勾选）
    - 右侧：原始页面图片 + 红色 bbox 覆盖
  - 交互增强：
    - 鼠标悬停右侧某个 bbox → 左侧对应行自动高亮
    - 右侧 bbox 支持 **拖拽移动 & 拉伸缩放**，可手动调整位置/大小
    - 调整后的 bbox 会写回 JSON，后续翻译 & 渲染使用更新后的坐标
- 翻译模块：
  - 统一把 CJK 文本翻译为英文，数字/符号/ASCII 英文一律保持不变
  - 后端可切换：
    - `openai`（默认）
    - `hf`（HuggingFace Transformers）
  - 内置中/日常用 **Lab 术语词典**（CBC、生化、凝血等），可被用户自定义词典覆盖
  - 缓存机制：相同文本不重复请求
- 覆盖 & 渲染：
  - 对每个 bbox：
    1. 先在图片上用背景色遮盖原文字区域
    2. 在同一 bbox 内绘制英文翻译文本（自动换行 & 字号缩放）
  - 对“中文+英文缩写混在一起”的框（例如 `嗜酸性粒细胞比率EOS%`）：
    - 只在 bbox 左半部分遮盖 + 写英文，右侧 `EOS%` 原样保留
  - 对极宽的项目名框：裁剪到页面左侧一小列，避免挡住结果/单位/参考值列
- 产物文件：
  - `xxx_ocr.json`          —— 原始 OCR 结果
  - `xxx_ocr_confirmed.json` —— 用户校对后的结果
  - `xxx_translated.json`    —— 翻译后的结果（包含 original/translated）
  - `xxx_EN.pdf/png/jpg`     —— 最终全英文导出

---

## 项目结构

```text
text2en_tool/
├─ cli.py               # 命令行入口
├─ gui.py               # 简单 GUI（文件选择 + 语言 + 翻译后端 + 输出路径）
├─ config.py            # 一些路径与渲染配置（如 PAGES_DIR_SUFFIX 等）
├─ ocr/
│  ├─ runner.py         # 调用 PaddleOCR / PaddleX，生成 *_ocr.json
│  └─ page_utils.py     # PDF 分页 & 图片导出工具（PyMuPDF）
├─ review_ui/
│  ├─ server.py         # Flask 审核界面后端（/page/<index>, /page_image/<index>）
│  └─ templates/
│       ├─ layout.html
│       └─ page.html    # 左右联动 + bbox 拖拽缩放 UI
├─ translate/
│  ├─ translator.py     # 翻译主逻辑（OpenAI / HF 后端 + 缓存）
│  ├─ lab_terms.py      # 内置术语表 + 加载自定义词典
│  └─ lab_terms_custom.json (可选，自定义术语表)
├─ render/
│  └─ renderer.py       # 遮盖 & 写英文 + 导出图片/PDF
└─ requirements.txt
