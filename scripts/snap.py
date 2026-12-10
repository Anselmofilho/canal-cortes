#!/usr/bin/env python3
"""Encaixa as bordas dos candidatos nas palavras, tira duplicados e grava cortes.json.

Uso: snap.py PASTA [--forcar]
Lê PASTA/candidatos.json, PASTA/transcricao.json e PASTA/audio16k.wav (opcional); grava
PASTA/cortes.json e imprime a tabela. Com o wav, cada borda vai para o instante mais silencioso
da pausa permitida (RMS em janelas de 20 ms); sem ele, folga fixa.
Regras em references/contrato.md (seção cortes.json).
"""
import argparse
import json
import re
import sys
import wave
from pathlib import Path

import numpy as np

LIGACAO = {"então", "aí", "e", "mas", "tipo", "né", "so", "and", "but", "well"}
PRONOMES = {"ele", "ela", "isso", "isto", "it", "that", "they"}
# Campos que o snap.py recalcula; o resto que existir no cortes.json anterior é preservado.
CALCULADOS = {"inicio", "fim", "inicio_original", "fim_original", "duracao", "avisos", "teaser"}


def erro(msg):
    print(f"erro: {msg}", file=sys.stderr)
    sys.exit(1)


def r3(x):
    return round(x, 3)


def mmss(t):
    m, s = divmod(int(round(t)), 60)
    return f"{m:02d}:{s:02d}"


def normaliza(w):
    return re.sub(r"[^\w]", "", w.lower())


def le_audio(wav):
    """(amostras int16, taxa) do wav mono 16 bits, ou None se não der para ler."""
    try:
        with wave.open(str(wav)) as f:
            if f.getnchannels() != 1 or f.getsampwidth() != 2:
                return None
            return np.frombuffer(f.readframes(f.getnframes()), np.int16), f.getframerate()
    except (OSError, EOFError, wave.Error):
        return None


def rms(audio, t, meia=0.01):
    """RMS (0–1) da janela de 20 ms centrada em t."""
    x, sr = audio
    a, b = max(0, int((t - meia) * sr)), min(len(x), int((t + meia) * sr))
    if b <= a:
        return 0.0
    w = x[a:b].astype(np.float32) / 32768
    return float(np.sqrt(np.mean(w * w)))


def silencio(audio, a, b, padrao):
    """Instante de menor RMS em [a, b] (passo 10 ms) ou padrao (a regra fixa também concorre,
    então a borda nunca fica mais alta que ela); empate fica com o mais perto de padrao.
    None se não há áudio ou a faixa tem menos de uma janela (aí vale a regra de folga fixa)."""
    if audio is None or b - a < 0.02 - 1e-9:
        return None
    ts = np.append(np.arange(a, b + 1e-9, 0.01), padrao)  # a regra antiga também concorre
    return float(min(ts, key=lambda t: (round(rms(audio, t), 5), abs(t - padrao))))


