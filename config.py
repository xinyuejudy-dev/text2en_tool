# config.py
from pathlib import Path
import os

BASE_DIR = Path(__file__).resolve().parent

# 每个输入会在同目录下生成一个 <stem>_pages 目录放每页 PNG
PAGES_DIR_SUFFIX = "_pages"

# 默认字体（一定要改成你机器上的一个 TTF 路径）
# 比如 Windows: C:/Windows/Fonts/Arial.ttf
# DEFAULT_FONT_PATH = os.getenv(
#     "TEXT2EN_FONT",
#     str(BASE_DIR / "fonts" / "DejaVuSans.ttf")  # 若不存在会自动退回 PIL 默认字体
# )
# DEFAULT_FONT_PATH = r"C:\Windows\Fonts\msyh.ttc"
# 日语字体
DEFAULT_FONT_PATH = r"C:\Windows\Fonts\meiryo.ttc"
# 背景策略：white（纯白）或 auto（自动从 bbox 区域取平均颜色）
BG_MODE = os.getenv("TEXT2EN_BG_MODE", "white")

LOG_LEVEL = os.getenv("TEXT2EN_LOG_LEVEL", "INFO")
