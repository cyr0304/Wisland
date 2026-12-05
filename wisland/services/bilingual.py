"""中英文本互译，优先使用本机模型。"""
from __future__ import annotations

import re
from functools import lru_cache
from importlib.util import find_spec

import httpx

from ..core.config import ROOT

ENDPOINT = "https://translate.googleapis.com/translate_a/single"
LANGUAGES = {"zh-CN": "en", "en": "zh-CN"}
MODEL_PAIRS = {"zh-CN": "zh_en", "en": "en_zh"}
MODEL_ROOT = ROOT / "models" / "translation"
MAX_TEXT_LENGTH = 2000
MAX_SEGMENT_TOKENS = 120
SENTENCE_BREAK = re.compile(r"(?<=[。！？])\s*|(?<=[.!?])\s+")


def offline_available(source: str) -> bool:
    model = MODEL_ROOT / MODEL_PAIRS[source]
    return ((model / "sentencepiece.model").is_file()
            and (model / "model" / "model.bin").is_file()
            and find_spec("ctranslate2") is not None
            and find_spec("sentencepiece") is not None)


@lru_cache(maxsize=2)
def _offline_model(source: str):
    import ctranslate2
    import sentencepiece

    model = MODEL_ROOT / MODEL_PAIRS[source]
    tokenizer = sentencepiece.SentencePieceProcessor(model_file=str(model / "sentencepiece.model"))
    translator = ctranslate2.Translator(str(model / "model"), device="cpu", intra_threads=2)
    return tokenizer, translator


def _translate_offline(text: str, source: str) -> str:
    tokenizer, translator = _offline_model(source)
    lines = []
    separator = " " if source == "zh-CN" else ""
    for line in text.splitlines():
        if not line.strip():
            lines.append(line)
            continue
        tokens = [tokenizer.encode(sentence, out_type=str)
                  for sentence in SENTENCE_BREAK.split(line) if sentence.strip()]
        chunks = [segment[i:i + MAX_SEGMENT_TOKENS] for segment in tokens
                  for i in range(0, len(segment), MAX_SEGMENT_TOKENS)]
        translated = translator.translate_batch(chunks, beam_size=3, max_batch_size=16,
                                                max_decoding_length=320)
        sentences = [tokenizer.decode(item.hypotheses[0]).replace("\u2581", " ").strip()
                     for item in translated]
        lines.append(separator.join(sentences))
    return "\n".join(lines).strip()


def translate(text: str, source: str) -> str:
    if source not in LANGUAGES:
        raise ValueError("请选择中文或英文作为原文语言")
    text = text.strip()
    if not text or len(text) > MAX_TEXT_LENGTH:
        raise ValueError(f"请输入 1–{MAX_TEXT_LENGTH} 字的原文")
    if offline_available(source):
        try:
            result = _translate_offline(text, source)
        except (ImportError, OSError, RuntimeError, ValueError) as exc:
            raise RuntimeError("本机翻译模型加载或运行失败") from exc
        if not result:
            raise RuntimeError("本机翻译模型未返回译文")
        return result
    response = httpx.post(ENDPOINT, params={"client": "gtx", "sl": source, "tl": LANGUAGES[source], "dt": "t"},
                          data={"q": text}, timeout=12.0)
    response.raise_for_status()
    try:
        result = "".join(row[0] for row in response.json()[0] if isinstance(row[0], str)).strip()
    except (ValueError, IndexError, KeyError, TypeError):
        result = ""
    if not result:
        raise RuntimeError("翻译服务未返回译文")
    return result
