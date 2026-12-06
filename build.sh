#!/usr/bin/env bash
# 打包 cdg（在对应平台上运行）
#   ./build.sh
# Linux/macOS 产物：dist/cdg
set -euo pipefail
cd "$(dirname "$0")"

rm -rf build dist

python3 -m PyInstaller build.spec --clean --noconfirm

echo "=== 验证 ==="
./dist/cdg --version
echo
echo "完成: dist/cdg"
ls -lh dist/cdg
