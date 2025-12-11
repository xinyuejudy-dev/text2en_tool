# translate/translator.py
import json
import logging
import re
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Dict, List, Optional

from .lab_terms import lookup_term

logger = logging.getLogger(__name__)

# 中文 + 日文假名 + 韩文：认为是「需要翻译」的文字
CJK_PATTERN = re.compile(r"([\u4e00-\u9fff\u3040-\u30ff\uac00-\ud7af]+)")


# ====================== 通用翻译基类 ======================


class BaseTranslator(ABC):
    """统一翻译接口：批量 + 缓存"""

    def __init__(self):
        self.cache: Dict[str, str] = {}

    def translate_batch(self, texts: List[str]) -> List[str]:
        results: List[str] = []
        for t in texts:
            if not t:
                results.append("")
                continue
            if t in self.cache:
                results.append(self.cache[t])
                continue
            translated = self._translate_one(t)
            self.cache[t] = translated
            results.append(translated)
        return results

    @abstractmethod
    def _translate_one(self, text: str) -> str:
        ...


# ====================== 简单回声翻译（调试用） ======================


class EchoTranslator(BaseTranslator):
    """测试用：直接返回原文"""

    def _translate_one(self, text: str) -> str:
        return text


# ====================== OpenAI 后端（可选） ======================


class OpenAIChatTranslator(BaseTranslator):
    """
    使用 OpenAI ChatCompletion 做翻译
    需要：环境变量 OPENAI_API_KEY
    """

    def __init__(self, model: str = "gpt-4.1-mini"):
        super().__init__()
        try:
            from openai import OpenAI  # type: ignore
        except ImportError as e:
            raise RuntimeError(
                "OpenAIChatTranslator 需要 openai 包，请先安装：\n"
                "  pip install openai"
            ) from e
        import os

        api_key = os.getenv("OPENAI_API_KEY")
        if not api_key:
            raise RuntimeError("请先在环境变量中设置 OPENAI_API_KEY")

        self.client = OpenAI(api_key=api_key)
        self.model = model

    def _translate_one(self, text: str) -> str:
        # 这里的 text 已经是一个完整的 CJK 片段（不含数字/英文），可以直接翻译
        prompt = (
            "Translate the following Chinese/Japanese/Korean medical term or phrase "
            "into concise English. Return only the translated English text.\n\n"
            f"Text:\n{text}"
        )
        resp = self.client.chat.completions.create(
            model=self.model,
            messages=[
                {"role": "system", "content": "You are a professional medical translator."},
                {"role": "user", "content": prompt},
            ],
        )
        return resp.choices[0].message.content.strip()


# ====================== HuggingFace 本地翻译后端 ======================


class HFTranslator(BaseTranslator):
    """
    使用 HuggingFace transformers 本地模型进行翻译：
    - 中文 → 英文: Helsinki-NLP/opus-mt-zh-en
    - 日文 → 英文: Helsinki-NLP/opus-mt-ja-en
    - 韩文 → 英文: Helsinki-NLP/opus-mt-ko-en

    第一次调用会自动从 HF Hub 下载模型（需要联网），之后可离线使用。
    """

    def __init__(self, device: str = "cpu"):
        super().__init__()
        try:
            from transformers import AutoModelForSeq2SeqLM, AutoTokenizer  # type: ignore
            import torch  # type: ignore
        except ImportError as e:
            raise RuntimeError(
                "HFTranslator 需要 'transformers', 'sentencepiece', 'torch' 包，请先安装：\n"
                "  pip install transformers sentencepiece torch"
            ) from e

        self.torch = __import__("torch")
        from transformers import AutoTokenizer, AutoModelForSeq2SeqLM  # type: ignore

        self.AutoTokenizer = AutoTokenizer
        self.AutoModelForSeq2SeqLM = AutoModelForSeq2SeqLM
        self.device = device

        # 按语言分别加载模型（用到哪个再加载哪个）
        self.models: Dict[str, tuple] = {}
        self.model_names = {
            "zh": "Helsinki-NLP/opus-mt-zh-en",
            "ja": "Helsinki-NLP/opus-mt-ja-en",
            "ko": "Helsinki-NLP/opus-mt-ko-en",
        }

    def _detect_lang(self, text: str) -> str:
        """非常粗糙的语言检测：根据 Unicode 范围区分中/日/韩"""
        if re.search(r"[\u3040-\u30ff]", text):
            return "ja"
        if re.search(r"[\uac00-\ud7af]", text):
            return "ko"
        # 默认按中文
        return "zh"

    def _ensure_model(self, lang: str):
        if lang in self.models:
            return self.models[lang]
        if lang not in self.model_names:
            raise ValueError(f"No HF model configured for language: {lang}")

        model_name = self.model_names[lang]
        logger.info(f"HFTranslator: loading model for {lang} -> {model_name}")
        tokenizer = self.AutoTokenizer.from_pretrained(model_name)
        model = self.AutoModelForSeq2SeqLM.from_pretrained(model_name)
        model.to(self.device)
        model.eval()
        self.models[lang] = (tokenizer, model)
        return self.models[lang]

    def _translate_one(self, text: str) -> str:
        from torch import no_grad  # type: ignore

        lang = self._detect_lang(text)
        try:
            tokenizer, model = self._ensure_model(lang)
        except Exception as e:
            logger.warning(f"HFTranslator: failed to load model for lang={lang}: {e}")
            return text

        inputs = tokenizer(
            text,
            return_tensors="pt",
            truncation=True,
            max_length=128,
        )
        inputs = {k: v.to(self.device) for k, v in inputs.items()}

        with no_grad():
            outputs = model.generate(
                **inputs,
                max_length=128,
                num_beams=4,
                early_stopping=True,
            )
        result = tokenizer.decode(outputs[0], skip_special_tokens=True)
        return result.strip()


