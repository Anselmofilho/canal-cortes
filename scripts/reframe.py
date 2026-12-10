#!/usr/bin/env python
"""reframe.py PASTA ID [--forcar]

Gera PASTA/reframe/ID.json: a trilha de enquadramento 9:16 do corte (formato em references/contrato.md).

Como decide:
- Amostra o corte a 5 fps e acha rostos + landmarks com o FaceLandmarker do MediaPipe (Tasks API;
  o mediapipe 1.1.1 não tem mais mp.solutions). Modelo baixado sozinho se faltar:
  https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task
  → SKILL_DIR/modelos/face_landmarker.task
- Trocas de plano (corte de câmera, vinheta) são achadas pela diferença entre frames a 30 fps,
  para a troca de enquadramento cair no frame certo e o rastreio recomeçar em cada plano.
- Falante ativo = rosto com mais variação da abertura da boca; só troca quando o outro tem
  ≥ 1,15× o movimento; turnos (e quaisquer trechos) menores que 1,0 s se fundem ao vizinho.
- Crop 9:16 com a altura cheia da fonte e x parado; só reenquadra quando o rosto sai da zona central.
- Rosto que some por < 2 s no mesmo plano segura a última posição; sem rosto além disso → blur.
- layout em cortes.json: tela → tudo blur; split → duas caixas (uma por rosto) quando há 2 rostos;
  rosto (ou sem layout) → crop no falante.
"""
import argparse
import json
import os
import subprocess
import sys
import urllib.request
from bisect import bisect_right
from pathlib import Path

os.environ.setdefault("GLOG_minloglevel", "2")  # menos ruído do MediaPipe no stderr
import numpy as np  # noqa: E402

SKILL_DIR = Path(__file__).resolve().parent.parent
MODELO = SKILL_DIR / "modelos" / "face_landmarker.task"
MODELO_URL = ("https://storage.googleapis.com/mediapipe-models/face_landmarker/"
              "face_landmarker/float16/1/face_landmarker.task")
from comum import FFMPEG, FFPROBE  # noqa: E402

FPS = 5                # amostragem dos rostos
LARG_ANALISE = 640     # largura do frame analisado (testado: detecta melhor que 960/1280 nesta fonte)
RAZAO_TROCA = 1.15     # o outro rosto precisa de ≥ 1,15× o movimento do atual para trocar
MARGEM_TROCA = 0.002   # e um mínimo absoluto a mais, para não trocar no ruído com os dois calados
JANELA_MOV = 3         # média do movimento em ±3 amostras (~1,4 s)
TURNO_MIN = 1.0        # s; trecho menor se funde ao vizinho
LACUNA_MAX = 2.0       # s; rosto some por menos que isso no mesmo plano → segura a posição
ZONA = 0.20            # rosto pode se afastar 20 % da largura do crop do centro antes de reenquadrar
FORA_MIN = 3           # amostras seguidas fora da zona para reenquadrar (0,6 s)
ROSTO_MIN = 0.08       # altura mínima do rosto (fração da altura): ignora foto na parede, capa de livro
CASA_MAX = 0.12        # distância máxima em x (fração da largura) para ser o mesmo rosto na amostra seguinte
FPS_CENA = 60
LIMIAR_CENA = 12.0     # diferença média (0–255) entre frames 64×36 que indica troca de plano


def erro(msg):
    print(f"erro: {msg}", file=sys.stderr)
    sys.exit(1)


