#!/usr/bin/env python3
"""Prepara o vídeo-fonte em PASTA/fonte.mp4 (+ fonte.info.json), a partir de um link ou de um arquivo local.

Uso: baixar.py <link ou arquivo> PASTA [--canal @handle] [--cookies chrome|firefox|edge]

Link: baixa na melhor resolução com o yt-dlp do venv.
Arquivo local (o bruto da gravação, por exemplo): copia .mp4 como está; outro formato é remuxado para mp4
(e recodificado se o remux falhar). --canal grava o dono do vídeo em fonte.info.json, que é o que liga o
selo do canal no render (num link, o yt-dlp já grava o canal sozinho).
"""
import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from comum import FFMPEG  # noqa: E402


def erro(msg):
    print(f"erro: {msg}", file=sys.stderr)
    sys.exit(1)


def de_arquivo(origem, pasta, canal):
    destino = pasta / "fonte.mp4"
    if origem.suffix.lower() == ".mp4":
        print(f"copiando {origem.name}...", flush=True)
        shutil.copy2(origem, destino)
    else:
        print(f"convertendo {origem.name} para mp4...", flush=True)
        base = [FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-i", str(origem)]
        if subprocess.run(base + ["-c", "copy", "-movflags", "+faststart", str(destino)]).returncode:
            if subprocess.run(base + ["-c:v", "libx264", "-crf", "16", "-preset", "medium", "-c:a", "aac",
                                      "-b:a", "192k", "-movflags", "+faststart", str(destino)]).returncode:
                destino.unlink(missing_ok=True)
                erro("o FFmpeg não conseguiu converter o arquivo")
    info = {"title": origem.stem, "uploader_id": canal, "origem": str(origem)}
    (pasta / "fonte.info.json").write_text(json.dumps(info, ensure_ascii=False, indent=2), encoding="utf-8")


def de_link(url, pasta, cookies):
    cmd = [sys.executable, "-m", "yt_dlp", "-f", "bv*[vcodec^=avc1]+ba[acodec^=mp4a]/bv*+ba/b",
           "-S", "res,fps", "--merge-output-format", "mp4", "--write-info-json",
           "--ffmpeg-location", str(Path(FFMPEG).parent) if Path(FFMPEG).is_absolute() else FFMPEG,
           "-o", str(pasta / "fonte.%(ext)s")]
    if not shutil.which("deno") and shutil.which("node"):  # o YouTube exige um runtime de JS; deno é o padrão
        cmd += ["--js-runtimes", "node"]
    if cookies:  # só para vídeo com restrição; no Windows o Chrome costuma bloquear a leitura dos cookies
        cmd += ["--cookies-from-browser", cookies]
    if subprocess.run(cmd + [url]).returncode:
        erro("o yt-dlp falhou (vídeo privado ou com restrição? tente --cookies firefox)")


def main():
    ap = argparse.ArgumentParser(description="Prepara PASTA/fonte.mp4 a partir de um link ou arquivo.")
    ap.add_argument("origem", help="link do vídeo ou caminho de um arquivo local")
    ap.add_argument("pasta", type=Path)
    ap.add_argument("--canal", help="@ do canal dono do vídeo (arquivo local), por exemplo @Anselmo_Filho")
    ap.add_argument("--cookies", help="navegador de onde o yt-dlp lê os cookies (chrome, firefox, edge)")
    a = ap.parse_args()
    pasta = a.pasta.expanduser().resolve()
    pasta.mkdir(parents=True, exist_ok=True)
    if (pasta / "fonte.mp4").stat().st_size if (pasta / "fonte.mp4").exists() else 0:
        print(f"ok: já existe {pasta / 'fonte.mp4'}")
        return
    origem = Path(a.origem).expanduser()
    if origem.exists():
        de_arquivo(origem.resolve(), pasta, a.canal)
    elif "://" in a.origem:
        de_link(a.origem, pasta, a.cookies)
    else:
        erro(f"não achei o arquivo {origem} e isso não parece um link")
    if not (pasta / "fonte.mp4").exists():
        erro("fonte.mp4 não foi gerado")
    print(f"ok: {pasta / 'fonte.mp4'}")


if __name__ == "__main__":
    main()
