#!/usr/bin/env python3
"""Renderiza um corte em 1080x1920 num passe só de FFmpeg por versão.

Uso: render.py PASTA ID [--versao padrao|cronologica|teaser|ambas] [--forcar] [--so-share]

Lê cortes.json, reframe/ID.json e legendas/ID-<versao>.ass e grava render/ID-<versao>.mp4.
Depois grava a cópia de entrega render/share/ID-<versao>.mp4 (720x1280, ≤ ~10 MB, re-encode do master).
--so-share faz só a cópia, a partir do master que já existe.
Trechos (teaser + corte) são cortados com trim/atrim, reenquadrados pedaço a pedaço pela trilha,
concatenados dentro do filter_complex, legendados (ass) e normalizados a -14 LUFS (loudnorm em 2 passes).
Os tempos são alinhados à grade de 1/30 s, para áudio e vídeo terem exatamente a mesma duração.
"""
import argparse
import json
import math
import os
import re
import subprocess
import sys
from pathlib import Path

FONTES_DIR = Path(__file__).resolve().parent.parent / "assets" / "fontes"  # fontes extras (opcional)

from comum import FFMPEG, FFPROBE  # noqa: E402
# cópia para compartilhar (WhatsApp, Slack, e-mail): alvo 9,5 MB, teto 10 MB, piso de vídeo 700 kbps
SHARE_W, SHARE_H, SHARE_ALVO, SHARE_TETO = 720, 1280, 9.5e6, 10e6
SHARE_AUDIO_K, SHARE_PISO_K = 96, 700
# Selo do canal: cartão com foto, nome e "vídeo completo no YouTube", logo abaixo da legenda. Só entra quando o
# usuário pede (--selo) e o PNG existe: ocupa muito espaço para ir em todo corte. Para usar o seu, troque o PNG.
SELO = Path(__file__).resolve().parent.parent / "assets" / "selo-canal.png"
SELO_Y, SELO_ENTRA = 1385, 0.5  # topo do selo (a legenda termina por volta de y=1340) e quando ele aparece (s)
FPS = 30
W, H = 1080, 1920


def fontsdir(pasta):
    """Opção fontsdir do filtro ass, só se houver fonte em assets/fontes (sem nada, vale a fonte do sistema).
    Caminho relativo à pasta do episódio, porque o "C:" de um caminho absoluto do Windows quebra o filtro."""
    if not any(FONTES_DIR.glob("*.[ot]tf")):
        return ""
    try:
        rel = Path(os.path.relpath(FONTES_DIR, pasta)).as_posix()
    except ValueError:  # Windows: skill e episódio em discos diferentes
        rel = FONTES_DIR.as_posix().replace(":", "\\:")
    return f":fontsdir='{rel}'"


def erro(msg):
    print(f"erro: {msg}", file=sys.stderr)
    sys.exit(1)


def grade(t):
    """Arredonda para a grade de quadros de saída (1/30 s)."""
    return round(t * FPS) / FPS


def carregar_corte(pasta, cid):
    arq = pasta / "cortes.json"
    if not arq.exists():
        erro(f"não achei {arq}")
    dados = json.loads(arq.read_text(encoding="utf-8"))
    for c in dados.get("cortes") or dados.get("candidatos") or []:
        if c["id"] == cid:
            return c
    erro(f"corte {cid} não está em {arq}")


def trechos(corte, versao):
    """Lista de (inicio, fim) em tempo da fonte, na ordem em que entram no vídeo."""
    corpo = (grade(corte["inicio"]), grade(corte["fim"]))
    if versao == "teaser":
        t = corte["teaser"]
        return [(grade(t["inicio"]), grade(t["fim"])), corpo]
    return [corpo]


def pedacos(trecho, trilha):
    """Quebra um trecho nos pedaços da trilha. Devolve [(a, b, item_da_trilha)] na grade de 1/30 s.
    Buraco na trilha usa o item mais próximo."""
    a, b = trecho
    cortes_t = sorted({a, b} | {grade(x) for it in trilha for x in (it["t0"], it["t1"]) if a < grade(x) < b})
    saida = []
    for p, q in zip(cortes_t, cortes_t[1:]):
        if q - p < 0.5 / FPS:
            continue
        meio = (p + q) / 2
        item = min(trilha, key=lambda it: 0 if it["t0"] <= meio <= it["t1"] else min(abs(it["t0"] - meio), abs(it["t1"] - meio)))
        if saida and saida[-1][2] is item:
            saida[-1] = (saida[-1][0], q, item)
        else:
            saida.append((p, q, item))
    return saida


