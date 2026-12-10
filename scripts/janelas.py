"""Empacota transcricao.json em janelas de leitura para a seleção (PASTA/janelas/NN.txt).

Frase = segmento do ASR, quebrado também em pausas >= 0,7 s entre palavras.
Uso: janelas.py PASTA [--min 12] [--sobreposicao 2] [--forcar]
"""
import argparse
import json
import sys
from pathlib import Path

PAUSA = 0.7


def erro(msg):
    print(f"erro: {msg}", file=sys.stderr)
    sys.exit(1)


def hms(t):
    t = int(t)
    return f"{t // 3600:02d}:{t % 3600 // 60:02d}:{t % 60:02d}"


def curto(t):
    # mm:ss.d (h:mm:ss.d passando de 1 h)
    d = int(round(t * 10))
    h, resto = divmod(d, 36000)
    m, resto = divmod(resto, 600)
    s = f"{m:02d}:{resto // 10:02d}.{resto % 10}"
    return f"{h}:{s}" if h else s


def frases(dados):
    """Lista de (s, e, texto). As palavras saem em ordem; cada segmento começa onde está sua 1ª palavra."""
    inicios = [seg["s"] for seg in dados["segmentos"]]
    out, atual, prox_seg = [], [], 0
    for p in dados["palavras"]:
        novo_seg = False
        while prox_seg < len(inicios) and p["s"] >= inicios[prox_seg]:
            novo_seg, prox_seg = True, prox_seg + 1
        if atual and (novo_seg or p["s"] - atual[-1]["e"] >= PAUSA):
            out.append(atual)
            atual = []
        atual.append(p)
    if atual:
        out.append(atual)
    return [(f[0]["s"], f[-1]["e"], " ".join(p["w"] for p in f)) for f in out]


def main():
    ap = argparse.ArgumentParser(description="Gera janelas/NN.txt a partir da transcrição.")
    ap.add_argument("pasta", type=Path)
    ap.add_argument("--min", type=float, default=12, help="duração da janela em minutos (padrão 12)")
    ap.add_argument("--sobreposicao", type=float, default=2, help="sobreposição em minutos (padrão 2)")
    ap.add_argument("--forcar", action="store_true", help="refaz mesmo se as janelas já existem")
    a = ap.parse_args()

    entrada = a.pasta / "transcricao.json"
    pasta_j = a.pasta / "janelas"
    if not entrada.exists():
        erro(f"não achei {entrada}; rode transcrever.py antes")
    if a.sobreposicao >= a.min or a.min <= 0:
        erro("--sobreposicao precisa ser menor que --min")
    existentes = sorted(pasta_j.glob("*.txt"))
    if not a.forcar and existentes and all(
            f.stat().st_mtime >= entrada.stat().st_mtime for f in existentes):
        print(f"ok: {len(existentes)} janelas já existem em {pasta_j} (use --forcar para refazer)")
        return

    dados = json.loads(entrada.read_text(encoding="utf-8"))
    lista = frases(dados)
    duracao = max(dados["duracao"], lista[-1][1]) if lista else dados["duracao"]
    tam, passo = a.min * 60, (a.min - a.sobreposicao) * 60

    pasta_j.mkdir(exist_ok=True)
    for f in existentes:
        f.unlink()
    n, ini = 0, 0.0
    while True:
        fim = min(ini + tam, duracao)
        if duracao - fim <= a.sobreposicao * 60:
            fim = duracao                # sobra que já cairia toda na sobreposição: estica esta janela
        n += 1
        linhas = [f"# janela {n:02d} · {hms(ini)}–{hms(fim)}"]
        anterior = None
        for s, e, texto in lista:
            if s < ini or s >= fim:
                continue
            if anterior is not None and s - anterior >= PAUSA:
                linhas.append(f"  (pausa {s - anterior:.1f} s)")
            linhas.append(f"[{curto(s)}–{curto(e)}] {texto}")
            anterior = e
        (pasta_j / f"{n:02d}.txt").write_text("\n".join(linhas) + "\n", encoding="utf-8")
        if fim >= duracao:
            break
        ini += passo
    print(f"ok: {n} janelas em {pasta_j} · {len(lista)} frases")


if __name__ == "__main__":
    main()
