# translate/lab_terms.py
import json
import os
import re
from pathlib import Path
from typing import Dict, Optional


def _normalize_term(s: str) -> str:
    """
    统一处理键名：
    - 去掉空格
    - 去掉中英文括号内容
    - 去掉常见标点
    只保留“关键汉字/假名串”，方便匹配各种写法
    """
    s = s.strip()
    s = re.sub(r"[（(].*?[）)]", "", s)  # 去括号内容
    s = re.sub(r"[ \u3000\t，、。:：；;，,]", "", s)  # 去空格+常见标点
    return s


# ===== 默认内置术语表（示例，只列出常见检验项目，你可以按需增减） =====
DEFAULT_TERM_MAP: Dict[str, str] = {
    # ——— 中文 CBC ———
    "白细胞计数": "White blood cell count",
    "白细胞": "White blood cell",
    "中性粒细胞": "Neutrophil",
    "中性粒细胞计数": "Neutrophil count",
    "中性粒细胞绝对值": "Absolute neutrophil count",
    "中性粒细胞绝对计数": "Absolute neutrophil count",
    "中性粒细胞百分比": "Neutrophil percentage",
    "淋巴细胞": "Lymphocyte",
    "淋巴细胞计数": "Lymphocyte count",
    "淋巴细胞绝对值": "Absolute lymphocyte count",
    "淋巴细胞绝对计数": "Absolute lymphocyte count",
    "淋巴细胞百分比": "Lymphocyte percentage",
    "单核细胞": "Monocyte",
    "单核细胞计数": "Monocyte count",
    "单核细胞绝对值": "Absolute monocyte count",
    "单核细胞绝对计数": "Absolute monocyte count",
    "单核细胞百分比": "Monocyte percentage",
    "嗜酸性粒细胞": "Eosinophil",
    "嗜酸性粒细胞计数": "Eosinophil count",
    "嗜酸性粒细胞绝对值": "Absolute eosinophil count",
    "嗜酸性粒细胞绝对计数": "Absolute eosinophil count",
    "嗜酸性粒细胞百分比": "Eosinophil percentage",
    "嗜碱性粒细胞": "Basophil",
    "嗜碱性粒细胞计数": "Basophil count",
    "嗜碱性粒细胞绝对值": "Absolute basophil count",
    "嗜碱性粒细胞绝对计数": "Absolute basophil count",
    "嗜碱性粒细胞百分比": "Basophil percentage",
    "红细胞计数": "Red blood cell count",
    "红细胞": "Red blood cell",
    "血红蛋白": "Hemoglobin",
    "红细胞压积": "Hematocrit",
    "平均红细胞体积": "Mean corpuscular volume",
    "平均红细胞血红蛋白": "Mean corpuscular hemoglobin",
    "平均红细胞血红蛋白浓度": "Mean corpuscular hemoglobin concentration",
    "血小板计数": "Platelet count",
    "血小板": "Platelet",
    "平均血小板体积": "Mean platelet volume",

    # ——— 中文 生化 / 凝血 / 炎症（部分示例）———
    "丙氨酸氨基转移酶": "Alanine aminotransferase",
    "天冬氨酸氨基转移酶": "Aspartate aminotransferase",
    "谷丙转氨酶": "Alanine aminotransferase",
    "谷草转氨酶": "Aspartate aminotransferase",
    "谷氨酰转肽酶": "Gamma-glutamyl transferase",
    "碱性磷酸酶": "Alkaline phosphatase",
    "乳酸脱氢酶": "Lactate dehydrogenase",
    "总胆红素": "Total bilirubin",
    "直接胆红素": "Direct bilirubin",
    "间接胆红素": "Indirect bilirubin",
    "总蛋白": "Total protein",
    "白蛋白": "Albumin",
    "球蛋白": "Globulin",
    "白球比": "Albumin/globulin ratio",
    "肌酐": "Creatinine",
    "血肌酐": "Serum creatinine",
    "尿素氮": "Blood urea nitrogen",
    "尿酸": "Uric acid",
    "空腹血糖": "Fasting blood glucose",
    "血糖": "Blood glucose",
    "总胆固醇": "Total cholesterol",
    "甘油三酯": "Triglycerides",
    "高密度脂蛋白胆固醇": "High-density lipoprotein cholesterol",
    "低密度脂蛋白胆固醇": "Low-density lipoprotein cholesterol",
    "凝血酶原时间": "Prothrombin time",
    "国际标准化比值": "International normalized ratio",
    "活化部分凝血活酶时间": "Activated partial thromboplastin time",
    "纤维蛋白原": "Fibrinogen",
    "D二聚体": "D-dimer",
    "红细胞沉降率": "Erythrocyte sedimentation rate",
    "C反应蛋白": "C-reactive protein",

    # ——— 日文 CBC（示例）———
    "白血球数": "White blood cell count",
    "白血球": "White blood cell",
    "好中球数": "Neutrophil count",
    "好中球": "Neutrophil",
    "好中球絶対数": "Absolute neutrophil count",
    "好中球比率": "Neutrophil percentage",
    "リンパ球数": "Lymphocyte count",
    "リンパ球": "Lymphocyte",
    "リンパ球絶対数": "Absolute lymphocyte count",
    "リンパ球比率": "Lymphocyte percentage",
    "単球数": "Monocyte count",
    "単球": "Monocyte",
    "単球絶対数": "Absolute monocyte count",
    "単球比率": "Monocyte percentage",
    "好酸球数": "Eosinophil count",
    "好酸球": "Eosinophil",
    "好酸球絶対数": "Absolute eosinophil count",
    "好酸球比率": "Eosinophil percentage",
    "好塩基球数": "Basophil count",
    "好塩基球": "Basophil",
    "好塩基球絶対数": "Absolute basophil count",
    "好塩基球比率": "Basophil percentage",
    "赤血球数": "Red blood cell count",
    "赤血球": "Red blood cell",
    "ヘモグロビン": "Hemoglobin",
    "ヘマトクリット": "Hematocrit",
    "平均赤血球容積": "Mean corpuscular volume",
    "平均赤血球ヘモグロビン量": "Mean corpuscular hemoglobin",
    "平均赤血球ヘモグロビン濃度": "Mean corpuscular hemoglobin concentration",
    "血小板数": "Platelet count",
    "血小板": "Platelet",

    # ——— 日文 生化（部分示例）———
    "AST": "Aspartate aminotransferase",
    "ALT": "Alanine aminotransferase",
    "γ-GTP": "Gamma-glutamyl transferase",
    "ALP": "Alkaline phosphatase",
    "LDH": "Lactate dehydrogenase",
    "総ビリルビン": "Total bilirubin",
    "直接ビリルビン": "Direct bilirubin",
    "間接ビリルビン": "Indirect bilirubin",
    "総蛋白": "Total protein",
    "アルブミン": "Albumin",
    "クレアチニン": "Serum creatinine",
    "尿素窒素": "Blood urea nitrogen",
    "尿酸": "Uric acid",
    "空腹時血糖": "Fasting blood glucose",
    "総コレステロール": "Total cholesterol",
    "中性脂肪": "Triglycerides",
    "HDLコレステロール": "High-density lipoprotein cholesterol",
    "LDLコレステロール": "Low-density lipoprotein cholesterol",
    "プロトロンビン時間": "Prothrombin time",
    "PT-INR": "International normalized ratio",
    "活性化部分トロンボプラスチン時間": "Activated partial thromboplastin time",
    "APTT": "Activated partial thromboplastin time",
    "フィブリノゲン": "Fibrinogen",
    "Dダイマー": "D-dimer",
    "C反応性蛋白": "C-reactive protein",
    "CRP": "C-reactive protein",
}