def linha_do_tempo(pasta, corte, versao):
    """Pedaços na ordem do vídeo renderizado: [(inicio_saida, a, b, item, indice_trecho)]."""
    arq = pasta / "reframe" / f"{corte['id']}.json"
    if not arq.exists():
        erro(f"não achei {arq} (rode reframe.py antes)")
    trilha = json.loads(arq.read_text(encoding="utf-8"))["trilha"]
    if not trilha:
        erro(f"trilha vazia em {arq}")
    t, saida = 0.0, []
    for k, tr in enumerate(trechos(corte, versao)):
        for a, b, item in pedacos(tr, trilha):
            saida.append((grade(t), a, b, item, k))
            t += b - a
    return saida


def par(n):
    return int(n) // 2 * 2


def caixa(c, wf, hf):
    """crop=... seguro (dimensões pares, dentro da fonte)."""
    w, h = min(par(c["w"]), par(wf)), min(par(c["h"]), par(hf))
    x = max(0, min(int(c["x"]), wf - w))
    y = max(0, min(int(c["y"]), hf - h))
    return f"crop={w}:{h}:{x}:{y}"


def filtro_modo(i, item, wf, hf):
    """Cadeia que transforma [pi] (pedaço já cortado no tempo) em [qi] 1080x1920."""
    modo = item["modo"]
    if modo == "crop":
        return f"[p{i}]{caixa(item, wf, hf)},scale={W}:{H}:force_original_aspect_ratio=increase:flags=lanczos,crop={W}:{H},setsar=1[q{i}]"
    if modo == "split":
        c1, c2 = item["caixas"][:2]
        e = f"scale={W}:{H // 2}:force_original_aspect_ratio=increase:flags=lanczos,crop={W}:{H // 2}"
        return (f"[p{i}]split[c{i}a][c{i}b];[c{i}a]{caixa(c1, wf, hf)},{e}[s{i}a];[c{i}b]{caixa(c2, wf, hf)},{e}[s{i}b];"
                f"[s{i}a][s{i}b]vstack,setsar=1[q{i}]")
    if modo == "tela_rosto":
        # tela 16:9 na largura cheia em cima (1080x608); rosto preenchendo o resto (1080x1312), sem barras
        hr = H - 608
        return (f"[p{i}]split[t{i}a][t{i}b];[t{i}a]{caixa(item['tela'], wf, hf)},scale={W}:608:flags=lanczos,setsar=1[u{i}a];"
                f"[t{i}b]{caixa(item['rosto'], wf, hf)},scale={W}:{hr}:force_original_aspect_ratio=increase:flags=lanczos,"
                f"crop={W}:{hr},setsar=1[u{i}b];[u{i}a][u{i}b]vstack[q{i}]")
    if modo == "blur":
        # fundo: quadro cortado para 9:16, reduzido, desfocado e ampliado (mais barato que desfocar em 1080x1920)
        return (f"[p{i}]split[f{i}a][f{i}b];"
                f"[f{i}a]scale=270:480:force_original_aspect_ratio=increase,crop=270:480,boxblur=12:3,scale={W}:{H}[g{i}];"
                f"[f{i}b]scale={W}:-2:flags=lanczos[h{i}];[g{i}][h{i}]overlay=(W-w)/2:(H-h)/2,setsar=1[q{i}]")
    erro(f"modo desconhecido na trilha: {modo}")


def entradas_ffmpeg(fonte, trs):
    """Uma entrada por trecho, com busca rápida (-ss antes de -i): só decodifica o necessário e não
    precisa guardar quadros na memória quando o teaser vem antes do corte. Devolve (args, bases)."""
    args, bases = [], []
    for a, b in trs:
        base = max(0.0, math.floor(a) - 1.0)
        args += ["-ss", f"{base:.3f}", "-t", f"{b - base + 1.0:.3f}", "-i", str(fonte)]
        bases.append(base)
    return args, bases


def grafo_audio(trs, bases, loudnorm):
    n = len(trs)
    partes = []
    for k, ((a, b), base) in enumerate(zip(trs, bases)):
        d = b - a
        partes.append(f"[{k}:a]atrim=start={a - base:.6f}:end={b - base:.6f},asetpts=PTS-STARTPTS,"
                      f"afade=t=in:d=0.01,afade=t=out:st={d - 0.01:.6f}:d=0.01[y{k}]")
    partes.append("".join(f"[y{k}]" for k in range(n)) + f"concat=n={n}:v=0:a=1,{loudnorm},aresample=48000[a]")
    return ";\n".join(partes)


def medir_loudnorm(entradas, trs, bases):
    grafo = grafo_audio(trs, bases, "loudnorm=I=-14:TP=-1:LRA=11:print_format=json")
    r = subprocess.run([FFMPEG, "-hide_banner", "-nostats", *entradas,
                        "-filter_complex", grafo, "-map", "[a]", "-f", "null", "-"], capture_output=True, text=True, encoding="utf-8", errors="replace")
    m = re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", r.stderr)
    if r.returncode or not m:
        erro("medição do loudnorm falhou:\n" + r.stderr[-2000:])
    j = json.loads(m.group(0))
    return (f"loudnorm=I=-14:TP=-1:LRA=11:measured_I={j['input_i']}:measured_TP={j['input_tp']}:"
            f"measured_LRA={j['input_lra']}:measured_thresh={j['input_thresh']}:offset={j['target_offset']}:linear=true")


