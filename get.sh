#!/usr/bin/env bash
# Загрузчик для Linux и macOS:
#   curl -fsSL https://raw.githubusercontent.com/mihaildobr2011-a11y/sf-markets/main/get.sh | bash
# Скачивает проект в ~/sf-markets (повторный запуск — обновление), устанавливает и подсказывает, как запустить.
set -e
REPO="mihaildobr2011-a11y/sf-markets"
DEST="${SF_DIR:-$HOME/sf-markets}"
echo "→ Скачиваю последнюю версию в $DEST"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
if command -v curl >/dev/null 2>&1; then
  curl -fsSL "https://github.com/$REPO/archive/refs/heads/main.tar.gz" -o "$TMP/sf.tgz"
else
  wget -qO "$TMP/sf.tgz" "https://github.com/$REPO/archive/refs/heads/main.tar.gz"
fi
tar -xzf "$TMP/sf.tgz" -C "$TMP"
mkdir -p "$DEST"
cp -R "$TMP/sf-markets-main/." "$DEST/"
cd "$DEST"
chmod +x install.sh
./install.sh
echo
echo "Готово! Запуск: $DEST/start.sh"
