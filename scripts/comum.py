"""O que os scripts compartilham: onde estão o FFmpeg e o ffprobe, e a configuração da transcrição.

Ordem para achar o FFmpeg: variável de ambiente FFMPEG/FFPROBE → ffmpeg-full do Homebrew (Mac, tem libass)
→ o que estiver no PATH (Windows: o do winget, Gyan.FFmpeg).
"""
import json
import os
import shutil
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
CONFIG = SKILL_DIR / "config.json"
_FFMPEG_FULL_MAC = Path("/opt/homebrew/opt/ffmpeg-full/bin")


def _achar(nome):
    if os.environ.get(nome.upper()):
        return os.environ[nome.upper()]
    if (_FFMPEG_FULL_MAC / nome).exists():
        return str(_FFMPEG_FULL_MAC / nome)
    return shutil.which(nome) or nome  # sem nada, o erro aparece ao rodar, com o nome do programa


FFMPEG = _achar("ffmpeg")
FFPROBE = _achar("ffprobe")


def ler_config():
    """config.json gravado pelo setup.py: {"transcricao": "mlx|local|groq|openai", "dispositivo": "cuda|cpu"}."""
    if CONFIG.exists():
        return json.loads(CONFIG.read_text(encoding="utf-8"))
    return {}