def renderizar(pasta, corte, versao, forcar, selo=False):
    cid = corte["id"]
    fonte = pasta / "fonte.mp4"
    ass = pasta / "legendas" / f"{cid}-{versao}.ass"
    saida = pasta / "render" / f"{cid}-{versao}.mp4"
    if not fonte.exists():
        erro(f"não achei {fonte}")
    if not ass.exists():
        erro(f"não achei {ass} (rode legenda.py antes)")
    deps = [ass, pasta / "reframe" / f"{cid}.json"]
    if saida.exists() and not forcar and all(saida.stat().st_mtime > d.stat().st_mtime for d in deps):
        print(f"já existe: {saida} (use --forcar)")
        return saida

    info = json.loads((pasta / "reframe" / f"{cid}.json").read_text(encoding="utf-8"))
    wf, hf = info.get("largura_fonte", 1920), info.get("altura_fonte", 1080)
    trs = trechos(corte, versao)
    tl = linha_do_tempo(pasta, corte, versao)
    entradas, bases = entradas_ffmpeg(fonte, trs)
    com_selo = selo and SELO.exists()

    partes = []
    for k in range(len(trs)):
        idx = [i for i, p in enumerate(tl) if p[4] == k]
        partes.append(f"[{k}:v]fps={FPS}," + (f"split={len(idx)}" if len(idx) > 1 else "null")
                      + "".join(f"[v{i}]" for i in idx))
    for i, (_, a, b, item, k) in enumerate(tl):
        p0, p1 = round((a - bases[k]) * FPS), round((b - bases[k]) * FPS)
        partes.append(f"[v{i}]trim=start_pts={p0}:end_pts={p1},setpts=PTS-STARTPTS,format=yuv420p[p{i}]")
        partes.append(filtro_modo(i, item, wf, hf))
    n = len(tl)
    legendado = "".join(f"[q{i}]" for i in range(n)) + f"concat=n={n}:v=1:a=0,ass='legendas/{cid}-{versao}.ass'" + fontsdir(pasta)
    if com_selo:  # entra subindo 36 px e com fade de 0,45 s
        partes.append(legendado + "[vl]")
        partes.append(f"[{len(trs)}:v]format=rgba,fade=in:st={SELO_ENTRA}:d=0.45:alpha=1[selo]")
        partes.append(f"[vl][selo]overlay=x=(W-w)/2:y='{SELO_Y}+36*max(0\\,1-(t-{SELO_ENTRA})/0.45)':eval=frame:shortest=1[v]")
    else:
        partes.append(legendado + "[v]")
    grafo = ";\n".join(partes) + ";\n" + grafo_audio(trs, bases, medir_loudnorm(entradas, trs, bases))

    saida.parent.mkdir(exist_ok=True)
    arq_grafo = pasta / "render" / f".{cid}-{versao}.filtro.txt"
    arq_grafo.write_text(grafo, encoding="utf-8")
    tmp = saida.with_name(f".{saida.stem}.tmp.mp4")
    cmd = [FFMPEG, "-hide_banner", "-nostats", "-loglevel", "error", "-y",
           *entradas, *(["-loop", "1", "-i", str(SELO)] if com_selo else []),
           "-/filter_complex", str(arq_grafo), "-map", "[v]", "-map", "[a]",
           "-c:v", "libx264", "-crf", "18", "-preset", "medium", "-pix_fmt", "yuv420p", "-r", str(FPS),
           "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(tmp)]
    r = subprocess.run(cmd, cwd=pasta, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode:
        tmp.unlink(missing_ok=True)
        erro(f"ffmpeg falhou em {versao} (grafo em {arq_grafo}):\n{r.stderr[-3000:]}")
    tmp.replace(saida)
    arq_grafo.unlink()
    print(f"renderizado: {saida} ({sum(b - a for a, b in trs):.2f} s, {n} pedaço(s){', com selo do canal' if com_selo else ''})")
    return saida


def compartilhar(master, forcar):
    """Cópia de entrega 720x1280 em render/share/, re-encode do master em 2 passes mirando 9,5 MB."""
    if not master.exists():
        erro(f"não achei {master} (renderize antes)")
    saida = master.parent / "share" / master.name
    if saida.exists() and not forcar and saida.stat().st_mtime > master.stat().st_mtime:
        print(f"já existe: {saida} (use --forcar)")
        return saida
    r = subprocess.run([FFPROBE, "-v", "error", "-select_streams", "v:0", "-show_entries",
                        "stream=bit_rate:format=duration", "-of", "json", str(master)], capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode:
        erro(f"ffprobe falhou em {master}:\n{r.stderr[-1000:]}")
    j = json.loads(r.stdout)
    dur = float(j["format"]["duration"])
    # bitrate total do alvo, menos áudio e ~2% de overhead do mp4; nunca acima do vídeo do master
    # (corte estático tem master leve e a cópia sairia maior que ele sem ganhar nada)
    alvo_k = max(SHARE_PISO_K, int(SHARE_ALVO * 8 / dur / 1000 * 0.98 - SHARE_AUDIO_K))
    master_k = int(int(j["streams"][0].get("bit_rate") or 10**9) / 1000)
    video_k = min(alvo_k, master_k)
    saida.parent.mkdir(exist_ok=True)
    tmp = saida.with_name(f".{saida.stem}.tmp.mp4")
    log = saida.with_name(f".{saida.stem}.2pass")
    base = [FFMPEG, "-hide_banner", "-nostats", "-loglevel", "error", "-y", "-i", str(master),
            "-vf", f"scale={SHARE_W}:{SHARE_H}:flags=lanczos,fps={FPS},format=yuv420p",
            "-c:v", "libx264", "-preset", "medium", "-b:v", f"{video_k}k",
            "-maxrate", f"{video_k * 2}k", "-bufsize", f"{video_k * 2}k", "-passlogfile", str(log)]
    passes = [base + ["-pass", "1", "-an", "-f", "null", "-"],
              base + ["-pass", "2", "-c:a", "aac", "-b:a", f"{SHARE_AUDIO_K}k", "-movflags", "+faststart", str(tmp)]]
    try:
        for cmd in passes:
            r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
            if r.returncode:
                erro(f"ffmpeg falhou na cópia de {master.name}:\n{r.stderr[-2000:]}")
        tmp.replace(saida)
    finally:  # logs do 2 passes e .tmp não sobram nem com erro ou Ctrl-C
        for f in saida.parent.glob(f"{log.name}*"):
            f.unlink(missing_ok=True)
        tmp.unlink(missing_ok=True)
    mb = saida.stat().st_size / 1e6
    teto = ", limitado pelo master" if video_k < alvo_k else ""
    print(f"share: {saida} ({mb:.2f} MB, {dur:.1f} s, vídeo {video_k} kbps{teto})")
    if saida.stat().st_size > SHARE_TETO:
        print(f"aviso: {saida.name} passou de 10 MB ({mb:.2f} MB): com {dur:.0f} s o piso de {SHARE_PISO_K} kbps não cabe")
    return saida


def main():
    ap = argparse.ArgumentParser(description="Renderiza o corte em 1080x1920 (um passe por versão).")
    ap.add_argument("pasta", type=Path)
    ap.add_argument("id")
    # padrão: a teaser; a cronológica só quando o corte não tem teaser
    ap.add_argument("--versao", choices=["padrao", "cronologica", "teaser", "ambas"], default="padrao")
    ap.add_argument("--forcar", action="store_true")
    ap.add_argument("--selo", action="store_true", help="põe o selo do canal (assets/selo-canal.png); só quando o usuário pedir")
    ap.add_argument("--so-share", action="store_true", help="só refaz a cópia 720p a partir do master existente")
    a = ap.parse_args()
    pasta = a.pasta.expanduser().resolve()
    corte = carregar_corte(pasta, a.id)
    if a.versao == "padrao":
        a.versao = "teaser" if corte.get("teaser") else "cronologica"
    versoes = ["cronologica", "teaser"] if a.versao == "ambas" else [a.versao]
    if "teaser" in versoes and not corte.get("teaser"):
        if a.versao == "teaser":
            erro(f"corte {a.id} não tem teaser")
        versoes.remove("teaser")
    if a.so_share:
        feitos = [pasta / "render" / f"{a.id}-{v}.mp4" for v in versoes]
        for f, v in zip(feitos, versoes):  # --so-share não refaz master; só avisa se está velho
            deps = [pasta / "legendas" / f"{a.id}-{v}.ass", pasta / "reframe" / f"{a.id}.json"]
            velhos = [d.name for d in deps if f.exists() and d.exists() and d.stat().st_mtime > f.stat().st_mtime]
            if velhos:
                print(f"aviso: {f.name} é mais velho que {', '.join(velhos)}; rode sem --so-share para refazer o master")
    else:
        feitos = [renderizar(pasta, corte, v, a.forcar, a.selo) for v in versoes]
    copias = [compartilhar(f, a.forcar) for f in feitos]
    print("ok: " + ", ".join(str(f) for f in feitos + copias))


if __name__ == "__main__":
    main()
