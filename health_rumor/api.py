# -*- coding: utf-8 -*-
"""零依赖 HTTP API 与静态页面服务（Python 标准库）。"""
from __future__ import annotations

import json
import mimetypes
import os
import sys
import traceback
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from . import __version__
from .config import MAX_BATCH_ITEMS, STATIC_DIR
from .llm import LLMUnavailableError
from .pipeline import get_analyzer

MAX_BODY_BYTES = 1_500_000


class APIHandler(BaseHTTPRequestHandler):
    server_version = f"HealthRumorGuard/{__version__}"
    protocol_version = "HTTP/1.1"

    # ------------------------------------------------------------- utilities
    def _send_json(self, data: dict | list, status: int = 200) -> None:
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(body)

    def _error(self, message: str, status: int = 400, code: str | None = None) -> None:
        payload = {"error": message, "status": status}
        if code:
            payload["code"] = code
        self._send_json(payload, status=status)

    def _read_json(self) -> dict:
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            raise ValueError("Content-Length 无效")
        if length <= 0:
            return {}
        if length > MAX_BODY_BYTES:
            raise ValueError("请求体过大")
        raw = self.rfile.read(length)
        try:
            data = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValueError(f"请求体必须是 UTF-8 JSON：{exc}") from exc
        if not isinstance(data, dict):
            raise ValueError("请求体必须是 JSON 对象")
        return data

    def _serve_static(self, path: str) -> None:
        rel = path.lstrip("/") or "index.html"
        if rel == "":
            rel = "index.html"
        base = STATIC_DIR.resolve()
        target = (base / rel).resolve()
        if target != base and base not in target.parents:
            self._error("非法路径", HTTPStatus.FORBIDDEN)
            return
        if not target.is_file():
            self._error("页面不存在", HTTPStatus.NOT_FOUND)
            return
        content = target.read_bytes()
        mime = mimetypes.guess_type(str(target))[0] or "application/octet-stream"
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", mime + ("; charset=utf-8" if mime.startswith("text/") or "javascript" in mime else ""))
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(content)

    # ------------------------------------------------------------------ HTTP
    def do_OPTIONS(self) -> None:  # noqa: N802
        self.send_response(HTTPStatus.NO_CONTENT)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        path = parsed.path
        query = parse_qs(parsed.query)
        try:
            if path in {"/", "/index.html"}:
                self._serve_static("index.html")
                return
            if path.startswith("/static/"):
                self._serve_static(path[len("/static/"):])
                return
            if path == "/api/health":
                try:
                    analyzer = get_analyzer()
                except LLMUnavailableError as exc:
                    self._send_json(
                        {
                            "status": "llm_unavailable",
                            "code": "LLM_UNAVAILABLE",
                            "product": "康谣智鉴",
                            "version": __version__,
                            "llm_required": True,
                            "llm_enabled": False,
                            "error": str(exc),
                        },
                        status=HTTPStatus.SERVICE_UNAVAILABLE,
                    )
                    return
                claim_mode = analyzer.claim_settings.mode
                pipeline = "claims" if claim_mode in {"always", "claims"} and analyzer.llm.enabled else "legacy"
                mode_label = (
                    "claims+llm+local_kb"
                    if pipeline == "claims"
                    else "llm+rules+rag"
                    if analyzer.llm.enabled
                    else "rules+rag (degraded)"
                )
                self._send_json(
                    {
                        "status": "ok",
                        "product": "康谣智鉴",
                        "version": __version__,
                        "mode": mode_label,
                        "pipeline": pipeline,
                        "claim_mode": claim_mode,
                        "claim_available": analyzer.llm.enabled,
                        "claim_max_claims": analyzer.claim_settings.max_claims,
                        "claim_batch_max_items": analyzer.claim_settings.batch_max_items,
                        "evidence_providers": list(analyzer.claim_settings.providers),
                        "model_knowledge_enabled": analyzer.llm.enabled,
                        "llm_required": analyzer.require_llm,
                        "llm_enabled": analyzer.llm.enabled,
                        "llm_model": analyzer.llm.settings.model,
                        "knowledge_facts": len(analyzer.kb),
                        "knowledge_total_cards": getattr(analyzer.kb, "total_cards", len(analyzer.kb)),
                        "knowledge_version": getattr(analyzer.kb, "fingerprint", ""),
                        "taxonomy_version": analyzer.taxonomy.version,
                    }
                )
                return
            if path == "/api/taxonomy":
                self._send_json(get_analyzer(require_llm=False).taxonomy.public_dict())
                return
            if path == "/api/samples":
                self._send_json(self._load_samples())
                return
            if path == "/api/knowledge":
                q = (query.get("q") or [""])[0].strip()
                health_topic = (query.get("health_topic") or [""])[0].strip()
                try:
                    limit = min(20, max(1, int((query.get("limit") or ["8"])[0])))
                except ValueError as exc:
                    raise ValueError("limit 必须是整数") from exc
                analyzer = get_analyzer(require_llm=False)
                if q:
                    search_k = min(50, limit * 5) if health_topic else limit
                    hits = analyzer.kb.search(q, top_k=search_k)
                    if health_topic:
                        hits = [h for h in hits if health_topic in h.fact.health_topics][:limit]
                    self._send_json(
                        {
                            "query": q,
                            "health_topic": health_topic,
                            "results": [
                                {**h.to_public(), "match_type": h.match_type, "score": round(h.score, 4)}
                                for h in hits
                            ],
                        }
                    )
                else:
                    facts = analyzer.kb.facts
                    if health_topic:
                        facts = [f for f in facts if health_topic in f.health_topics]
                    self._send_json(
                        {
                            "query": "",
                            "health_topic": health_topic,
                            "results": [fact.to_public() for fact in facts[:limit]],
                        }
                    )
                return
            if path == "/api/meta":
                self._send_json(
                    {
                        "platforms": list(get_analyzer(require_llm=False).taxonomy.meta.get("platforms", {}).keys()),
                        "techniques": list(get_analyzer(require_llm=False).taxonomy.meta.get("techniques", {}).keys()),
                        "audiences": sorted(get_analyzer(require_llm=False).taxonomy.valid_labels("C9")),
                    }
                )
                return
            self._error("接口不存在", HTTPStatus.NOT_FOUND)
        except LLMUnavailableError as exc:
            self._error(str(exc), HTTPStatus.SERVICE_UNAVAILABLE, code="LLM_UNAVAILABLE")
        except Exception as exc:  # pragma: no cover - 兜底
            traceback.print_exc(file=sys.stderr)
            self._error(f"服务器内部错误：{exc}", HTTPStatus.INTERNAL_SERVER_ERROR)

    def do_POST(self) -> None:  # noqa: N802
        path = urlparse(self.path).path
        try:
            if path == "/api/analyze":
                body = self._read_json()
                text = str(body.get("text", "") or "").strip()
                meta = body.get("meta")
                if not isinstance(meta, dict):
                    meta = {k: body[k] for k in ("platform", "account_count", "views", "techniques", "declared_audience") if k in body}
                analyzer = get_analyzer()
                result = analyzer.analyze(text, meta=meta, use_llm=bool(body.get("use_llm", True)))
                self._send_json(result)
                return
            if path == "/api/batch":
                body = self._read_json()
                items = body.get("items")
                if not isinstance(items, list) or not items:
                    raise ValueError("items 必须是非空数组")
                use_llm = bool(body.get("use_llm", True))
                analyzer = get_analyzer()
                claim_active = (
                    analyzer.claim_settings.mode in {"always", "claims"}
                    and use_llm
                    and analyzer.llm.enabled
                )
                limit_items = (
                    analyzer.claim_settings.batch_max_items if claim_active else MAX_BATCH_ITEMS
                )
                if len(items) > limit_items:
                    raise ValueError(f"单批最多 {limit_items} 条")
                results = analyzer.analyze_batch(items, use_llm=use_llm)
                self._send_json({"count": len(results), "results": results})
                return
            self._error("接口不存在", HTTPStatus.NOT_FOUND)
        except ValueError as exc:
            self._error(str(exc), HTTPStatus.BAD_REQUEST)
        except LLMUnavailableError as exc:
            self._error(str(exc), HTTPStatus.SERVICE_UNAVAILABLE, code="LLM_UNAVAILABLE")
        except Exception as exc:  # pragma: no cover - 兜底
            traceback.print_exc(file=sys.stderr)
            self._error(f"服务器内部错误：{exc}", HTTPStatus.INTERNAL_SERVER_ERROR)

    def _load_samples(self) -> list[dict]:
        path = Path(__file__).resolve().parent.parent / "data" / "samples" / "cases.jsonl"
        if not path.is_file():
            return []
        samples = []
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                item = json.loads(line)
                samples.append(
                    {
                        "id": item.get("id"),
                        "title": item.get("title"),
                        "text": item.get("text"),
                        "meta": item.get("meta", {}),
                        "note": item.get("note", ""),
                    }
                )
        return samples

    def log_message(self, fmt: str, *args) -> None:
        sys.stderr.write(f"[{self.log_date_time_string()}] {self.address_string()} {fmt % args}\n")


