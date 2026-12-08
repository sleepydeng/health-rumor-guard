# -*- coding: utf-8 -*-
"""OpenAI-compatible chat client used by legacy review and claim pipeline.

Standard library only. The client is intentionally small: JSON POST, tolerant
JSON extraction, usage parsing, and optional one-shot retries.
"""
from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field

from .config import LLMSettings


class LLMError(RuntimeError):
    def __init__(self, message: str, *, status: int | None = None, retryable: bool = False):
        super().__init__(message)
        self.status = status
        self.retryable = retryable


@dataclass
class LLMResponse:
    content: str
    raw: dict
    model: str
    usage: dict = field(default_factory=dict)
    elapsed_ms: int = 0


class LLMClient:
    def __init__(self, settings: LLMSettings | None = None):
        self.settings = settings or LLMSettings.from_env()

    @property
    def enabled(self) -> bool:
        return self.settings.enabled

    def endpoint(self) -> str:
        base = self.settings.base_url.rstrip("/")
        if base.endswith("/chat/completions"):
            return base
        if base.endswith("/v1"):
            return base + "/chat/completions"
        return base + "/v1/chat/completions"

    def _post(self, payload: dict, *, timeout: int | None = None) -> dict:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers = {"Content-Type": "application/json"}
        if self.settings.api_key:
            headers["Authorization"] = f"Bearer {self.settings.api_key}"
        request = urllib.request.Request(self.endpoint(), data=data, headers=headers, method="POST")
        with urllib.request.urlopen(request, timeout=timeout or self.settings.timeout) as response:
            return json.loads(response.read().decode("utf-8", errors="replace"))

    @staticmethod
    def _content(raw: dict) -> str:
        choices = raw.get("choices")
        if not isinstance(choices, list) or not choices:
            raise LLMError("大模型响应缺少 choices")
        message = choices[0].get("message", {}) if isinstance(choices[0], dict) else {}
        content = message.get("content", "")
        if isinstance(content, list):
            content = "".join(
                str(item.get("text", "")) if isinstance(item, dict) else str(item)
                for item in content
            )
        if not isinstance(content, str) or not content.strip():
            raise LLMError("大模型响应缺少 content")
        return content

    @staticmethod
    def _usage(raw: dict) -> dict:
        usage = raw.get("usage", {})
        if not isinstance(usage, dict):
            return {}
        cleaned = {}
        for key in ("prompt_tokens", "completion_tokens", "total_tokens"):
            try:
                cleaned[key] = int(usage.get(key, 0) or 0)
            except (TypeError, ValueError):
                cleaned[key] = 0
        return cleaned

    def chat(
        self,
        messages: list[dict],
        *,
        max_tokens: int = 1200,
        temperature: float | None = None,
        response_format: dict | None = None,
        timeout: int | None = None,
        model: str | None = None,
        purpose: str = "chat",
    ) -> LLMResponse:
        if not self.enabled:
            raise LLMError("大模型未配置", retryable=False)
        payload = {
            "model": model or self.settings.model,
            "messages": messages,
            "temperature": self.settings.temperature if temperature is None else temperature,
            "max_tokens": max_tokens,
        }
        if response_format is not None:
            payload["response_format"] = response_format
        elif self.settings.json_mode:
            payload["response_format"] = {"type": "json_object"}

        attempts = 1 + max(0, min(1, int(self.settings.retries)))
        last_error: Exception | None = None
        started = time.perf_counter()
        for attempt in range(attempts):
            try:
                raw = self._post(payload, timeout=timeout)
                return LLMResponse(
                    content=self._content(raw),
                    raw=raw,
                    model=str(raw.get("model") or payload["model"]),
                    usage=self._usage(raw),
                    elapsed_ms=int((time.perf_counter() - started) * 1000),
                )
            except urllib.error.HTTPError as exc:
                detail = exc.read().decode("utf-8", errors="replace")[:300]
                last_error = LLMError(
                    f"大模型 HTTP {exc.code}：{detail}",
                    status=exc.code,
                    retryable=exc.code == 429 or exc.code >= 500,
                )
            except (urllib.error.URLError, TimeoutError) as exc:
                last_error = LLMError(f"大模型连接失败：{exc}", retryable=True)
            except (KeyError, IndexError, json.JSONDecodeError, ValueError) as exc:
                last_error = LLMError(f"大模型返回解析失败：{exc}", retryable=False)
            if attempt + 1 < attempts and isinstance(last_error, LLMError) and last_error.retryable:
                time.sleep(0.5)
                continue
            break
        raise last_error or LLMError("大模型调用失败", retryable=False)

    def chat_json(self, messages: list[dict], **kwargs) -> tuple[dict, LLMResponse]:
        response = self.chat(messages, **kwargs)
        return self.extract_json(response.content), response

    @staticmethod
    def extract_json(content: str | list) -> dict:
        if isinstance(content, list):
            content = "".join(
                str(item.get("text", "")) if isinstance(item, dict) else str(item)
                for item in content
            )
        content = str(content or "").strip()
        content = re.sub(r"^```(?:json)?\s*", "", content)
        content = re.sub(r"\s*```$", "", content)
        start, end = content.find("{"), content.rfind("}")
        if start < 0 or end <= start:
            raise ValueError("大模型未返回 JSON 对象")
        fragment = content[start:end + 1]
        try:
            return json.loads(fragment, strict=False)
        except json.JSONDecodeError:
            repaired = re.sub(r",\s*([}\]])", r"\1", fragment)
            return json.loads(repaired, strict=False)
