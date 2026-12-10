# Contrato entre as etapas do pipeline

Cada vídeo-fonte tem uma pasta de trabalho `PASTA = ~/cortes/<criador>/<AAAA-MM-DD>-<slug>/`.
Cada script recebe `PASTA` como primeiro argumento, lê e grava só dentro dela e é idempotente:
se a saída já existe e a entrada não mudou, não refaz, a menos que receba `--forcar`.

- Python: `SKILL_DIR/.venv/bin/python` (Windows: `SKILL_DIR\.venv\Scripts\python.exe`), com mediapipe,
  opencv-python, numpy, yt-dlp e o pacote do motor de transcrição escolhido no `setup.py` (`config.json`).
- FFmpeg com libass: variável `FFMPEG`/`FFPROBE`, senão o `ffmpeg-full` do Homebrew no Mac, senão o do PATH
  (`scripts/comum.py`).
- Todo texto (JSON, `.ass`, `.txt`) é lido e gravado em UTF-8.
- Tempos são sempre em segundos (float, 3 casas), relativos ao começo de `fonte.mp4`.

## Arquivos

| Arquivo | Quem grava | Conteúdo |
|---|---|---|
| `fonte.mp4`, `fonte.info.json` | `baixar.py` | Vídeo na melhor resolução (mp4, h264/aac quando possível) ou cópia do arquivo local; metadados do yt-dlp (arquivo local: `title`, `uploader_id` do `--canal`, `origem`) |
| `audio16k.wav` | `transcrever.py` | Mono 16 kHz, para o ASR |
| `transcricao.json` | `transcrever.py` | Ver abaixo |
| `janelas/NN.txt` | `janelas.py` | Transcrição empacotada por frase, uma janela por arquivo |
| `mapa.md` | **agente** | Tópicos do episódio na ordem, com início–fim e uma linha cada (lido junto com as janelas) |
| `candidatos.json` | **agente** (seleção) | Ver abaixo |
| `cortes.json` | `snap.py` | Candidatos com bordas encaixadas, deduplicados e validados |
| `frames/<id>/NN.jpg` | `frames.py` | 12 frames a 1024 px de largura, espalhados no corte |
| `reframe/<id>.json` | `reframe.py` | Trilha de enquadramento |
| `legendas/<id>-<versao>.ass` | `legenda.py` | Legenda karaokê + gancho na tela |
| `render/<id>-<versao>.mp4` | `render.py` | 1080×1920, h264 + aac, -14 LUFS |
| `render/share/<id>-<versao>.mp4` | `render.py` | Cópia 720×1280 de ~9,5 MB para compartilhar (não é para postar) |
| `qa/<id>-<versao>.json`, `qa/<id>-<versao>/*.jpg` | `qa.py` | Checagens e frames em volta das junções |

`<versao>` é `cronologica` ou `teaser`.

### transcricao.json
```json
{
  "idioma": "pt",
  "duracao": 3725.4,
  "modelo": "mlx:mlx-community/whisper-large-v3-turbo",
  "palavras": [{"w": "Olha", "s": 12.34, "e": 12.61}],
  "segmentos": [{"s": 12.34, "e": 17.9, "texto": "Olha, eu acho que..."}]
}
```
`palavras` em ordem, sem sobreposição; `w` sem espaços nas pontas. `modelo` é `<motor>:<modelo>`
(motores: `mlx`, `local`, `groq`, `openai`).

### janelas/NN.txt
Cabeçalho `# janela NN · 00:00:00–00:12:00`, depois uma linha por frase:
```
[00:12.3–00:17.9] Olha, eu acho que ninguém fala disso.
  (pausa 1.4 s)
[00:19.3–00:25.0] ...
```
Frase = segmento do ASR quebrado também em pausas ≥ 0,7 s. Marcar `(pausa X s)` quando ≥ 0,7 s.
Janelas de 12 min com 2 min de sobreposição (`--min`, `--sobreposicao`).

### candidatos.json (escrito pelo agente)
```json
{
  "candidatos": [{
    "id": "c01",
    "inicio": 754.2, "fim": 801.9,
    "tipo": "polemica|numero|historia|emocao|humor|citavel|valor|outro",
    "payoff": "o espectador leva X (uma frase, 2ª pessoa)",
    "gancho_tela": "texto curto do topo (≤ 8 palavras, fiel à fala)",
    "titulo": "título/legenda do post, específico e fiel",
    "por_que": "uma frase",
    "nota": 82,
    "teaser": {"inicio": 790.1, "fim": 793.4},
    "janela": "03"
  }]
}
```
`teaser` é opcional: um trecho de 2 a 5 s de dentro de `[inicio, fim]`, pelo menos 3 s depois de `inicio`.

