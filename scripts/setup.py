#!/usr/bin/env python3
"""Instala e verifica as dependências do canal-de-cortes no Mac, Windows ou Linux.

Uso:
  setup.py --detectar                        mostra o que há na máquina e as opções de transcrição; não instala nada
  setup.py --transcricao mlx|local|groq|openai   instala tudo e grava a escolha em config.json

O que instala: FFmpeg com libass (queima a legenda), um runtime de JavaScript para o yt-dlp (deno), e um
venv em SKILL_DIR/.venv com numpy, opencv, mediapipe, yt-dlp e o pacote do motor de transcrição.
Mac: Homebrew. Windows: winget. Linux: avisa o que falta (apt/dnf) e não instala pacote do sistema.
"""
import argparse
import json
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from comum import CONFIG, SKILL_DIR  # noqa: E402

SISTEMA = platform.system()  # Darwin, Windows, Linux
MAC_APPLE = SISTEMA == "Darwin" and platform.machine() == "arm64"
VENV = SKILL_DIR / ".venv"
PY_VENV = VENV / ("Scripts/python.exe" if SISTEMA == "Windows" else "bin/python")
BASE = ["numpy", "opencv-python", "mediapipe", "yt-dlp[default]"]
PACOTES = {"mlx": ["mlx-whisper"], "local": ["faster-whisper"], "groq": ["openai"], "openai": ["openai"]}
CUDA_WIN = ["nvidia-cublas-cu12", "nvidia-cudnn-cu12==9.*"]
OPCOES = {
    "mlx": "local no Mac com chip Apple (mlx-whisper): grátis e rápido",
    "local": "local com faster-whisper: grátis; rápido com placa NVIDIA, lento só com processador "
             "(1 h de áudio leva uns 20 min num processador rápido e pode passar de 1 h num notebook simples)",
    "groq": "API do Groq (whisper-large-v3-turbo): ~US$ 0,04 por hora de áudio, precisa de GROQ_API_KEY "
            "(console.groq.com/keys); o áudio sai da máquina",
    "openai": "API da OpenAI (whisper-1): ~US$ 0,36 por hora de áudio, precisa de OPENAI_API_KEY "
              "(platform.openai.com/api-keys; o login do ChatGPT no Codex não serve); o áudio sai da máquina",
}


def rodar(cmd, **kw):
    print("$ " + " ".join(map(str, cmd)), flush=True)
    return subprocess.run(cmd, **kw).returncode == 0


