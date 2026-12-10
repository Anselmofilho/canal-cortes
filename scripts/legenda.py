#!/usr/bin/env python3
"""Gera a legenda karaokê (.ass) de um corte, nas duas versões.

Uso: legenda.py PASTA ID [--forcar]

Grava legendas/ID-cronologica.ass e, se o corte tiver teaser, legendas/ID-teaser.ass.
Tempos relativos ao vídeo renderizado daquela versão (na teaser: teaser primeiro, corte depois),
com a mesma grade de 1/30 s que o render.py usa. Até 3 palavras por cue, a falada em amarelo;
cue quebra em pausa >= 0,4 s ou fim de frase. Gancho (gancho_tela) o vídeo inteiro: no topo, ou apoiado na base
da tela nos trechos tela_rosto da trilha, com a legenda logo abaixo, sobre a emenda (lê reframe/ID.json; rode reframe.py antes).
A legenda é barata: refaz sempre e só regrava o arquivo se o conteúdo mudou.
"""
import argparse
import json
import math
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from render import carregar_corte, erro, linha_do_tempo, trechos  # noqa: E402

# Paleta: ink #30332C, lime #B4FF42, paper #F8F9F0. Troque aqui para usar as cores da sua marca.
# Cores do ASS são &HBBGGRR. Fonte: Impact em caixa alta (a do sistema, ou uma posta em assets/fontes).
LIME, PAPER, INK = "&H0042FFB4", "&H00F0F9F8", "&H002C3330"
DESTAQUE, NORMAL = r"{\1c" + LIME + "&}", r"{\1c" + PAPER + "&}"
PAUSA = 0.4
MAX_PALAVRAS = 3
SEGURA = 0.25  # quanto a última cue fica na tela depois da última palavra
# tela_rosto: gancho e legenda empilhados no meio da tela, longe da interface de cima e de baixo. O gancho apoia na
# base da tela (caixa até y ≈ 560) e a legenda fica sobre a emenda (y ≈ 574–650): o topo da cabeça fica livre.
# Cue longa que quebra em 2 linhas cresce para baixo, sobre o cabelo, nunca por cima do gancho.
EMENDA = r"{\an2\pos(540,546)\fs56\bord14}"
FALA_EMENDA = r"{\an8\pos(540,574)\fs80}"
# (família, negrito): a primeira instalada vence
FONTES = [("Impact", 0), ("Arial Black", 0), ("Arial", -1)]


def escolher_fonte():
    for nome, negrito in FONTES:
        try:
            r = subprocess.run(["fc-list", f":family={nome}", "family"], capture_output=True, text=True, encoding="utf-8", errors="replace")
        except FileNotFoundError:  # sem fontconfig (Windows): olha a pasta de fontes do sistema
            fontes_win = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
            return ("Impact", 0) if (fontes_win / "impact.ttf").exists() else ("Arial Black", 0)
        if r.stdout.strip():
            return nome, negrito
    return "Arial Black", 0


def tempo(t, fim=False):
    """h:mm:ss.cc. Fim arredonda para baixo, para a cue não vazar 1 quadro para o trecho seguinte."""
    cs = max(0, math.floor(t * 100 + 1e-6) if fim else round(t * 100))
    return f"{cs // 360000}:{cs // 6000 % 60:02d}:{cs // 100 % 60:02d}.{cs % 100:02d}"


def escapar(txt):
    """Neutraliza o que o ASS interpreta: barra invertida (\\N, \\h...), chaves (override) e quebras."""
    return " ".join(txt.replace("\\", "／").replace("{", "(").replace("}", ")").split())


def limpar(w):
    return escapar(w.strip().rstrip(",.;:"))


def cues_do_trecho(palavras, a, b, desloc, correcoes):
    """Agrupa as palavras de [a, b] em cues; tempos já no relógio do vídeo renderizado."""
    ws = []
    for p in palavras:
        # Entra só a palavra cujo meio cai no trecho: a borda arredondada para a grade de 1/30 s
        # pegava a ponta da palavra anterior, que aparecia na legenda sem ser ouvida.
        w = limpar(p["w"])
        w = correcoes.get(w, w)  # erro do ASR revisado pelo Claude (correcoes.json)
        if a <= (p["s"] + p["e"]) / 2 < b and w:
            ws.append({"w": w, "fim_frase": p["w"].rstrip()[-1:] in ".?!…",
                       "s": desloc + max(p["s"], a) - a, "e": desloc + min(p["e"], b) - a})
    cues = []
    for w in ws:
        ultima = cues[-1][-1] if cues else None
        if not cues or len(cues[-1]) >= MAX_PALAVRAS or w["s"] - ultima["e"] >= PAUSA or ultima["fim_frase"]:
            cues.append([w])
        else:
            cues[-1].append(w)
    return cues, desloc + b - a


