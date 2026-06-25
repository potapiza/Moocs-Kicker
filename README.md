# moocs-cli

INIAD MOOCs用のCLI/TUIツールの骨組みです。

## 目的

- まずはファイル構造だけ作る
- 実装はこれから自分で書く
- 通常のcmd/Powershellっぽさを避けるため、将来は `moocs shell` で専用対話シェル/TUIを作る

## セットアップ

```powershell
uv sync
```

## 実行予定コマンド

```powershell
uv run moocs --help
uv run moocs shell
uv run moocs download --mock
uv run moocs courses --mock
uv run moocs auth status
```

## テスト

```powershell
uv run pytest
uv run ruff check .
uv run ruff format .
```