def encaixa(palavras, inicio, fim, segura, duracao, audio=None, teaser=False):
    """Devolve (ini, fim, i_primeira, i_ultima) ou None se não há fala no trecho."""
    # Palavra mais próxima da borda proposta (±0,5 s); sem nenhuma por perto, a regra larga.
    # Pegar "a primeira com s ≥ inicio − 0,5" puxava a última palavra da frase anterior.
    perto_i = [k for k, p in enumerate(palavras) if abs(p["s"] - inicio) <= 0.5]
    perto_j = [k for k, p in enumerate(palavras) if abs(p["e"] - fim) <= 0.5]
    if perto_i:
        i = min(perto_i, key=lambda k: abs(palavras[k]["s"] - inicio))
    else:
        i = next((k for k, p in enumerate(palavras) if p["s"] >= inicio - 0.5), None)
    if perto_j:
        j = min(perto_j, key=lambda k: abs(palavras[k]["e"] - fim))
    else:
        j = next((k for k in range(len(palavras) - 1, -1, -1) if palavras[k]["e"] <= fim + 0.5), None)
    if i is None or j is None or j < i:
        return None
    s = palavras[i]["s"]
    ini = s - 0.30
    if i > 0:  # não invade a palavra anterior: no máximo o meio da pausa
        ini = max(ini, (palavras[i - 1]["e"] + s) / 2)
    # Com áudio: o ponto mais silencioso entre a palavra anterior (+0,02) e s − 0,06 (até 0,40 antes).
    antes = palavras[i - 1]["e"] + 0.02 if i > 0 else 0.0
    q = silencio(audio, max(antes, s - 0.40, 0.0), s - 0.06, ini)
    if q is not None:
        ini = q
    e = palavras[j]["e"]
    prox = palavras[j + 1]["s"] if j + 1 < len(palavras) else None
    fim_ = e + segura
    if prox is not None:  # não invade a próxima palavra
        fim_ = max(e, min(fim_, prox - 0.05))
    if teaser:  # teaser: só o fim da palavra, entre e + 0,05 e e + 0,30
        teto = min(e + 0.30, prox - 0.05) if prox is not None else e + 0.30
        q = silencio(audio, e + 0.05, min(teto, duracao), fim_)
    else:  # corte: a reação fica dentro (pelo menos e + 0,8 quando há espaço, até e + 1,5)
        teto = max(e, min(prox - 0.05, e + 1.5)) if prox is not None else e + 1.5
        teto = min(teto, duracao)
        q = silencio(audio, min(e + 0.8, teto), teto, fim_)
    if q is not None:
        fim_ = q
    return r3(max(0.0, ini)), r3(min(fim_, duracao)), i, j


def sobreposicao(a, b):
    inter = min(a["fim"], b["fim"]) - max(a["inicio"], b["inicio"])
    menor = min(a["duracao"], b["duracao"])
    return max(0.0, inter) / menor if menor > 0 else 0.0


def processa(cands, palavras, duracao, antigos, audio=None):
    cortes, descartados, preservados = [], [], {}
    for c in cands:
        cid = c.get("id")
        if not cid or "inicio" not in c or "fim" not in c:
            descartados.append({"id": cid or "?", "motivo": "candidato sem id/inicio/fim"})
            continue
        r = encaixa(palavras, c["inicio"], c["fim"], 1.2, duracao, audio)
        if r is None:
            descartados.append({"id": cid, "motivo": "nenhuma palavra dentro do trecho"})
            continue
        ini, fim, i, _ = r
        novo = dict(c)
        novo.update(inicio_original=c["inicio"], fim_original=c["fim"], inicio=ini, fim=fim,
                    duracao=r3(fim - ini), status="rascunho")
        avisos = []
        if novo["duracao"] < 15:
            avisos.append(f"curto ({novo['duracao']:.0f} s < 15 s)")
        if novo["duracao"] > 180:
            avisos.append(f"longo ({novo['duracao']:.0f} s > 180 s)")
        primeira = normaliza(palavras[i]["w"])
        if primeira in LIGACAO:
            avisos.append(f"abre com palavra de ligação: '{palavras[i]['w']}'")
        if primeira in PRONOMES:
            avisos.append(f"abre com pronome solto: '{palavras[i]['w']}'")

        t = c.get("teaser")
        if t:
            rt = encaixa(palavras, t["inicio"], t["fim"], 0.15, duracao, audio, teaser=True)
            if rt is None:
                novo.pop("teaser")
                avisos.append("teaser sem palavras: removido")
            else:
                novo["teaser"] = {"inicio": rt[0], "fim": rt[1]}
                dt = rt[1] - rt[0]
                if not 2 <= dt <= 5:
                    avisos.append(f"teaser com {dt:.1f} s (esperado 2–5 s)")
                if rt[0] < ini or rt[1] > fim:
                    avisos.append("teaser fora do corte")
                elif rt[0] < ini + 3:
                    avisos.append("teaser a menos de 3 s do início")
        novo["avisos"] = avisos

        velho = antigos.get(cid)
        if velho:  # preserva o que o Claude/usuário acrescentou (layout, status, ...)
            extras = {k: v for k, v in velho.items()
                      if k not in c and k not in CALCULADOS and (k, v) != ("status", "rascunho")}
            novo.update(extras)
            if extras:
                preservados[cid] = sorted(extras)
            mudou = ((velho.get("inicio"), velho.get("fim"), velho.get("teaser"))
                     != (novo["inicio"], novo["fim"], novo.get("teaser")))
            if mudou and novo["status"] != "rascunho":
                avisos.append(f"bordas (ou teaser) mudaram desde que ficou '{novo['status']}': rever")
        cortes.append(novo)

    # Deduplicação: do maior para o menor nota; fica o de nota maior.
    cortes.sort(key=lambda x: (-x.get("nota", 0), x["inicio"]))
    mantidos = []
    for c in cortes:
        # curto e longo convivem: o longo quase sempre contém um curto
        dup = next((m for m in mantidos if m.get("formato", "curto") == c.get("formato", "curto")
                    and sobreposicao(c, m) >= 0.25), None)
        if dup:
            pct = sobreposicao(c, dup) * 100
            descartados.append({"id": c["id"], "motivo": f"sobrepõe {pct:.0f}% de {dup['id']} (nota maior)"})
        else:
            mantidos.append(c)
    return mantidos, descartados, preservados