### cortes.json (snap.py)
Mesmo formato, mais por corte: `"inicio_original"`, `"fim_original"`, `"duracao"`, `"avisos": []`,
`"status": "rascunho"`. Ordenado por `nota` decrescente. Corte descartado na deduplicação
(sobreposição ≥ 25 % do menor) sai da lista e vai para `"descartados": [{"id", "motivo"}]`.
O agente pode acrescentar depois `"layout": "rosto|split|tela"` e `"status": "aprovado|recusado"`.

Regras do encaixe:
- Início: a palavra cujo `s` está mais perto de `inicio` (até ±0,5 s; sem nenhuma, a primeira com `s` ≥ `inicio - 0.5`);
  corta em `s - 0.30`, sem invadir a palavra anterior
  (no máximo o meio da pausa).
- Fim: a palavra cujo `e` está mais perto de `fim` (até ±0,5 s; sem nenhuma, a última com `e` ≤ `fim + 0.5`); segura até `e + 1.2` (reação), sem invadir a próxima palavra
  (para no início dela menos 0,05).
- Teaser: mesmo encaixe nas palavras, sem segurar reação (`e + 0.15`).
- Ponto mais silencioso: com `audio16k.wav`, cada borda vai para o instante de menor energia (RMS em
  janelas de 20 ms, passo de 10 ms) dentro da faixa permitida; o ponto da folga fixa também concorre, então
  nunca fica mais alto que ele. Início (corte e teaser): `[max(e_anterior + 0.02, s − 0.40), s − 0.06]`.
  Fim do corte: `[mín(e + 0.8, limite), limite]`, `limite = mín(s_próxima − 0.05, e + 1.5)`. Fim do teaser:
  `[e + 0.05, mín(s_próxima − 0.05, e + 0.30)]`. Faixa < 20 ms ou sem wav: vale a folga fixa.
- Aviso (não erro) se a duração ficar < 15 s ou > 180 s, ou se o corte abre com palavra de ligação
  (`então, aí, e, mas, tipo, né, so, and, but, well`) ou com pronome solto (`ele, ela, isso, isto, it, that, they`).

### reframe/<id>.json
```json
{"largura_fonte": 1920, "altura_fonte": 1080,
 "trilha": [{"t0": 754.0, "t1": 760.5, "modo": "crop", "x": 610, "y": 0, "w": 608, "h": 1080},
            {"t0": 760.5, "t1": 772.0, "modo": "blur"},
            {"t0": 772.0, "t1": 790.0, "modo": "split", "caixas": [{"x":..,"y":..,"w":..,"h":..}, {...}]}]}
```
- `crop`: janela 9:16 dentro da fonte, centrada no falante ativo. `blur`: letterbox com o quadro inteiro
  sobre o mesmo vídeo desfocado. `split`: duas caixas empilhadas (cima/baixo), cada uma vira 1080×960.
- Falante ativo pelo movimento da boca (landmarks do mediapipe), amostrado a 5 fps; troca só se o outro
  rosto tiver ≥ 1,15× o movimento; turno mínimo de 1,0 s (trechos menores se fundem ao vizinho).
- Sem rosto utilizável → `blur`. `layout` em `cortes.json` força o modo (`tela` → `blur`).

### legendas/<id>-<versao>.ass
PlayRes 1080×1920. Tempos relativos ao começo do vídeo renderizado daquela versão
(na versão `teaser`, o teaser vem primeiro e o corte depois).
- Karaokê: até 3 palavras por cue, em caixa alta, a palavra falada em lime (`&H0042FFB4` em ASS), demais em
  paper (`&H00F0F9F8`), contorno ink (`&H002C3330`); Impact (do sistema ou de `assets/fontes`), 92 px.
  Linha de base em ~y = 1340 (fora dos 580 px de baixo e abaixo do rosto). Quebra cue em pausa ≥ 0,4 s.
- Gancho na tela (`gancho_tela`): topo, y ≈ 210, Impact 84 px em caixa alta, texto ink sobre caixa lime, do começo ao fim do vídeo.

### render.py
Um passe só do FFmpeg por versão: `trim/atrim` dos trechos (teaser + corte) → para cada trecho da trilha,
crop/scale ou blur ou split → `concat` dentro do `filter_complex` → `ass` → `loudnorm=I=-14:TP=-1:LRA=11`
(dois passes de medição/aplicação são aceitáveis) → `libx264 -crf 18 -preset medium`, `aac 192k`, 30 fps, `+faststart`.
Nunca concatenar arquivos já codificados.

### qa/<id>-<versao>.json
`{"ok": bool, "largura", "altura", "duracao", "lufs", "true_peak", "primeiro_frame_preto": bool,
"silencio_inicial_s", "problemas": [], "frames": ["qa/<id>-<versao>/00.jpg", ...]}`
Frames: o primeiro, e 1 antes e 1 depois de cada junção (teaser→corte, troca de modo na trilha).