def sondar(fonte):
    r = subprocess.run([FFPROBE, "-v", "error", "-select_streams", "v:0", "-show_entries",
                        "stream=width,height", "-of", "json", str(fonte)], capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode != 0:
        erro(f"ffprobe falhou: {r.stderr.strip()}")
    s = json.loads(r.stdout)["streams"][0]
    return int(s["width"]), int(s["height"])


def decodificar(fonte, inicio, dur, filtro, tam_frame):
    """Decodifica o trecho com o filtro dado e devolve os frames crus (uint8)."""
    r = subprocess.run([FFMPEG, "-v", "error", "-ss", f"{inicio:.3f}", "-t", f"{dur:.3f}", "-i", str(fonte),
                        "-an", "-vf", filtro, "-f", "rawvideo", "-"], capture_output=True)
    if r.returncode != 0:
        erro(f"ffmpeg falhou ao decodificar: {r.stderr.decode(errors='replace').strip()}")
    n = len(r.stdout) // tam_frame
    return np.frombuffer(r.stdout[:n * tam_frame], np.uint8)


def detectar_cenas(fonte, inicio, dur):
    """Tempos (absolutos) das trocas de plano. Corte seco vira uma troca; transição gradual (vinheta,
    wipe) vira duas, início e fim, para o trecho da transição ser um plano à parte e não vazar
    rosto de um plano para o outro."""
    a = decodificar(fonte, inicio, dur, f"fps={FPS_CENA},scale=64:36,format=gray", 64 * 36)
    a = a.reshape(-1, 36, 64).astype(np.float32)
    if len(a) < 2:
        return []
    d = np.abs(np.diff(a, axis=0)).mean(axis=(1, 2))
    picos = np.nonzero(d > LIMIAR_CENA)[0]
    grupos = []
    for k in picos:
        if grupos and k - grupos[-1][-1] <= FPS_CENA:  # picos a ≤ 1 s um do outro = mesma transição
            grupos[-1].append(k)
        else:
            grupos.append([k])
    trocas = []
    for g in grupos:
        if g[-1] - g[0] <= 2:
            trocas.append(max(g, key=lambda k: d[k]) + 1)
        else:
            trocas += [g[0] + 1, g[-1] + 1]
    return [round(inicio + int(k) / FPS_CENA, 3) for k in trocas]


def criar_landmarker():
    if not MODELO.exists():
        MODELO.parent.mkdir(parents=True, exist_ok=True)
        tmp = MODELO.with_suffix(".baixando")
        try:
            urllib.request.urlretrieve(MODELO_URL, tmp)
        except Exception as e:  # sem rede, URL mudou...
            erro(f"não consegui baixar o modelo de {MODELO_URL}: {e}")
        tmp.rename(MODELO)
    from mediapipe.tasks.python import BaseOptions, vision
    return vision.FaceLandmarker.create_from_options(vision.FaceLandmarkerOptions(
        base_options=BaseOptions(model_asset_path=str(MODELO)),
        running_mode=vision.RunningMode.VIDEO, num_faces=4,
        min_face_detection_confidence=0.5, min_face_presence_confidence=0.5, min_tracking_confidence=0.5))


def analisar_rostos(fonte, inicio, dur, W, H):
    """Lista por amostra (5 fps) de rostos {cx, cy, fw, fh, ab}; coordenadas em fração do quadro."""
    import mediapipe as mp
    w = LARG_ANALISE
    h = int(round(w * H / W / 2)) * 2
    frames = decodificar(fonte, inicio, dur, f"fps={FPS},scale={w}:{h},format=rgb24", w * h * 3)
    frames = frames.reshape(-1, h, w, 3)
    lm = criar_landmarker()
    amostras = []
    for i, f in enumerate(frames):
        res = lm.detect_for_video(mp.Image(image_format=mp.ImageFormat.SRGB, data=np.ascontiguousarray(f)),
                                  int(i * 1000 / FPS))
        rostos = []
        for pts in res.face_landmarks:
            xs = np.array([p.x for p in pts])
            ys = np.array([p.y for p in pts])
            fw, fh = xs.max() - xs.min(), ys.max() - ys.min()
            if fh < ROSTO_MIN:
                continue
            # abertura da boca: lábio interno de cima (13) ao de baixo (14), sobre a altura do rosto (10→152)
            boca = np.hypot((xs[13] - xs[14]) * w, (ys[13] - ys[14]) * h)
            altura = np.hypot((xs[10] - xs[152]) * w, (ys[10] - ys[152]) * h)
            rostos.append({"cx": float((xs.max() + xs.min()) / 2), "cy": float((ys.max() + ys.min()) / 2),
                           "fw": float(fw), "fh": float(fh), "ab": float(boca / max(altura, 1e-6))})
        # o modelo às vezes devolve o mesmo rosto duas vezes: fica o maior
        unicos = []
        for r in sorted(rostos, key=lambda r: -r["fh"]):
            if all(abs(r["cx"] - u["cx"]) > u["fw"] / 2 for u in unicos):
                unicos.append(r)
        amostras.append(unicos)
    lm.close()
    return amostras


def rastrear(amostras, plano):
    """Dá um id estável a cada rosto dentro do plano. Devolve lista por amostra de {id: rosto}."""
    gap = int(LACUNA_MAX * FPS)
    ultimo = {}  # id -> (plano, cx, índice)
    prox = 0
    saida = []
    for i, rostos in enumerate(amostras):
        vivos = {k: v for k, v in ultimo.items() if v[0] == plano[i] and i - v[2] <= gap}
        pares = sorted((abs(r["cx"] - v[1]), j, k) for j, r in enumerate(rostos) for k, v in vivos.items())
        usados_r, usados_id, atual = set(), set(), {}
        for dist, j, k in pares:
            if dist <= CASA_MAX and j not in usados_r and k not in usados_id:
                atual[k] = rostos[j]
                usados_r.add(j)
                usados_id.add(k)
        for j, r in enumerate(rostos):
            if j not in usados_r:
                atual[prox] = r
                prox += 1
        for k, r in atual.items():
            ultimo[k] = (plano[i], r["cx"], i)
        saida.append(atual)
    return saida


def preencher_lacunas(trilhas, plano):
    """Rosto que some por < LACUNA_MAX no mesmo plano (inclusive na borda do plano) segura a posição."""
    n, gap = len(trilhas), int(LACUNA_MAX * FPS)
    ids = {k for t in trilhas for k in t}
    for k in ids:
        idx = [i for i in range(n) if k in trilhas[i]]
        p = plano[idx[0]]
        cheio = lambda r: {**r, "ab": None}  # posição segurada não conta como movimento de boca
        for a, b in zip(idx, idx[1:]):
            if b - a - 1 <= gap:
                for i in range(a + 1, b):
                    trilhas[i][k] = cheio(trilhas[a][k])
        i = idx[0] - 1
        while i >= 0 and plano[i] == p and idx[0] - i <= gap:
            trilhas[i][k] = cheio(trilhas[idx[0]][k])
            i -= 1
        i = idx[-1] + 1
        while i < n and plano[i] == p and i - idx[-1] <= gap:
            trilhas[i][k] = cheio(trilhas[idx[-1]][k])
            i += 1


def movimento(trilhas):
    """Movimento da boca por amostra e rosto: |Δ abertura| entre amostras vizinhas, média em ±JANELA_MOV."""
    n = len(trilhas)
    bruto = [dict() for _ in range(n)]
    for i in range(1, n):
        for k, r in trilhas[i].items():
            ant = trilhas[i - 1].get(k)
            if r["ab"] is not None and ant is not None and ant["ab"] is not None:
                bruto[i][k] = abs(r["ab"] - ant["ab"])
    mov = [dict() for _ in range(n)]
    for i in range(n):
        for k in trilhas[i]:
            vals = [bruto[j][k] for j in range(max(0, i - JANELA_MOV), min(n, i + JANELA_MOV + 1)) if k in bruto[j]]
            mov[i][k] = float(np.mean(vals)) if vals else 0.0
    return mov


def escolher_falante(trilhas, mov):
    falante, atual = [], None
    for i, t in enumerate(trilhas):
        if not t:
            falante.append(None)
            continue
        melhor = max(t, key=lambda k: mov[i][k])
        if atual not in t:
            atual = melhor
        elif melhor != atual and mov[i][melhor] >= RAZAO_TROCA * mov[i][atual] + MARGEM_TROCA:
            atual = melhor
        falante.append(atual)
    return falante


def runs(chaves):
    """[(início, fim_exclusivo, chave)] de chaves iguais seguidas."""
    out = []
    for i, c in enumerate(chaves):
        if out and out[-1][2] == c:
            out[-1][1] = i + 1
        else:
            out.append([i, i + 1, c])
    return out


def fundir_curtos(chaves, plano):
    """Trechos < TURNO_MIN viram o vizinho: de preferência o do mesmo plano, senão o mais longo."""
    minimo = int(round(TURNO_MIN * FPS))
    while True:
        rs = runs(chaves)
        curtos = [r for r in rs if r[1] - r[0] < minimo]
        if len(rs) < 2 or not curtos:
            return chaves
        a, b, _ = min(curtos, key=lambda r: r[1] - r[0])
        j = rs.index([a, b, chaves[a]])
        viz = []
        if j > 0:
            viz.append((plano[a - 1] == plano[a], rs[j - 1][1] - rs[j - 1][0], rs[j - 1][2]))
        if j < len(rs) - 1:
            viz.append((plano[b] == plano[b - 1], rs[j + 1][1] - rs[j + 1][0], rs[j + 1][2]))
        nova = max(viz, key=lambda v: (v[0], v[1]))[2]
        for i in range(a, b):
            chaves[i] = nova


def dividir_por_zona(a, b, k, trilhas, cw, W):
    """Divide um trecho de crop onde o rosto sai da zona central por FORA_MIN amostras seguidas."""
    minimo = int(round(TURNO_MIN * FPS))
    cx = [trilhas[i][k]["cx"] * W if k in trilhas[i] else None for i in range(a, b)]

    def centro(de):
        vals = [v for v in cx[de:de + FPS] if v is not None] or [v for v in cx if v is not None]
        return float(np.median(vals)) if vals else W / 2

    partes, ini, c, fora = [], 0, centro(0), 0
    for j, v in enumerate(cx):
        if v is None:
            continue
        fora = fora + 1 if abs(v - c) > ZONA * cw else 0
        if fora >= FORA_MIN:
            novo = j - FORA_MIN + 1
            if novo - ini >= minimo and (b - a) - novo >= minimo:
                partes.append((a + ini, a + novo))
                ini, c, fora = novo, centro(novo), 0
    partes.append((a + ini, b))
    return partes


def par(v):
    return int(round(v / 2)) * 2


def caixa_crop(k, a, b, trilhas, W, H, cw):
    vals = [trilhas[i][k]["cx"] for i in range(a, b) if k in trilhas[i]]
    cx = float(np.median(vals)) * W if vals else W / 2
    x = min(max(par(cx - cw / 2), 0), W - cw)
    return {"modo": "crop", "x": x, "y": 0, "w": cw, "h": H}


def caixas_split(ids, a, b, trilhas, W, H):
    caixas = []
    for k in ids:
        rs = [trilhas[i][k] for i in range(a, b) if k in trilhas[i]]
        cx, cy, fh = (float(np.median([r[c] for r in rs])) for c in ("cx", "cy", "fh"))
        bh = min(max(fh * H * 2.8, 0.35 * H), H, W * 8 / 9)  # cabeça e ombros, proporção 9:8 (1080×960)
        bw = bh * 9 / 8
        bw, bh = par(bw), par(bh)
        x = min(max(par(cx * W - bw / 2), 0), W - bw)
        y = min(max(par(cy * H - 0.42 * bh), 0), H - bh)
        caixas.append((cx, {"x": x, "y": y, "w": bw, "h": bh}))
    return {"modo": "split", "caixas": [c for _, c in sorted(caixas, key=lambda c: c[0])]}  # esquerda em cima


def montar_trilha(corte, W, H, fonte):
    inicio, fim = float(corte["inicio"]), float(corte["fim"])
    layout = corte.get("layout", "rosto")
    if layout == "tela":
        return [{"t0": inicio, "t1": fim, "modo": "blur"}]

    cw = min(par(H * 9 / 16), W)
    cenas = detectar_cenas(fonte, inicio, fim - inicio)
    amostras = analisar_rostos(fonte, inicio, fim - inicio, W, H)
    n = len(amostras)
    if n == 0:
        return [{"t0": inicio, "t1": fim, "modo": "blur"}]
    tempos = [inicio + i / FPS for i in range(n)]
    plano = [bisect_right(cenas, t + 1e-3) for t in tempos]

    trilhas = rastrear(amostras, plano)
    preencher_lacunas(trilhas, plano)
    falante = escolher_falante(trilhas, movimento(trilhas))

    chaves = []
    for i in range(n):
        ids = sorted(trilhas[i], key=lambda k: -trilhas[i][k]["fh"])
        if layout == "split" and len(ids) >= 2:
            chaves.append(("split", tuple(sorted(ids[:2]))))
        elif falante[i] is not None:
            chaves.append(("crop", falante[i]))
        else:
            chaves.append(("blur",))
    chaves = fundir_curtos(chaves, plano)

    def borda(i):  # tempo da fronteira antes da amostra i
        if i == 0:
            return inicio
        entre = [c for c in cenas if tempos[i - 1] < c <= tempos[i] + 1e-3]
        return entre[0] if entre else (tempos[i - 1] + tempos[i]) / 2

    trilha = []
    for a, b, chave in runs(chaves):
        partes = dividir_por_zona(a, b, chave[1], trilhas, cw, W) if chave[0] == "crop" else [(a, b)]
        for pa, pb in partes:
            if chave[0] == "crop":
                item = caixa_crop(chave[1], pa, pb, trilhas, W, H, cw)
            elif chave[0] == "split":
                item = caixas_split(chave[1], pa, pb, trilhas, W, H)
            else:
                item = {"modo": "blur"}
            t0 = borda(pa)
            t1 = borda(pb) if pb < n else fim
            if trilha and {k: v for k, v in trilha[-1].items() if k not in ("t0", "t1")} == item:
                trilha[-1]["t1"] = round(t1, 3)  # mesmo enquadramento do anterior: estende
            else:
                trilha.append({"t0": round(t0, 3), "t1": round(t1, 3), **item})
    return trilha


def main():
    ap = argparse.ArgumentParser(description="Gera a trilha de enquadramento 9:16 de um corte.")
    ap.add_argument("pasta")
    ap.add_argument("id")
    ap.add_argument("--forcar", action="store_true", help="refaz mesmo se reframe/ID.json já existe")
    a = ap.parse_args()

    pasta = Path(a.pasta).expanduser()
    fonte, cortes_json = pasta / "fonte.mp4", pasta / "cortes.json"
    if not fonte.exists():
        erro(f"não achei {fonte}")
    if not cortes_json.exists():
        erro(f"não achei {cortes_json} (rode snap.py antes)")
    corte = next((c for c in json.loads(cortes_json.read_text(encoding="utf-8")).get("cortes", []) if c.get("id") == a.id), None)
    if corte is None:
        erro(f"corte {a.id} não está em cortes.json")
    if float(corte["fim"]) <= float(corte["inicio"]):
        erro(f"corte {a.id} com intervalo inválido")
    if corte.get("layout", "rosto") not in ("rosto", "split", "tela"):
        erro(f"layout desconhecido em {a.id}: {corte['layout']!r} (use rosto|split|tela)")

    saida = pasta / "reframe" / f"{a.id}.json"
    entrada_mtime = max(cortes_json.stat().st_mtime, fonte.stat().st_mtime)
    if not a.forcar and saida.exists() and saida.stat().st_mtime >= entrada_mtime:
        print(f"ok: {saida} já existia; use --forcar para refazer")
        return

    W, H = sondar(fonte)
    trilha = montar_trilha(corte, W, H, fonte)
    saida.parent.mkdir(parents=True, exist_ok=True)
    saida.write_text(json.dumps({"largura_fonte": W, "altura_fonte": H, "trilha": trilha},
                                ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

    for t in trilha:
        extra = (f"x={t['x']}" if t["modo"] == "crop" else
                 " | ".join(f"{c['x']},{c['y']} {c['w']}×{c['h']}" for c in t["caixas"]) if t["modo"] == "split" else "")
        print(f"  {t['t0']:9.3f}–{t['t1']:9.3f}  {t['t1'] - t['t0']:5.1f} s  {t['modo']:5}  {extra}")
    contagem = {m: sum(t["modo"] == m for t in trilha) for m in ("crop", "split", "blur")}
    print(f"ok: {saida} ({len(trilha)} trechos: " + ", ".join(f"{m} {q}" for m, q in contagem.items() if q) + ")")


if __name__ == "__main__":
    main()
