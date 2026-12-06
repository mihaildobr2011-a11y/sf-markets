#!/usr/bin/env bash
# Установщик для Linux и macOS: ./install.sh
set -e
cd "$(dirname "$0")"
PY=""
for c in python3.13 python3.12 python3.11 python3.10 python3; do
  if command -v "$c" >/dev/null 2>&1; then PY="$c"; break; fi
done
if [ -z "$PY" ]; then
  echo "Не найден Python 3.10+. Установите его: Ubuntu — sudo apt install python3 python3-venv; macOS — brew install python"
  exit 1
fi
"$PY" -c 'import sys; assert sys.version_info >= (3, 10), "нужен Python 3.10 или новее"'
echo "→ Создаю окружение .venv ($("$PY" -V))"
"$PY" -m venv .venv
. .venv/bin/activate
python -m pip install --upgrade pip -q
echo "→ Ставлю statsforecast и остальное (1–3 минуты)"
pip install -r requirements.txt -q
python -c "import statsforecast; print('✔ Готово: statsforecast', statsforecast.__version__)"
cat > start.sh <<'EOS'
#!/usr/bin/env bash
cd "$(dirname "$0")" && . .venv/bin/activate && python run.py "$@"
EOS
chmod +x start.sh
echo "Запуск: ./start.sh   (или ./start.sh crypto BTC --interval 1h, ./start.sh moex SBER, ./start.sh all)"