def celula(x):
    return str(x).replace("|", "/").replace("\n", " ")


def imprime(dados):
    print("| id | início–fim | dur | tipo | nota | gancho_tela | payoff | avisos |")
    print("|---|---|---|---|---|---|---|---|")
    for c in dados["cortes"]:
        linha = [c["id"], f"{mmss(c['inicio'])}–{mmss(c['fim'])}", f"{c['duracao']:.0f}s",
                 c.get("tipo", ""), c.get("nota", ""), c.get("gancho_tela", ""), c.get("payoff", ""),
                 "; ".join(c.get("avisos", [])) or "—"]
        print("| " + " | ".join(celula(x) for x in linha) + " |")
    if dados["descartados"]:
        print("\nDescartados:")
        for d in dados["descartados"]:
            print(f"- {d['id']}: {d['motivo']}")


def main():
    ap = argparse.ArgumentParser(description="Encaixa bordas e deduplica candidatos → cortes.json")
    ap.add_argument("pasta", type=Path)
    ap.add_argument("--forcar", action="store_true", help="refaz mesmo se cortes.json estiver em dia")
    a = ap.parse_args()

    f_cand, f_trans, f_out = a.pasta / "candidatos.json", a.pasta / "transcricao.json", a.pasta / "cortes.json"
    for f in (f_cand, f_trans):
        if not f.is_file():
            erro(f"não achei {f}")

    em_dia = f_out.is_file() and f_out.stat().st_mtime >= max(f_cand.stat().st_mtime, f_trans.stat().st_mtime)
    if em_dia and not a.forcar:
        imprime(json.loads(f_out.read_text(encoding="utf-8")))
        print(f"\nok: {f_out} já está em dia (use --forcar para refazer)")
        return

    try:
        cands = json.loads(f_cand.read_text(encoding="utf-8"))["candidatos"]
        trans = json.loads(f_trans.read_text(encoding="utf-8"))
        palavras = trans["palavras"]
    except (json.JSONDecodeError, KeyError) as e:
        erro(f"JSON inválido ou incompleto: {e}")
    if not palavras:
        erro("transcricao.json sem palavras")
    duracao = trans.get("duracao") or palavras[-1]["e"]

    antigos = {}
    if f_out.is_file():
        try:
            antigos = {c["id"]: c for c in json.loads(f_out.read_text(encoding="utf-8")).get("cortes", [])}
        except (json.JSONDecodeError, KeyError):
            print("aviso: cortes.json anterior ilegível; nada foi preservado", file=sys.stderr)

    audio = le_audio(a.pasta / "audio16k.wav") if (a.pasta / "audio16k.wav").is_file() else None
    if audio is None:
        print("aviso: sem audio16k.wav legível; bordas com folga fixa", file=sys.stderr)
    cortes, descartados, preservados = processa(cands, palavras, duracao, antigos, audio)
    dados = {"cortes": cortes, "descartados": descartados}
    f_out.write_text(json.dumps(dados, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    imprime(dados)
    preservados = {k: v for k, v in preservados.items() if any(c["id"] == k for c in cortes)}
    if preservados:
        print("\nPreservado do cortes.json anterior: "
              + "; ".join(f"{k} ({', '.join(v)})" for k, v in preservados.items()))
    print(f"\nok: {f_out} ({len(cortes)} cortes, {len(descartados)} descartados)")


if __name__ == "__main__":
    main()
