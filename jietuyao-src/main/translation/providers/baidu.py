# -*- coding: utf-8 -*-
"""百度翻译（Baidu Translate）Provider 适配器。

对接百度开放平台「通用文本翻译 API」：
    POST https://fanyi-api.baidu.com/api/trans/vip/translate

鉴权方式为 AppID（APPID）+ 密钥（SecretKey），签名规则：
    sign = md5(appid + q + salt + secretkey)

请求为 application/x-www-form-urlencoded 表单，返回 JSON：
    成功: {"from": "en", "to": "zh", "trans_result": [{"src": "...", "dst": "..."}]}
    失败: {"error_code": "52003", "error_msg": "UNAUTHORIZED USER"}
"""

from __future__ import annotations

import hashlib
import json
import random
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Iterator, Mapping

from core import log_error

from ..models import (
    TranslationErrorCode,
    TranslationRequest,
    TranslationResult,
    normalize_language_code,
)
from ..provider import TranslationProvider


class BaiduTranslateProvider(TranslationProvider):
    """百度翻译 API 适配器（通用翻译版）。"""

    provider_id = "baidu"
    display_name = "Baidu Translate"
    API_URL = "https://fanyi-api.baidu.com/api/trans/vip/translate"
    # 通用翻译接口单次请求正文上限约为 6000 字节，留出安全余量。
    MAX_Q_BYTES = 5000

    # 应用内语言代码（normalize 后为 BCP-47 风格） -> 百度语言代码
    _LANGUAGE_CODES: dict[str, str] = {
        "zh-Hans": "zh",
        "zh-CN": "zh",
        "zh-Hant": "cht",
        "zh-TW": "cht",
        "en": "en",
        "en-US": "en",
        "en-GB": "en",
        "ja": "jp",
        "ko": "kor",
        "vi": "vie",
        "de": "de",
        "fr": "fra",
        "es": "spa",
        "it": "it",
        "pt": "pt",
        "pt-BR": "pt",
        "pt-PT": "pt",
        "ru": "ru",
        "pl": "pl",
        "nl": "nl",
        "tr": "tr",
        "th": "th",
        "ar": "ar",
        "id": "id",
        "uk": "uk",
    }

    # Baidu 错误码 -> 应用内错误分类
    _ERROR_MAP: dict[str, TranslationErrorCode] = {
        "52001": TranslationErrorCode.NETWORK_ERROR,   # 请求超时
        "52002": TranslationErrorCode.UNKNOWN,          # 系统错误
        "52003": TranslationErrorCode.AUTH_FAILED,      # 未授权用户
        "54000": TranslationErrorCode.INVALID_REQUEST,  # 必填参数为空
        "54001": TranslationErrorCode.AUTH_FAILED,      # 签名错误
        "54003": TranslationErrorCode.RATE_LIMITED,     # 访问频率受限
        "54004": TranslationErrorCode.QUOTA_EXCEEDED,   # 账户余额不足
        "54005": TranslationErrorCode.RATE_LIMITED,     # 长query请求频繁
        "58000": TranslationErrorCode.AUTH_FAILED,      # 客户端IP非法
        "58001": TranslationErrorCode.UNSUPPORTED_LANGUAGE,  # 语种方向不支持
        "58002": TranslationErrorCode.UNKNOWN,          # 服务当前已关闭
        "58003": TranslationErrorCode.UNKNOWN,          # 翻译引擎当前已关闭
        "58004": TranslationErrorCode.NETWORK_ERROR,    # 应用总请求超量
        "58005": TranslationErrorCode.UNSUPPORTED_LANGUAGE,  # 不支持的语种
    }

    def __init__(self, config: Mapping[str, Any]):
        self._app_id = str(config.get("app_id", "") or "").strip()
        self._secret_key = str(config.get("secret_key", "") or "").strip()

    def is_configured(self) -> bool:
        return bool(self._app_id and self._secret_key)

    def translate(self, request: TranslationRequest) -> TranslationResult:
        if not request.text or not request.text.strip():
            return self._error(
                TranslationErrorCode.INVALID_REQUEST, "Text is empty"
            )
        if not self.is_configured():
            return self._error(
                TranslationErrorCode.NOT_CONFIGURED,
                "百度翻译 AppID / SecretKey 未配置",
            )

        target = self._to_baidu_code(request.target_lang)
        src = (
            self._to_baidu_code(request.source_lang)
            if request.source_lang
            else "auto"
        )

        results: list[str] = []
        detected = ""
        for chunk in self._split_text(request.text, self.MAX_Q_BYTES):
            payload = self._build_form(chunk, src, target)
            try:
                data = self._request(payload, request.timeout)
            except Exception as exc:  # noqa: BLE001 - 统一转成翻译错误
                log_error(
                    f"百度翻译请求失败: {exc}", "BaiduTranslate"
                )
                return self._error(
                    TranslationErrorCode.UNKNOWN, f"翻译失败: {exc}"
                )
            result = self._parse(data)
            if not result.success:
                return result
            results.append(result.translated_text)
            if not detected:
                detected = result.detected_source_lang

        return TranslationResult(
            success=True,
            translated_text="".join(results),
            detected_source_lang=detected or "",
        )

    # ── 请求构造 ──────────────────────────────────────
    def _build_form(self, text: str, src: str, target: str) -> dict[str, str]:
        salt = str(random.randint(1_000_000, 9_999_999))
        sign_raw = f"{self._app_id}{text}{salt}{self._secret_key}"
        sign = hashlib.md5(sign_raw.encode("utf-8")).hexdigest()
        return {
            "q": text,
            "from": src,
            "to": target,
            "appid": self._app_id,
            "salt": salt,
            "sign": sign,
        }

    def _request(self, form: dict[str, str], timeout: int) -> dict[str, Any]:
        body = urllib.parse.urlencode(form).encode("utf-8")
        http_request = urllib.request.Request(
            url=self.API_URL,
            data=body,
            method="POST",
            headers={
                "Content-Type": "application/x-www-form-urlencoded; charset=utf-8",
                "User-Agent": "jietuyao/2.0 (Baidu Translate)",
            },
        )
        try:
            with urllib.request.urlopen(
                http_request, timeout=timeout
            ) as response:
                raw = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            # 百度以 200 返回业务错误码；这里兜底 HTTP 错误。
            log_error(
                f"百度翻译 HTTP {exc.code}: {exc.reason}", "BaiduTranslate"
            )
            return {"error_code": str(exc.code), "error_msg": str(exc.reason)}
        except urllib.error.URLError as exc:
            reason = getattr(exc, "reason", exc)
            log_error(
                f"百度翻译网络错误: {reason}", "BaiduTranslate"
            )
            return {"network_error": str(reason)}
        except (ValueError, UnicodeDecodeError) as exc:
            log_error(
                f"百度翻译响应解析失败: {exc}", "BaiduTranslate"
            )
            return {"parse_error": str(exc)}
        return raw

    def _parse(self, data: dict[str, Any]) -> TranslationResult:
        if not isinstance(data, dict):
            return self._error(
                TranslationErrorCode.UNKNOWN, "百度翻译响应格式错误"
            )

        # 业务错误码
        err_code = data.get("error_code")
        if err_code:
            err_msg = str(data.get("error_msg", "") or "unknown")
            mapped = self._ERROR_MAP.get(str(err_code), TranslationErrorCode.UNKNOWN)
            return self._error(mapped, f"[{err_code}] {err_msg}")

        # 网络 / 解析错误（由 _request 兜底写入的键）
        if "network_error" in data:
            return self._error(
                TranslationErrorCode.NETWORK_ERROR,
                f"网络错误: {data['network_error']}",
            )
        if "parse_error" in data:
            return self._error(
                TranslationErrorCode.UNKNOWN, data["parse_error"]
            )

        trans_result = data.get("trans_result")
        if not isinstance(trans_result, list) or not trans_result:
            return self._error(
                TranslationErrorCode.UNKNOWN, "百度翻译返回结果为空"
            )
        translated = str(trans_result[0].get("dst", "") or "")
        if not translated:
            return self._error(
                TranslationErrorCode.UNKNOWN, "百度翻译返回结果为空"
            )
        # 百度回传的是 BCP-47 风格语言码（zh/en/jp 等），这里原样归一化。
        detected = normalize_language_code(data.get("from", "") or "") or ""
        return TranslationResult(
            success=True,
            translated_text=translated,
            detected_source_lang=detected,
        )

    @classmethod
    def _to_baidu_code(cls, language_code: str) -> str:
        return cls._LANGUAGE_CODES.get(language_code, language_code.lower())

    @staticmethod
    def _split_text(text: str, max_bytes: int) -> Iterator[str]:
        """按 UTF-8 字节数安全切分文本，避免超出接口 q 长度限制。"""
        current: list[str] = []
        current_bytes = 0
        for ch in text:
            ch_bytes = len(ch.encode("utf-8"))
            if current and current_bytes + ch_bytes > max_bytes:
                yield "".join(current)
                current = []
                current_bytes = 0
            current.append(ch)
            current_bytes += ch_bytes
        if current:
            yield "".join(current)

    @staticmethod
    def _error(
        code: TranslationErrorCode, message: str
    ) -> TranslationResult:
        return TranslationResult(
            success=False,
            error_code=code,
            error_message=message,
        )
