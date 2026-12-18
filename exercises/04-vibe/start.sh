#!/usr/bin/env bash
# 演習1の作業用のフォルダを、リポジトリの外に作ります
set -euo pipefail
W=~/environment/vibe1
mkdir -p "$W" && cd "$W"
[ -d .git ] || git init -q
cp ~/environment/dxsec-lab/exercises/04-vibe/指示文.txt .
echo "作業用のフォルダを作りました：$W"
echo "次に、コマンド集の「第4コマ　Codex を起動する」を貼り付けてください"
