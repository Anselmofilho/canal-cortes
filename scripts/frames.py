#!/usr/bin/env python
"""frames.py PASTA ID [--n 12] [--forcar]

Extrai N frames (1024 px de largura) espalhados no intervalo do corte, em
PASTA/frames/ID/NN.jpg, para o Claude olhar e decidir o layout (rosto|split|tela).
Imprime os caminhos dos frames.
"""
import argparse
import json
import subprocess
import sys
from pathlib import Path

from comum import FFMPEG  # noqa: E402


def erro(msg):
    print(f"erro: {msg}", file=sys.stderr)
    sys.exit(1)


def main():
    ap = argparse.ArgumentParser(description="Extrai frames de um corte para escolher o layout.")
    ap.add_argument("pasta")
    ap.add_argument("id")
    ap.add_argument("--n", type=int, default=12, help="quantos frames (padrão 12)")
    ap.add_argument("--forcar", action="store_true", help="refaz mesmo se os frames já existem")
    a = ap.parse_args()

    pasta = Path(a.pasta).expanduser()
    fonte, cortes_json = pasta / "fonte.mp4", pasta / "cortes.json"
    if not fonte.exists():
        erro(f"não achei {fonte}")
    if not cortes_json.exists():
        erro(f"não achei {cortes_json} (rode snap.py antes)")
    if a.n < 1:
        erro("--n precisa ser ≥ 1")

    cortes = json.loads(cortes_json.read_text(encoding="utf-8")).get("cortes", [])
    corte = next((c for c in cortes if c.get("id") == a.id), None)
    if corte is None:
        erro(f"corte {a.id} não está em cortes.json")
    inicio, fim = float(corte["inicio"]), float(corte["fim"])
    if fim <= inicio:
        erro(f"corte {a.id} com intervalo inválido ({inicio}–{fim})")

    saida = pasta / "frames" / a.id
    caminhos = [saida / f"{k:02d}.jpg" for k in range(a.n)]

    # Idempotente: pula se todos os frames existem e são mais novos que cortes.json e a fonte.
    entrada_mtime = max(cortes_json.stat().st_mtime, fonte.stat().st_mtime)
    if not a.forcar and all(p.exists() and p.stat().st_mtime >= entrada_mtime for p in caminhos):
        for p in caminhos:
            print(p)
        print(f"ok: frames de {a.id} já existiam ({a.n} em {saida}); use --forcar para refazer")
        return

    saida.mkdir(parents=True, exist_ok=True)
    for p in saida.glob("*.jpg"):  # sobra de execução com outro --n
        p.unlink()

    dur = fim - inicio
    for k, p in enumerate(caminhos):
        t = inicio + (k + 0.5) * dur / a.n  # meio de cada fatia: nunca cai na borda do corte
        r = subprocess.run(
            [FFMPEG, "-v", "error", "-y", "-ss", f"{t:.3f}", "-i", str(fonte),
             "-frames:v", "1", "-vf", "scale=1024:-2", "-q:v", "3", str(p)],
            capture_output=True, text=True, encoding="utf-8", errors="replace")
        if r.returncode != 0 or not p.exists():
            erro(f"ffmpeg falhou no frame {k} (t={t:.3f}): {r.stderr.strip()}")
        print(p)

    print(f"ok: {a.n} frames de {a.id} em {saida}")


if __name__ == "__main__":
    main()
