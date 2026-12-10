#!/usr/bin/env python3
"""QA automático dos renders de um corte.

Uso: qa.py PASTA ID [--forcar]

Para cada render/ID-<versao>.mp4 existente grava qa/ID-<versao>.json e qa/ID-<versao>/NN.jpg:
dimensões e duração (ffprobe), LUFS integrado e true peak (ebur128), primeiro quadro preto
(blackdetect), silêncio inicial (silencedetect) e frames: o primeiro, e 1 antes e 1 depois de cada
junção (teaser→corte e troca de enquadramento). Imprime um resumo. Não substitui ouvir as junções.
"""
import argparse
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from comum import FFPROBE  # noqa: E402
from render import FFMPEG, FPS, carregar_corte, erro, linha_do_tempo, trechos  # noqa: E402



def sondar(mp4):
    r = subprocess.run([FFPROBE, "-v", "error", "-show_entries",
                        "stream=codec_type,codec_name,width,height,avg_frame_rate,duration:format=duration",
                        "-of", "json", str(mp4)], capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode:
        erro(f"ffprobe falhou em {mp4}:\n{r.stderr}")
    j = json.loads(r.stdout)
    v = next((s for s in j["streams"] if s["codec_type"] == "video"), {})
    a = next((s for s in j["streams"] if s["codec_type"] == "audio"), {})
    return j["format"], v, a


def analisar(mp4):
    """Um passe: ebur128 + silencedetect no áudio, blackdetect no vídeo."""
    r = subprocess.run([FFMPEG, "-hide_banner", "-nostats", "-i", str(mp4),
                        "-vf", "blackdetect=d=0:pix_th=0.10",
                        "-af", "ebur128=peak=true:framelog=quiet,silencedetect=n=-40dB:d=0.1",
                        "-f", "null", "-"], capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode:
        erro(f"análise falhou em {mp4}:\n{r.stderr[-2000:]}")
    log = r.stderr
    resumo = log.split("Summary:")[-1]
    lufs = re.search(r"I:\s+(-?[\d.]+|-inf) LUFS", resumo)
    tp = re.search(r"Peak:\s+(-?[\d.]+|-inf) dBFS", resumo)
    pretos = [float(x) for x in re.findall(r"black_start:\s*(-?[\d.]+)", log)]
    sil_ini = re.findall(r"silence_start:\s*(-?[\d.e-]+)", log)
    sil_fim = re.findall(r"silence_end:\s*(-?[\d.]+)", log)
    silencio = 0.0
    if sil_ini and float(sil_ini[0]) <= 0.05:
        silencio = round(float(sil_fim[0]), 3) if sil_fim else None  # None: silêncio até o fim
    return (float(lufs.group(1)) if lufs else None, float(tp.group(1)) if tp else None,
            bool(pretos and pretos[0] <= 1 / FPS), silencio)


def extrair_frames(mp4, quadros, pasta_frames):
    """quadros: números de quadro (30 fps) em ordem crescente; grava 00.jpg, 01.jpg..."""
    if pasta_frames.exists():
        shutil.rmtree(pasta_frames)
    pasta_frames.mkdir(parents=True)
    sel = "+".join(f"eq(n\\,{q})" for q in quadros)
    r = subprocess.run([FFMPEG, "-hide_banner", "-loglevel", "error", "-i", str(mp4),
                        "-vf", f"select={sel},scale=720:-2", "-fps_mode", "passthrough", "-q:v", "3",
                        "-start_number", "0", str(pasta_frames / "%02d.jpg")], capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode:
        erro(f"extração de frames falhou em {mp4}:\n{r.stderr[-2000:]}")
    return sorted(pasta_frames.glob("*.jpg"))


def checar(pasta, corte, versao, forcar):
    cid = corte["id"]
    mp4 = pasta / "render" / f"{cid}-{versao}.mp4"
    saida = pasta / "qa" / f"{cid}-{versao}.json"
    if saida.exists() and not forcar and saida.stat().st_mtime > mp4.stat().st_mtime:
        print(f"já existe: {saida} (use --forcar)")
        return json.loads(saida.read_text(encoding="utf-8"))

    fmt, v, a = sondar(mp4)
    duracao = float(fmt["duration"])
    esperado = sum(b - a_ for a_, b in trechos(corte, versao))
    lufs, tp, preto, silencio = analisar(mp4)

    # junções: começo de cada pedaço depois do primeiro (teaser→corte ou troca de enquadramento)
    tl = linha_do_tempo(pasta, corte, versao)
    juncoes = []
    for (t, _, _, item, k), (_, _, _, item_ant, k_ant) in zip(tl[1:], tl):
        juncoes.append((t, "teaser→corte" if k != k_ant else f"{item_ant['modo']}→{item['modo']}"))
    quadros = sorted({0} | {q for t, _ in juncoes for q in (round(t * FPS) - 1, round(t * FPS))})
    frames = extrair_frames(mp4, quadros, pasta / "qa" / f"{cid}-{versao}")

    problemas = []
    if (v.get("width"), v.get("height")) != (1080, 1920):
        problemas.append(f"dimensão {v.get('width')}x{v.get('height')}, esperado 1080x1920")
    if v.get("codec_name") != "h264" or a.get("codec_name") != "aac":
        problemas.append(f"codecs {v.get('codec_name')}/{a.get('codec_name')}, esperado h264/aac")
    if v.get("avg_frame_rate") != "30/1":
        problemas.append(f"fps {v.get('avg_frame_rate')}, esperado 30")
    if abs(duracao - esperado) > 0.1:
        problemas.append(f"duração {duracao:.2f} s, esperado {esperado:.2f} s")
    if v.get("duration") and a.get("duration") and abs(float(v["duration"]) - float(a["duration"])) > 0.1:
        problemas.append(f"áudio ({float(a['duration']):.3f} s) e vídeo ({float(v['duration']):.3f} s) com durações diferentes")
    if lufs is None or abs(lufs + 14) > 1.0:
        problemas.append(f"volume {lufs} LUFS, esperado -14 ± 1")
    if tp is None or tp > -0.5:
        problemas.append(f"true peak {tp} dBTP, esperado ≤ -1")
    if preto:
        problemas.append("primeiro frame preto")
    if silencio is None or silencio > 0.6:
        problemas.append(f"silêncio inicial de {silencio if silencio is not None else 'todo o vídeo'} s")
    if len(frames) != len(quadros):
        problemas.append(f"extraí {len(frames)} de {len(quadros)} frames")

    res = {"ok": not problemas, "largura": v.get("width"), "altura": v.get("height"),
           "duracao": round(duracao, 3), "lufs": lufs, "true_peak": tp,
           "primeiro_frame_preto": preto, "silencio_inicial_s": silencio, "problemas": problemas,
           "frames": [str(f.relative_to(pasta)) for f in frames],
           "juncoes": [{"t": round(t, 3), "tipo": tipo} for t, tipo in juncoes]}
    saida.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    return res


def main():
    ap = argparse.ArgumentParser(description="QA automático dos renders de um corte.")
    ap.add_argument("pasta", type=Path)
    ap.add_argument("id")
    ap.add_argument("--forcar", action="store_true")
    a = ap.parse_args()
    pasta = a.pasta.expanduser().resolve()
    corte = carregar_corte(pasta, a.id)
    versoes = [v for v in ("cronologica", "teaser") if (pasta / "render" / f"{a.id}-{v}.mp4").exists()]
    if not versoes:
        erro(f"nenhum render de {a.id} em {pasta / 'render'} (rode render.py antes)")
    (pasta / "qa").mkdir(exist_ok=True)
    ruins = 0
    for v in versoes:
        r = checar(pasta, corte, v, a.forcar)
        ruins += not r["ok"]
        print(f"{a.id}-{v}: {'OK' if r['ok'] else 'PROBLEMAS'} · {r['largura']}x{r['altura']} · {r['duracao']:.2f} s · "
              f"{r['lufs']} LUFS · TP {r['true_peak']} · silêncio inicial {r['silencio_inicial_s']} s")
        for p in r["problemas"]:
            print(f"  - {p}")
        for j in r.get("juncoes", []):
            print(f"  junção em {j['t']:.2f} s ({j['tipo']}): ouvir e olhar")
        print(f"  frames: {pasta / 'qa' / f'{a.id}-{v}'}")
    print(f"ok: qa de {len(versoes)} versão(ões) de {a.id}, {ruins} com problemas")


if __name__ == "__main__":
    main()