def blocos_tela(pasta, corte, versao):
    """[[início, fim, é_tela_rosto]] no relógio do vídeo desta versão, juntando pedaços vizinhos do mesmo tipo."""
    blocos = []
    for t, a, b, item, _ in linha_do_tempo(pasta, corte, versao):
        tela = item["modo"] == "tela_rosto"
        if blocos and blocos[-1][2] == tela:
            blocos[-1][1] = t + b - a
        else:
            blocos.append([t, t + b - a, tela])
    return blocos


def eventos(cues, fim_trecho, blocos):
    """Um Dialogue por palavra falada. Nos trechos tela_rosto a legenda sobe para a emenda (FALA_EMENDA);
    palavra que atravessa a troca de enquadramento vira dois eventos, para a legenda trocar no mesmo quadro."""
    linhas = []
    for c, cue in enumerate(cues):
        prox = cues[c + 1][0]["s"] if c + 1 < len(cues) else fim_trecho
        fim_cue = min(cue[-1]["e"] + SEGURA, prox)
        for i, w in enumerate(cue):
            ini = w["s"]
            fim = cue[i + 1]["s"] if i + 1 < len(cue) else fim_cue
            if fim - ini < 0.01:
                continue
            txt = " ".join((DESTAQUE + x["w"].upper() + NORMAL) if j == i else x["w"].upper() for j, x in enumerate(cue))
            partes = [(max(ini, b0), min(fim, b1), tela) for b0, b1, tela in blocos if b0 < fim and b1 > ini] or [(ini, fim, False)]
            for k, (p0, p1, tela) in enumerate(partes):
                ultimo = k + 1 == len(partes)
                linhas.append(f"Dialogue: 0,{tempo(p0)},{tempo(p1, ultimo and i + 1 == len(cue))},Fala,,0,0,0,,"
                              f"{FALA_EMENDA if tela else ''}{txt}")
    return linhas


def eventos_gancho(gancho, blocos, fim_video):
    """Um Dialogue por bloco: apoiado na base da tela nos tela_rosto (EMENDA), no topo (estilo Gancho) no resto.
    Troca seca, nos tempos do vídeo renderizado desta versão."""
    ultimo = len(blocos) - 1
    return [f"Dialogue: 1,{tempo(ini)},{tempo(fim_video if k == ultimo else fim, True)},Gancho,,0,0,0,,{EMENDA if tela else ''}{gancho}"
            for k, (ini, fim, tela) in enumerate(blocos)]


def montar(pasta, corte, palavras, versao, fonte, negrito, correcoes):
    cab = f"""[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
WrapStyle: 0
ScaledBorderAndShadow: yes
YCbCr Matrix: TV.709

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Fala,{fonte},92,{PAPER},{PAPER},{INK},&H80000000,{negrito},0,0,0,100,100,1,0,1,7,2,2,60,60,580,1
Style: Gancho,{fonte},84,{INK},{INK},{LIME},{LIME},{negrito},0,0,0,100,100,1,0,3,18,0,8,90,90,210,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    linhas, desloc = [], 0.0
    blocos = blocos_tela(pasta, corte, versao)
    for a, b in trechos(corte, versao):
        cues, fim = cues_do_trecho(palavras, a, b, desloc, correcoes)
        linhas += eventos(cues, fim, blocos)
        desloc = fim
    gancho = escapar(corte.get("gancho_tela") or "").upper()
    if gancho:
        # a headline fica o vídeo inteiro: dá o contexto do assunto a quem entra no meio
        linhas += eventos_gancho(gancho, blocos, desloc)
    return cab + "\n".join(linhas) + "\n"


def main():
    ap = argparse.ArgumentParser(description="Gera a legenda karaokê (.ass) de um corte.")
    ap.add_argument("pasta", type=Path)
    ap.add_argument("id")
    ap.add_argument("--forcar", action="store_true", help="regrava mesmo sem mudança")
    a = ap.parse_args()
    pasta = a.pasta.expanduser().resolve()
    corte = carregar_corte(pasta, a.id)
    arq_t = pasta / "transcricao.json"
    if not arq_t.exists():
        erro(f"não achei {arq_t}")
    palavras = json.loads(arq_t.read_text(encoding="utf-8"))["palavras"]
    arq_c = pasta / "correcoes.json"
    correcoes = json.loads(arq_c.read_text(encoding="utf-8")) if arq_c.exists() else {}
    fonte, negrito = escolher_fonte()

    versoes = ["cronologica"] + (["teaser"] if corte.get("teaser") else [])
    (pasta / "legendas").mkdir(exist_ok=True)
    feitos = []
    for v in versoes:
        arq = pasta / "legendas" / f"{a.id}-{v}.ass"
        txt = montar(pasta, corte, palavras, v, fonte, negrito, correcoes)
        if arq.exists() and arq.read_text(encoding="utf-8") == txt and not a.forcar:
            print(f"sem mudança: {arq}")
        else:
            arq.write_text(txt, encoding="utf-8")
            print(f"gravado: {arq}")
        feitos.append(str(arq))
    print(f"ok: {', '.join(feitos)} (fonte {fonte})")


if __name__ == "__main__":
    main()