def tem_nvidia():
    if not shutil.which("nvidia-smi"):
        return None
    r = subprocess.run(["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    return r.stdout.strip().splitlines()[0] if r.returncode == 0 and r.stdout.strip() else None


def ffmpeg_ok():
    from comum import _achar
    ff = _achar("ffmpeg")
    try:
        r = subprocess.run([ff, "-hide_banner", "-filters"], capture_output=True, text=True,
                           encoding="utf-8", errors="replace")
    except FileNotFoundError:
        return None, False
    return ff, r.returncode == 0 and " ass " in r.stdout


def detectar():
    gpu = tem_nvidia()
    ff, libass = ffmpeg_ok()
    if MAC_APPLE:
        recomendada = "mlx"
    elif gpu:
        recomendada = "local"
    else:
        recomendada = None  # sem GPU: o usuário escolhe entre local lento e API
    info = {"sistema": f"{SISTEMA} {platform.machine()}", "python": platform.python_version(),
            "gpu_nvidia": gpu, "ffmpeg": ff, "ffmpeg_com_libass": libass,
            "runtime_js": shutil.which("deno") or shutil.which("node"),
            "chaves": {v: bool(os.environ.get(v)) for v in ("GROQ_API_KEY", "OPENAI_API_KEY")},
            "configurado": json.loads(CONFIG.read_text(encoding="utf-8")) if CONFIG.exists() else None}
    print(json.dumps(info, ensure_ascii=False, indent=2))
    print("\nOpções de transcrição (mostre ao usuário e deixe ele escolher):")
    for k, txt in OPCOES.items():
        if k == "mlx" and not MAC_APPLE:
            continue
        marca = "  ← recomendada" if k == recomendada else ""
        print(f"  {k:7} {txt}{marca}")
    if not recomendada:
        print("  (sem GPU NVIDIA: 'local' funciona, só que devagar; 'groq' é o mais barato entre as APIs)")
    print("\nDepois: setup.py --transcricao <opção>")


def instalar_sistema():
    ff, libass = ffmpeg_ok()
    js = shutil.which("deno") or shutil.which("node")
    if SISTEMA == "Darwin":
        if not shutil.which("brew"):
            sys.exit("erro: instale o Homebrew (https://brew.sh) e rode de novo")
        if not libass:
            rodar(["brew", "install", "ffmpeg-full"])
        if not js:
            rodar(["brew", "install", "deno"])
    elif SISTEMA == "Windows":
        winget = ["winget", "install", "-e", "--accept-source-agreements", "--accept-package-agreements", "--id"]
        reabrir = False
        if not libass:  # o build "full" do Gyan traz libass
            reabrir |= rodar(winget + ["Gyan.FFmpeg"])
        if not js:
            reabrir |= rodar(winget + ["DenoLand.Deno"])
        if reabrir:
            print("\nInstalei programas novos: feche e abra o terminal (ou reinicie o Codex) para o PATH "
                  "atualizar, e rode este setup de novo.")
            sys.exit(0)
    else:
        faltam = [n for n, ok in (("ffmpeg com libass", libass), ("deno ou node", js)) if not ok]
        if faltam:
            sys.exit(f"erro: instale {', '.join(faltam)} pelo gerenciador de pacotes e rode de novo")
    ff, libass = ffmpeg_ok()
    if not libass:
        sys.exit(f"erro: o FFmpeg encontrado ({ff}) não tem o filtro 'ass' (libass); instale um build completo "
                 "ou aponte a variável FFMPEG para ele")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--detectar", action="store_true")
    ap.add_argument("--transcricao", choices=list(OPCOES))
    a = ap.parse_args()
    if a.detectar or not a.transcricao:
        detectar()
        return
    if a.transcricao == "mlx" and not MAC_APPLE:
        sys.exit("erro: mlx só roda em Mac com chip Apple; escolha local, groq ou openai")
    if sys.version_info < (3, 10):
        sys.exit(f"erro: Python {platform.python_version()} é antigo demais; instale o 3.12 ou mais novo")

    instalar_sistema()
    if not PY_VENV.exists():
        rodar([sys.executable, "-m", "venv", str(VENV)]) or sys.exit("erro: não consegui criar o venv")
    dispositivo = "cuda" if a.transcricao == "local" and tem_nvidia() else "cpu"
    pacotes = BASE + PACOTES[a.transcricao] + (CUDA_WIN if dispositivo == "cuda" and SISTEMA == "Windows" else [])
    rodar([str(PY_VENV), "-m", "pip", "install", "-q", "--upgrade", "pip"])
    rodar([str(PY_VENV), "-m", "pip", "install", "-q", *pacotes]) or sys.exit("erro: pip install falhou")

    modulo = {"mlx": "mlx_whisper", "local": "faster_whisper", "groq": "openai", "openai": "openai"}[a.transcricao]
    rodar([str(PY_VENV), "-c", f"import numpy, cv2, mediapipe, yt_dlp, {modulo}"]) or \
        sys.exit("erro: algum pacote não importou")
    cfg = {"transcricao": a.transcricao}
    if a.transcricao == "local":
        cfg["dispositivo"] = dispositivo
    CONFIG.write_text(json.dumps(cfg, indent=2) + "\n", encoding="utf-8")

    var = {"groq": "GROQ_API_KEY", "openai": "OPENAI_API_KEY"}.get(a.transcricao)
    if var and not os.environ.get(var):
        como = (f'setx {var} "sua-chave"  (depois feche e abra o terminal/Codex)' if SISTEMA == "Windows"
                else f'export {var}="sua-chave"  (no ~/.zshrc ou ~/.bashrc)')
        print(f"\nfalta a chave: {como}")
    print(f"ok: setup completo · transcrição {a.transcricao}"
          + (f" ({dispositivo})" if a.transcricao == "local" else "") + f" · python do venv: {PY_VENV}")


if __name__ == "__main__":
    main()
