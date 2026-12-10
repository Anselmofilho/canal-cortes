"""Transcreve fonte.mp4 com tempo por palavra.

Grava PASTA/audio16k.wav (mono 16 kHz) e PASTA/transcricao.json (formato em references/contrato.md).
Uso: transcrever.py PASTA [--idioma pt|en] [--motor mlx|local|groq|openai] [--forcar]

Motores (o padrão vem do config.json que o setup.py grava):
  mlx     mlx-whisper, local, só Mac com chip Apple
  local   faster-whisper, local, GPU NVIDIA (cuda) ou só processador (cpu)
  groq    API do Groq (whisper-large-v3-turbo), precisa de GROQ_API_KEY
  openai  API da OpenAI (whisper-1), precisa de OPENAI_API_KEY
Todos usam o mesmo modelo de base (Whisper large-v3, turbo exceto o whisper-1) e os mesmos blocos de ~5 min.
"""
import argparse
import io
import json
import os
import re
import subprocess
import sys
import time
import wave
from pathlib import Path

import numpy as np

from comum import FFMPEG, ler_config

MODELOS = {"mlx": "mlx-community/whisper-large-v3-turbo", "local": "large-v3-turbo",
           "groq": "whisper-large-v3-turbo", "openai": "whisper-1"}
APIS = {"groq": ("https://api.groq.com/openai/v1", "GROQ_API_KEY"), "openai": (None, "OPENAI_API_KEY")}
NOMES_IDIOMA = {"portuguese": "pt", "english": "en", "spanish": "es"}  # as APIs devolvem o nome por extenso
# O modelo deriva: depois de alguns minutos passa a soltar pedaços de 2-3 palavras sem pontuação, e o
# texto anterior (usado como contexto) mantém a deriva. Sem contexto (condition_on_previous_text=False)
# a pontuação cai no episódio inteiro. O que funcionou no teste: blocos de ~5 min, cada um começando
# com um prompt pontuado no idioma (reancora o estilo).
BLOCO = 300
GRUDA = re.compile(r"-\w|\.\d|[^\w¿¡\"'“(\[]+$")
PROMPTS = {
    "pt": "Olá, sejam bem-vindos. Hoje vamos conversar sobre isso, não é? Sim. Então, vamos lá: como é que funciona?",
    "en": "Hi, welcome back. Today we're talking about this, right? Yes. So, let's get into it: how does it work?",
    "es": "Hola, bienvenidos. Hoy vamos a hablar de esto, ¿verdad? Sí. Entonces, vamos allá: ¿cómo funciona?",
}


def erro(msg):
    print(f"erro: {msg}", file=sys.stderr)
    sys.exit(1)


def atualizado(saida, entrada):
    return saida.exists() and saida.stat().st_mtime >= entrada.stat().st_mtime


