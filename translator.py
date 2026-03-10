"""语言检测 & DeepSeek AI 翻译模块"""

import logging
import re
from typing import Optional

import httpx
from langdetect import detect, LangDetectException

logger = logging.getLogger(__name__)

CHINESE_PATTERN = re.compile(r"[\u4e00-\u9fff]")
JAPANESE_KANA = re.compile(r"[\u3040-\u309f\u30a0-\u30ff]")
KOREAN_PATTERN = re.compile(r"[\uac00-\ud7a3]")


def needs_translation(text: str) -> tuple[bool, str]:
    """判断文本是否需要翻译，返回 (需要翻译, 检测到的语言)
    
    策略：只要文本中存在非中文字符（日文假名、韩文、或langdetect判定为非中文），就翻译。
    签名档中的中文不影响判断。
    """
    if not text.strip():
        return False, "empty"

    # 直接检测是否包含日文假名 → 一定翻译
    if JAPANESE_KANA.search(text):
        return True, "ja"

    # 检测是否包含韩文 → 一定翻译
    if KOREAN_PATTERN.search(text):
        return True, "ko"

    # 去掉签名档后再判断（签名通常在 -- 或多个 - 之后）
    body = _strip_signature(text)

    # 如果去掉签名后主体文本有少量中文+大量非中文字母，需要翻译
    chinese_count = len(CHINESE_PATTERN.findall(body))
    alpha_count = sum(1 for c in body if c.isascii() and c.isalpha())

    if alpha_count > 20 and chinese_count < alpha_count * 0.3:
        try:
            lang = detect(body[:2000])
        except LangDetectException:
            lang = "unknown"
        if not lang.startswith("zh"):
            return True, lang

    # langdetect 最终判定
    try:
        lang = detect(body[:2000])
    except LangDetectException:
        return False, "unknown"

    if lang.startswith("zh"):
        return False, lang

    return True, lang


def _strip_signature(text: str) -> str:
    """移除邮件签名档（常见分隔符之后的内容）"""
    separators = [
        "\n-- \n",
        "\n--\n",
        "\n________________________________\n",
        "\n----",
    ]
    for sep in separators:
        idx = text.find(sep)
        if idx > 0 and idx < len(text) * 0.8:
            return text[:idx]
    return text


class DeepSeekTranslator:
    def __init__(self, config: dict):
        self.api_key = config.get("api_key", "")
        self.api_base = config.get("api_base", "https://api.deepseek.com/v1")
        self.model = config.get("model", "deepseek-chat")
        self.target_language = config.get("target_language", "zh-CN")
        self.enabled = config.get("enabled", True) and bool(self.api_key)
        if self.enabled:
            logger.info("DeepSeek 翻译已启用 (model: %s)", self.model)
        else:
            logger.warning("DeepSeek 翻译未启用（缺少 API Key 或已禁用）")

    def translate(self, text: str) -> Optional[str]:
        if not self.enabled or not text.strip():
            return None

        should_translate, lang = needs_translation(text)
        if not should_translate:
            logger.debug("文本为中文(%s)，跳过翻译", lang)
            return None

        logger.info("检测到语言: %s，开始翻译...", lang)
        return self._call_api(text)

    def _call_api(self, text: str) -> Optional[str]:
        prompt = (
            f"请将以下文本翻译成简体中文，保持原文格式和段落结构，只输出译文，不要添加任何解释：\n\n{text}"
        )

        try:
            with httpx.Client(timeout=60) as client:
                resp = client.post(
                    f"{self.api_base}/chat/completions",
                    headers={
                        "Authorization": f"Bearer {self.api_key}",
                        "Content-Type": "application/json",
                    },
                    json={
                        "model": self.model,
                        "messages": [
                            {"role": "system", "content": "你是一个专业的翻译助手，擅长将各种语言翻译为地道的简体中文。"},
                            {"role": "user", "content": prompt},
                        ],
                        "temperature": 0.1,
                        "max_tokens": 4096,
                    },
                )
                resp.raise_for_status()
                data = resp.json()
                translated = data["choices"][0]["message"]["content"].strip()
                logger.info("翻译完成 (%d -> %d 字符)", len(text), len(translated))
                return translated
        except httpx.HTTPStatusError as e:
            logger.error("DeepSeek API 错误: %s %s", e.response.status_code, e.response.text[:200])
            return None
        except Exception as e:
            logger.error("翻译失败: %s", e)
            return None