def _load_custom_terms() -> Dict[str, str]:
    """
    从 JSON 文件加载用户自定义术语：
    - 优先使用环境变量 TEXT2EN_LAB_TERMS 指定的路径
    - 否则尝试当前目录下的 lab_terms_custom.json
    JSON 格式: { "原文": "English term", ... }
    """
    candidates: list[Path] = []
    env_path = os.getenv("TEXT2EN_LAB_TERMS")
    if env_path:
        candidates.append(Path(env_path))

    # 默认：与本文件同目录下的 lab_terms_custom.json
    candidates.append(Path(__file__).with_name("lab_terms_custom.json"))

    for p in candidates:
        try:
            if not p or not p.is_file():
                continue
            with p.open("r", encoding="utf-8") as f:
                data = json.load(f)
            if not isinstance(data, dict):
                continue

            result: Dict[str, str] = {}
            for k, v in data.items():
                if isinstance(k, str) and isinstance(v, str):
                    result[k] = v
            if result:
                print(f"[lab_terms] Loaded {len(result)} custom terms from {p}")
            return result
        except Exception as e:
            print(f"[lab_terms] Failed to load custom terms from {p}: {e}")
            continue

    return {}


# 合并默认术语表 + 自定义术语表（自定义优先覆盖）
_RAW_TERM_MAP: Dict[str, str] = dict(DEFAULT_TERM_MAP)
_CUSTOM_TERM_MAP = _load_custom_terms()
_RAW_TERM_MAP.update(_CUSTOM_TERM_MAP)

LAB_TERM_MAP: Dict[str, str] = {
    _normalize_term(k): v for k, v in _RAW_TERM_MAP.items()
}


def lookup_term(cjk_segment: str) -> Optional[str]:
    """
    给一个 CJK 片段（例如 '中性粒细胞绝对计数'、'好中球絶対数'），
    返回对应英文术语；若找不到则返回 None。
    """
    key = _normalize_term(cjk_segment or "")
    return LAB_TERM_MAP.get(key)