# ====================== 构造 translator 实例 ======================


def build_translator(backend: str = "echo") -> BaseTranslator:
    backend = backend.lower()
    if backend == "echo":
        logger.info("Using EchoTranslator (no-op)")
        return EchoTranslator()
    elif backend == "openai":
        logger.info("Using OpenAIChatTranslator")
        return OpenAIChatTranslator()
    elif backend in ("hf", "local"):
        logger.info("Using HFTranslator (local HuggingFace models)")
        return HFTranslator()
    else:
        raise ValueError(f"Unknown translator backend: {backend}")


# ====================== CJK 片段提取 ======================


def _extract_cjk_segments(text: str) -> List[str]:
    """从一段文本中提取所有 CJK 片段"""
    segments: List[str] = []
    for m in CJK_PATTERN.finditer(text or ""):
        seg = m.group(1)
        if seg:
            segments.append(seg)
    return segments


# ====================== 文件级翻译入口 ======================


def translate_file(
    confirmed_json_path: str,
    out_json: Optional[str] = None,
    backend: str = "echo",
) -> str:
    """
    读取 *_ocr_confirmed.json，生成 *_translated.json。

    规则：
    - 只翻译包含中文/日文/韩文的 item；
    - 纯英文/数字/符号的 item 完全跳过（render 阶段不会处理它们，因此原图保持不变）；
    - 对于包含 CJK 的 item：
        * 把每个 CJK 片段先用术语词典（lab_terms）查一遍
        * 词典命中 → 使用词典里的英文
        * 词典未命中 → 交给指定 backend (openai / hf / echo) 翻译
        * translated_text = 所有 CJK 片段翻译后用空格拼接
    """
    path = Path(confirmed_json_path).resolve()
    if not path.exists():
        raise FileNotFoundError(path)

    with path.open("r", encoding="utf-8") as f:
        data = json.load(f)

    translator = build_translator(backend)

    # 1) 收集所有需要翻译的 CJK 片段（去重）
    unique_cjk: List[str] = []
    seen_cjk = set()

    for page in data["pages"]:
        for item in page["items"]:
            if item.get("deleted"):
                continue
            original = item.get("confirmed_text") or item.get("text") or ""
            if not original:
                continue
            segs = _extract_cjk_segments(original)
            for seg in segs:
                if seg not in seen_cjk:
                    seen_cjk.add(seg)
                    unique_cjk.append(seg)

    logger.info(
        f"Translating {len(unique_cjk)} unique CJK segments with backend={backend}"
    )

    # 2) 先用术语词典命中一部分，其余交给 translator
    cjk_map: Dict[str, str] = {}
    to_translate: List[str] = []

    for seg in unique_cjk:
        term = lookup_term(seg)
        if term is not None:
            cjk_map[seg] = term
        else:
            to_translate.append(seg)

    logger.info(
        f"术语词典命中 {len(cjk_map)} 条，剩余 {len(to_translate)} 条交给 {backend} 翻译"
    )

    if to_translate:
        translated_segments = translator.translate_batch(to_translate)
        for seg, eng in zip(to_translate, translated_segments):
            cjk_map[seg] = eng

    # 3) 为每个 item 构造 translated_text
    translated_pages: List[Dict] = []
    for page in data["pages"]:
        new_items: List[Dict] = []
        for item in page["items"]:
            if item.get("deleted"):
                continue
            original = item.get("confirmed_text") or item.get("text") or ""
            if not original:
                continue

            segs = _extract_cjk_segments(original)
            if not segs:
                # 没有任何 CJK，说明这行是纯英文/数字/符号 → 完全跳过
                continue

            eng_parts: List[str] = []
            for seg in segs:
                eng_parts.append(cjk_map.get(seg, seg))

            translated_text = " ".join(eng_parts).strip()
            if not translated_text:
                continue

            new_items.append(
                {
                    "id": item["id"],
                    "page_index": item["page_index"],
                    "bbox": item["bbox"],
                    "original_text": original,
                    "translated_text": translated_text,
                    "score": item.get("score", 1.0),
                    "deleted": False,
                }
            )

        translated_pages.append(
            {
                "page_index": page["page_index"],
                "width": page["width"],
                "height": page["height"],
                "image_path": page["image_path"],
                "items": new_items,
            }
        )

    # 4) 输出 JSON
    meta = data.get("meta", {})
    meta["source"] = "confirmed"
    meta["translated_backend"] = backend

    translated_data = {"meta": meta, "pages": translated_pages}

    if out_json is None:
        base_input = Path(meta.get("input_path", path)).stem
        out_path = path.with_name(f"{base_input}_translated.json")
    else:
        out_path = Path(out_json).resolve()

    with out_path.open("w", encoding="utf-8") as f:
        json.dump(translated_data, f, ensure_ascii=False, indent=2)

    logger.info(f"Translated JSON saved to {out_path}")
    return str(out_path)
