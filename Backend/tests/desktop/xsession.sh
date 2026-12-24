#!/bin/sh
# The desktop of tests/integration/test_desktop_real.py: shows the test what reaches it.
shared="${PAMX_SHARED:-/tmp/pamx}"
xterm &
while sleep 0.5; do
  timeout 2 xclip -o -selection clipboard > "$shared/.new" 2>/dev/null && mv "$shared/.new" "$shared/pasted"
  if [ -s "$shared/say" ] && ! cmp -s "$shared/say" ~/said; then
    cp "$shared/say" ~/said
    xclip -i -selection clipboard < ~/said
  fi
  # For a look after a failure.
  timeout 2 ls -laR ~/thinclient_drives > "$shared/drives.log" 2>&1
  for drive in ~/thinclient_drives/*; do
    if [ -f "$drive/in.txt" ] && [ ! -f "$drive/out.txt" ]; then
      cat "$drive/in.txt" > "$shared/drive"
      echo done > "$drive/out.txt"
    fi
  done
done
