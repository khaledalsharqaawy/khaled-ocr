#!/usr/bin/env bash
# real screen capture of a real GTK window in Xvfb, real tesseract (ara+eng), fake auto-tts recording the spoken text
T=$(mktemp -d); mkdir -p $T/bin $T/home; export HOME=$T/home OCR_CONF=$T/c OCR_CACHE=$T/k
P="$(cd "$(dirname "$0")/../payload" && pwd)"; H="$(cd "$(dirname "$0")" && pwd)"
cat > $T/bin/auto-tts <<'X'
#!/usr/bin/env bash
[ "$1" = speak ] && echo "SPOKE: $(cat)" >> $OCR_CACHE/spoken.txt
X
chmod +x $T/bin/auto-tts; export PATH=$T/bin:$PATH; mkdir -p $OCR_CACHE
python3 $H/shot_win.py "Hello world, this is a test." "Screen reader works well" "مرحبا بكم في مصر" "الحمد لله على كل حال" &
WP=$!; sleep 2
WID=$(xdotool search --name '^test$' | head -1); xdotool windowfocus $WID 2>/dev/null; sleep 0.5
echo "== window"; python3 $P/ocr_cli.py window --nogui
echo "== screen"; python3 $P/ocr_cli.py screen --nogui
echo "== spoken:"; cat $OCR_CACHE/spoken.txt
kill $WP
