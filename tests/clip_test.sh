#!/usr/bin/env bash
# clipboard bitmap and copied-file (file manager) paths, with the real xclip
P="$(cd "$(dirname "$0")/../payload" && pwd)"; T=$(mktemp -d); export HOME=$T OCR_CONF=$T/c OCR_CACHE=$T/k; mkdir -p $T/k
cp /tmp/cap_win.png "$T/صورة تجربة.png"
xclip -selection clipboard -t image/png -i /tmp/cap_win.png; sleep .3
python3 -c "
import sys; sys.path.insert(0,'$P'); import ocr_core as O
p=O.clipboard_image_or_file(); print('bitmap ->', p and p.endswith('.png'), p and __import__('os').path.getsize(p))"
printf 'copy\nfile://%s' "$(python3 -c "import urllib.parse,sys;print(urllib.parse.quote('$T/صورة تجربة.png'))")" | xclip -selection clipboard -t x-special/mate-copied-files -i; sleep .3
python3 -c "
import sys; sys.path.insert(0,'$P'); import ocr_core as O
print('copied file ->', O.clipboard_image_or_file())"
printf '' | xclip -selection clipboard -i; sleep .2
python3 -c "
import sys; sys.path.insert(0,'$P'); import ocr_core as O
print('empty clipboard ->', O.clipboard_image_or_file())"
