#!/usr/bin/env python3
"""Gera a legenda karaokê (.ass) de um corte, nas duas versões.

Uso: legenda.py PASTA ID [--forcar]

Grava legendas/ID-cronologica.ass e, se o corte tiver teaser, legendas/ID-teaser.ass.
Tempos relativos ao vídeo renderizado daquela versão (na teaser: teaser primeiro, corte depois),
com a mesma grade de 1/30 s que o render.py usa. Até 3 palavras por cue, a falada em amarelo;
cue quebra em pausa >= 0,4 s ou fim de frase. Gancho (gancho_tela) no topo de 0 a 3 s.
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
from render import carregar_corte, erro, trechos  # noqa: E402

# Paleta: ink #30332C, lime #B4FF42, paper #F8F9F0. Troque aqui para usar as cores da sua marca.
# Cores do ASS são &HBBGGRR. Fonte: Impact em caixa alta (a do sistema, ou uma posta em assets/fontes).
LIME, PAPER, INK = "&H0042FFB4", "&H00F0F9F8", "&H002C3330"
DESTAQUE, NORMAL = r"{\1c" + LIME + "&}", r"{\1c" + PAPER + "&}"
PAUSA = 0.4
MAX_PALAVRAS = 3
SEGURA = 0.25  # quanto a última cue fica na tela depois da última palavra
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


def eventos(cues, fim_trecho):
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
            linhas.append(f"Dialogue: 0,{tempo(ini)},{tempo(fim, i + 1 == len(cue))},Fala,,0,0,0,,{txt}")
    return linhas


def montar(corte, palavras, versao, fonte, negrito, correcoes):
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
    for a, b in trechos(corte, versao):
        cues, fim = cues_do_trecho(palavras, a, b, desloc, correcoes)
        linhas += eventos(cues, fim)
        desloc = fim
    gancho = escapar(corte.get("gancho_tela") or "").upper()
    if gancho:
        # a headline fica o vídeo inteiro: dá o contexto do assunto a quem entra no meio 
        linhas.append(f"Dialogue: 1,{tempo(0)},{tempo(desloc, True)},Gancho,,0,0,0,,{gancho}")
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
        txt = montar(corte, palavras, v, fonte, negrito, correcoes)
        if arq.exists() and arq.read_text(encoding="utf-8") == txt and not a.forcar:
            print(f"sem mudança: {arq}")
        else:
            arq.write_text(txt, encoding="utf-8")
            print(f"gravado: {arq}")
        feitos.append(str(arq))
    print(f"ok: {', '.join(feitos)} (fonte {fonte})")


if __name__ == "__main__":
    main()
