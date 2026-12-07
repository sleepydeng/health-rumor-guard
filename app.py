# -*- coding: utf-8 -*-
"""康谣智鉴 Web 服务入口：python app.py"""
from __future__ import annotations

import argparse

from health_rumor.api import run_server


def main() -> None:
    parser = argparse.ArgumentParser(description="康谣智鉴 · 健康科普谣言检测与分级处置系统")
    parser.add_argument("--host", default="127.0.0.1", help="监听地址，默认 127.0.0.1")
    parser.add_argument("--port", type=int, default=8000, help="监听端口，默认 8000")
    args = parser.parse_args()
    run_server(args.host, args.port)


if __name__ == "__main__":
    main()