def extrair_audio(fonte, wav):
    print("extraindo áudio mono 16 kHz...", flush=True)
    tmp = wav.with_suffix(".tmp.wav")
    r = subprocess.run([FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-i", str(fonte),
                        "-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(tmp)])
    if r.returncode != 0:
        tmp.unlink(missing_ok=True)
        erro("ffmpeg falhou ao extrair o áudio")
    tmp.replace(wav)


def ler_wav(wav):
    # Lê o wav direto (o mlx-whisper chamaria o ffmpeg do PATH, que pode não ser o ffmpeg-full).
    with wave.open(str(wav)) as f:
        if f.getnchannels() != 1 or f.getframerate() != 16000 or f.getsampwidth() != 2:
            erro(f"{wav.name} não é mono 16 kHz 16 bits; rode com --forcar")
        dados = f.readframes(f.getnframes())
    return np.frombuffer(dados, np.int16).astype(np.float32) / 32768.0


def blocos(audio):
    """Fronteiras dos blocos: a cada ~BLOCO s, no trecho de 100 ms mais silencioso a ±15 s do alvo."""
    rms = np.sqrt((audio[: len(audio) // 1600 * 1600].reshape(-1, 1600) ** 2).mean(1))
    cortes, alvo = [0], BLOCO
    while alvo < len(rms) / 10 - BLOCO / 2:
        i0, i1 = int((alvo - 15) * 10), int((alvo + 15) * 10)
        cortes.append((i0 + int(np.argmin(rms[i0:i1]))) * 1600 + 800)
        alvo = cortes[-1] / 16000 + BLOCO
    return list(zip(cortes, cortes[1:] + [len(audio)]))


def limpar(segs, duracao):
    """Palavras em ordem, sem sobreposição, sem espaços; segmentos com tempos das próprias palavras."""
    palavras, segmentos = [], []
    for seg, desloc in segs:
        ini_seg = len(palavras)
        for p in seg.get("words") or []:
            w = p["word"].strip()
            if not w:
                continue
            s = min(max(float(p["start"]) + desloc, 0.0), duracao)
            e = min(max(float(p["end"]) + desloc, 0.0), duracao)
            if palavras and s < palavras[-1]["e"]:
                s = palavras[-1]["e"]          # sobreposição: empurra o início para o fim da anterior
            e = max(e, s)                        # tempo invertido vira palavra de duração zero
            if len(palavras) > ini_seg and GRUDA.match(w):
                # o tokenizador solta "bem -vindos", "manter -se", "90 %", "1 .500": volta a juntar
                palavras[-1]["w"] += w
                palavras[-1]["e"] = round(e, 3)
                continue
            palavras.append({"w": w, "s": round(s, 3), "e": round(e, 3)})
        doseg = palavras[ini_seg:]
        if not doseg:
            continue                             # segmento sem palavras (alucinação vazia)
        segmentos.append({"s": doseg[0]["s"], "e": doseg[-1]["e"],
                          "texto": " ".join(p["w"] for p in doseg)})
    return palavras, segmentos


def _dlls_nvidia():
    """Windows: o faster-whisper (ctranslate2) procura cuBLAS/cuDNN no PATH; os do pip ficam em nvidia/*/bin."""
    if os.name != "nt":
        return
    import importlib.util
    spec = importlib.util.find_spec("nvidia")
    for raiz in (spec.submodule_search_locations if spec else []):
        for d in Path(raiz).glob("*/bin"):
            os.add_dll_directory(str(d))
            os.environ["PATH"] = str(d) + os.pathsep + os.environ["PATH"]


def motor_mlx(audio, idioma, lista):
    import mlx_whisper
    modelo = MODELOS["mlx"]
    if not idioma:
        meio = len(audio) // 2
        idioma = mlx_whisper.transcribe(audio[max(0, meio - 240000):meio + 240000],
                                        path_or_hf_repo=modelo, verbose=None)["language"]
        print(f"idioma detectado: {idioma}", flush=True)
    for i0, i1 in lista:
        r = mlx_whisper.transcribe(audio[i0:i1], path_or_hf_repo=modelo, word_timestamps=True,
                                   language=idioma, initial_prompt=PROMPTS.get(idioma), verbose=None)
        yield idioma, r["segments"]


def motor_local(audio, idioma, lista, dispositivo):
    _dlls_nvidia()
    from faster_whisper import WhisperModel
    try:
        modelo = WhisperModel(MODELOS["local"], device=dispositivo,
                              compute_type="float16" if dispositivo == "cuda" else "int8")
    except Exception as e:  # noqa: BLE001 - CUDA sem as bibliotecas da NVIDIA: segue no processador
        if dispositivo != "cuda":
            raise
        print(f"aviso: GPU indisponível ({e}); seguindo no processador (mais lento)", flush=True)
        modelo = WhisperModel(MODELOS["local"], device="cpu", compute_type="int8")
    if not idioma:
        meio = len(audio) // 2
        _, info = modelo.transcribe(audio[max(0, meio - 240000):meio + 240000])
        idioma = info.language
        print(f"idioma detectado: {idioma}", flush=True)
    for i0, i1 in lista:
        segs, _ = modelo.transcribe(audio[i0:i1], language=idioma, initial_prompt=PROMPTS.get(idioma),
                                    word_timestamps=True)
        yield idioma, [{"words": [{"word": w.word, "start": w.start, "end": w.end} for w in (sg.words or [])]}
                       for sg in segs]


def motor_api(audio, idioma, lista, qual):
    from openai import OpenAI
    base, var = APIS[qual]
    if not os.environ.get(var):
        erro(f"falta a variável de ambiente {var} (veja o passo 0 do SKILL.md)")
    cliente = OpenAI(api_key=os.environ[var], base_url=base, max_retries=4, timeout=600)

    def chamar(trecho, idioma):
        buf = io.BytesIO()
        with wave.open(buf, "wb") as f:  # wav 16 bits: 5 min dão ~9,6 MB, abaixo do limite de 25 MB das APIs
            f.setnchannels(1)
            f.setsampwidth(2)
            f.setframerate(16000)
            f.writeframes((np.clip(trecho, -1, 1) * 32767).astype(np.int16).tobytes())
        extra = {"language": idioma, "prompt": PROMPTS.get(idioma)} if idioma else {}
        r = cliente.audio.transcriptions.create(
            model=MODELOS[qual], file=("bloco.wav", buf.getvalue()), response_format="verbose_json",
            timestamp_granularities=["word", "segment"], **{k: v for k, v in extra.items() if v})
        return r.model_dump() if hasattr(r, "model_dump") else dict(r)

    if not idioma:
        meio = len(audio) // 2
        nome = (chamar(audio[max(0, meio - 240000):meio + 240000], None).get("language") or "").lower()
        idioma = NOMES_IDIOMA.get(nome, nome[:2] or None)
        print(f"idioma detectado: {idioma}", flush=True)
    for i0, i1 in lista:
        r = chamar(audio[i0:i1], idioma)
        palavras = [{"word": w["word"], "start": w["start"], "end": w["end"]} for w in r.get("words") or []]
        # as APIs devolvem as palavras soltas: reagrupa pelos segmentos, para o texto de cada um
        segs = [{"s": sg["start"], "e": sg["end"], "words": []} for sg in r.get("segments") or []] or \
               [{"s": 0, "e": float("inf"), "words": []}]
        k = 0
        for w in palavras:
            while k + 1 < len(segs) and w["start"] >= segs[k + 1]["s"]:
                k += 1
            segs[k]["words"].append(w)
        yield idioma, segs


def main():
    ap = argparse.ArgumentParser(description="Transcrição com tempo por palavra.")
    ap.add_argument("pasta", type=Path)
    ap.add_argument("--idioma", help="código do idioma (pt, en...); padrão: detectar")
    ap.add_argument("--motor", choices=list(MODELOS), help="padrão: o do config.json (setup.py)")
    ap.add_argument("--forcar", action="store_true", help="refaz mesmo se a saída já existe")
    a = ap.parse_args()
    cfg = ler_config()
    motor = a.motor or cfg.get("transcricao")
    if not motor:
        erro("nenhum motor de transcrição configurado: rode o setup.py com --transcricao")

    fonte = a.pasta / "fonte.mp4"
    wav = a.pasta / "audio16k.wav"
    saida = a.pasta / "transcricao.json"
    if not fonte.exists():
        erro(f"não achei {fonte}")
    if not a.forcar and atualizado(saida, fonte):
        print(f"ok: {saida} já existe (use --forcar para refazer)")
        return

    if a.forcar or not atualizado(wav, fonte):
        extrair_audio(fonte, wav)
    audio = ler_wav(wav)
    duracao = round(len(audio) / 16000, 3)
    print(f"transcrevendo {duracao / 60:.1f} min com {motor} ({MODELOS[motor]}), "
          f"idioma: {a.idioma or 'detectar'}...", flush=True)

    lista = blocos(audio)
    if motor == "mlx":
        gerador = motor_mlx(audio, a.idioma, lista)
    elif motor == "local":
        gerador = motor_local(audio, a.idioma, lista, cfg.get("dispositivo", "cpu"))
    else:
        gerador = motor_api(audio, a.idioma, lista, motor)
    t0, idioma, segs = time.time(), a.idioma, []
    for n, ((i0, i1), (idioma, seg_bloco)) in enumerate(zip(lista, gerador), 1):
        segs += [(seg, i0 / 16000) for seg in seg_bloco]
        print(f"bloco {n}/{len(lista)} ({i0 / 960000:.1f}–{i1 / 960000:.1f} min) pronto... "
              f"{time.time() - t0:.0f} s", flush=True)
    palavras, segmentos = limpar(segs, duracao)
    if not palavras:
        erro("o ASR não devolveu nenhuma palavra (vídeo sem fala?)")

    dados = {"idioma": idioma, "duracao": duracao, "modelo": f"{motor}:{MODELOS[motor]}",
             "palavras": palavras, "segmentos": segmentos}
    tmp = saida.with_suffix(".tmp")
    tmp.write_text(json.dumps(dados, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(saida)
    print(f"ok: {saida} · idioma {dados['idioma']} · {len(palavras)} palavras · "
          f"{len(segmentos)} segmentos · {time.time() - t0:.0f} s")


if __name__ == "__main__":
    main()
