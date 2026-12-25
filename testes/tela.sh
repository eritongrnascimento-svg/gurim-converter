#!/bin/bash
# Testa a janela fora da tela, com configuração e pastas temporárias. Uso: tela.sh [claro|escuro]
cd "$(dirname "$0")" || exit 1
A="$PWD"; T="$(mktemp -d)"; mkdir -p "$T/cfg" "$T/Vídeos" "$T/src" "$A/imagens" "$T/run"; chmod 700 "$T/run"
printf 'XDG_VIDEOS_DIR="%s"\n' "$T/Vídeos" > "$T/cfg/user-dirs.dirs"
f="ffmpeg -nostdin -v error -y -f lavfi"; s="-f lavfi -i sine=440:r=48000:d"; q=mandelbrot
$f -i $q=s=1920x1080:r=60 $s=12 -t 12 -c:v libx264 -preset ultrafast -pix_fmt yuv420p -c:a aac "$T/src/Abertura do canal.mp4"
$f -i cellauto=s=1920x1080:r=60 $s=20 -t 20 -c:v libsvtav1 -preset 12 -pix_fmt yuv420p -c:a aac "$T/src/Gravação da tela.mkv" 2>/dev/null
$f -i $q=s=2560x1440:r=30:start_scale=1 $s=5 -t 5 -c:v libx265 -preset ultrafast -pix_fmt yuv420p10le -x265-params log-level=error -c:a pcm_s16le "$T/src/Entrevista câmera 2.mov"
$f -i gradients=s=1920x1080:r=30 $s=2 -t 2 -c:v prores_aw -c:a pcm_s16le "$T/src/Vinheta final.mov"
head -c 5000 /dev/urandom > "$T/src/quebrado.mp4"
export XDG_RUNTIME_DIR="$T/run"   # nada do teste encosta nos soquetes da sessão
broadwayd -a 127.0.0.1 -p 8097 :97 >/dev/null 2>&1 & B=$!; sleep 1
R=0
for t in ${1:-escuro claro}; do
  rm -rf "$T/cfg/gurim" "$T/Vídeos/Convertidos"
  GIO_USE_VFS=local NO_AT_BRIDGE=1 GDK_BACKEND=broadway BROADWAY_DISPLAY=:97 XDG_CONFIG_HOME="$T/cfg" GURIM_TEMA=$t GSETTINGS_BACKEND=memory \
    timeout 200 dbus-run-session -- python3 -I -B tela.py "$A/imagens" "$T/src" 2>"$T/erro.txt" || R=1
  grep -v "dconf\|^$\|Broadway" "$T/erro.txt" | tail -15
done
kill $B; rm -rf "$T"; exit $R
