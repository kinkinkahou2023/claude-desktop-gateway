#!/usr/bin/env bash
# 安装并配置 claude-desktop-gateway
set -euo pipefail

cd "$(dirname "$0")"

echo "==> 安装依赖"
python3 -m pip install -e .

echo "==> 自检"
python3 -m claude_desktop_gateway --version
python3 tests/test_all.py

echo
echo "完成。常用命令："
echo "  cdg status    查看当前配置"
echo "  cdg doctor    全面诊断"
echo "  cdg apply --url https://<host>:<port> --key <key>"