class APIServer(ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True


def make_server(host: str = "127.0.0.1", port: int = 8000) -> APIServer:
    return APIServer((host, port), APIHandler)


def run_server(host: str = "127.0.0.1", port: int = 8000) -> None:
    try:
        analyzer = get_analyzer()
    except LLMUnavailableError as exc:
        print("启动失败：大模型为必需组件，但尚未配置。")
        print(f"原因：{exc}")
        print("")
        print("请复制 .env.example 为 .env，并填写：")
        print("  HRG_LLM_BASE_URL=https://api.deepseek.com/v1")
        print("  HRG_LLM_API_KEY=你的密钥")
        print("  HRG_LLM_MODEL=deepseek-chat")
        print("")
        print("本地模型可使用 Ollama：")
        print("  HRG_LLM_BASE_URL=http://127.0.0.1:11434/v1 HRG_LLM_MODEL=qwen2.5:7b python app.py")
        print("仅测试可临时设置 HRG_ALLOW_DEGRADED=1（正式运行不要使用）。")
        raise SystemExit(1)
    server = make_server(host, port)
    actual_host, actual_port = server.server_address[:2]
    print(f"康谣智鉴已启动：http://{actual_host}:{actual_port}")
    if analyzer.require_llm:
        print(f"大模型：{analyzer.llm.settings.model} @ {analyzer.llm.settings.base_url}")
    else:
        print("警告：当前为降级模式（仅规则 + RAG），仅用于测试；正式运行请配置大模型。")
    print("按 Ctrl+C 停止。健康检查：/api/health")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n正在停止……")
    finally:
        server.server_close()


if __name__ == "__main__":
    run_server(host=os.environ.get("HRG_HOST", "127.0.0.1"), port=int(os.environ.get("HRG_PORT", "8000")))
