---
name: canal-de-cortes
description: Produz cortes curtos (TikTok e Instagram Reels) a partir de vídeo longo (podcast, live, entrevista, vídeo do próprio canal) com um pipeline local que roda no Claude Code e no Codex (Mac, Windows ou Linux). Baixa o link ou usa o arquivo bruto, transcreve com tempo por palavra, o agente escolhe os momentos lendo a transcrição em janelas, encaixa as bordas, reenquadra em 9:16 seguindo quem fala, queima legenda karaokê, renderiza duas versões (teaser e cronológica), faz QA e entrega os vídeos para o usuário aprovar. Não publica nem agenda nada. Use sempre que o usuário mandar um link ou arquivo de podcast/live/entrevista/vídeo para cortar, falar em "canal de cortes", "fazer cortes", "cortar esse episódio", "clips pro TikTok/Reels", "achar os melhores momentos" ou quiser revisar ou refazer cortes já feitos, mesmo sem dizer o nome da skill.
---

# canal-de-cortes

Doutrina decidida num estudo de 2026-10-18 (23 fontes, com curadoria humana). Fontes e decisões:
`references/fontes.md`. Tema que muda rápido (algoritmo, regras das plataformas): reestudar em abril de 2027.

`SKILL_DIR` = pasta onde a skill está instalada (`~/.agents/skills/canal-de-cortes` no Codex,
`~/.claude/skills/canal-de-cortes` no Claude Code). `PY` = `$SKILL_DIR/.venv/bin/python` no Mac e no Linux,
`$SKILL_DIR\.venv\Scripts\python.exe` no Windows.
`PASTA` = `~/cortes/<criador>/<AAAA-MM-DD>-<slug>/`. Formato de cada arquivo: `references/contrato.md`.
Leia `references/notas.md` (regras do canal) antes de toda execução.

**Windows (PowerShell):** os comandos abaixo estão em sintaxe bash. No PowerShell, troque `"$PY"` por
`& $PY` e use `$env:USERPROFILE` no lugar de `~` quando o caminho for passado a um programa.

## O modelo do canal (por que o pipeline é assim)

- **Destino:** só TikTok e Instagram. Regras de reused content do YouTube não se aplicam aqui.
- **Um criador âncora** por canal. Antes de cortar a primeira vez, confirme que há permissão do criador
  (pergunte ao usuário se não souber). As ferramentas não resolvem direitos; o risco fica com o canal.
- **Jogo de volume:** muitos cortes, mas cada um tem de passar na régua da seleção. Volume não é motivo
  para baixar a régua; é motivo para cortar mais episódios.
- **A fonte pesa mais que a edição:** quem aparece e o tema explicam diferenças de centenas de vezes de
  alcance. Prefira episódios e convidados que já provaram tração.
- **TikTok Creator Program só paga vídeo ≥ 1 min.** Quando o usuário quiser essa receita, priorize momentos
  que sustentam 60 s+.
- **Fidelidade:** nunca atribua ao falante o que ele não disse — nem no gancho, nem no título, nem
  costurando trechos para mudar o sentido. É o que separa polêmica (que funciona) de difamação.

## Fluxo

```
setup → baixar → transcrever → janelas → mapa → [agente seleciona, com foco] → revisão cética → snap
→ tabela [usuário aprova candidatos] → frames/layout → revisar palavras → reframe → legenda → render → QA
→ checklist → entrega dos vídeos [usuário aprova versões]
```

Duas paradas do usuário: candidatos e cortes renderizados. Não pule nenhuma: a revisão humana é o que
mantém a qualidade num jogo de volume. A skill não publica nem agenda: postar é com o usuário.

### 0. Setup (uma vez)
Precisa de Python 3.10 ou mais novo no PATH (no Windows: `winget install -e --id Python.Python.3.12`).
```bash
python3 "$SKILL_DIR/scripts/setup.py" --detectar          # Windows: python ...
```
Mostra a máquina (sistema, GPU NVIDIA, FFmpeg, chaves de API) e as opções de transcrição. **Mostre as opções
ao usuário e deixe ele escolher**; não escolha por ele quando houver custo (API) ou demora (processador):
- `mlx`: local no Mac com chip Apple, grátis e rápido.
- `local`: faster-whisper, grátis; rápido com placa NVIDIA, lento só com processador (1 h de áudio leva uns
  20 min num processador rápido e pode passar de 1 h num notebook simples). Nunca suponha que há NVIDIA: o setup detecta.
- `groq`: API do Groq, ~US$ 0,04 por hora de áudio, chave em `GROQ_API_KEY`.
- `openai`: API da OpenAI (`whisper-1`), ~US$ 0,36 por hora de áudio, chave em `OPENAI_API_KEY` (o login do
  ChatGPT no Codex não serve; é uma chave de API à parte).
```bash
python3 "$SKILL_DIR/scripts/setup.py" --transcricao <opção>
```
Instala o FFmpeg com libass (queima a legenda; Homebrew no Mac, winget no Windows), um runtime de JavaScript
para o yt-dlp e o venv com os pacotes, e grava a escolha em `config.json`. Se ele instalar programa novo no
Windows, peça ao usuário para reabrir o terminal (ou o Codex) e rode de novo. Com API, a chave fica numa
variável de ambiente que o próprio usuário define; nunca peça para ele colar a chave no chat. O primeiro uso
local baixa o modelo (~1,6 GB). Para trocar depois, rode `--transcricao` de novo ou passe `--motor` ao
`transcrever.py`.

### 1. Baixar e transcrever
```bash
"$PY" "$SKILL_DIR/scripts/baixar.py" "<link ou arquivo>" "$PASTA"   # arquivo do próprio canal: --canal @handle
"$PY" "$SKILL_DIR/scripts/transcrever.py" "$PASTA"            # --idioma pt|en; padrão: detecta
"$PY" "$SKILL_DIR/scripts/janelas.py" "$PASTA"                # 12 min, 2 min de sobreposição
```
Prefira o arquivo bruto quando o usuário tiver: tem mais qualidade que o baixado e não depende do
yt-dlp. Com arquivo do próprio canal, passe `--canal`. Num link com
restrição, `--cookies firefox` (no Windows o Chrome costuma bloquear a leitura dos cookies).
Transcrição com tempo por palavra: a borda do corte se decide no primeiro segundo, e só a
palavra dá essa precisão. Use a melhor resolução: o maior ganho visual vem da fonte.

### 2. Selecionar (você, o agente, lendo as janelas)

**Foco (opcional).** Se o usuário disser o que priorizar ou evitar ("a parte de custos", "nada de tutorial"),
grave como `foco` e passe o mesmo texto às três etapas: mapa, seleção e revisão cética. No Remi o foco
chegava só ao seletor e o revisor desfazia; aqui ele vale até o fim. O foco é viés, não muda a régua.

**Mapa do episódio.** Antes das janelas, leia a transcrição inteira de uma vez (ou as janelas em
sequência) e grave `$PASTA/mapa.md`: os tópicos do episódio na ordem, cada um com início–fim e uma linha
do que se fala. Os seletores recebem o mapa junto com a janela. Ele serve para três coisas: achar arcos
longos que cruzam a borda de uma janela, não tirar dois cortes do mesmo assunto e conferir a cobertura.

Leia cada `janelas/NN.txt` e proponha candidatos. Para vídeo longo, se o seu agente tiver subagentes, use um por janela
devolvendo candidatos no formato de `candidatos.json`; depois **compare todos juntos** (rerank global),
porque notas dadas em janelas diferentes não se comparam, e confira se os escolhidos cobrem a timeline
inteira em vez de se amontoar no começo. Sem subagentes, leia as janelas em sequência e faça o mesmo
rerank no fim. Grave `$PASTA/candidatos.json`.

O que procurar, em ordem de força para este canal:
1. **Polêmica dita de fato:** opinião forte, afirmação que contraria o senso comum, conflito. É o motor
   decidido para o canal, sempre com a frase literal do falante.
2. Número surpreendente, história com virada, emoção crua (riso, raiva, vulnerabilidade), piada **com a
   reação junto**, frase citável sozinha, valor prático.

Régua de cada candidato (se falhar uma, descarte — encher a lista piora o lote):
- **Payoff em uma frase:** escreva em 2ª pessoa o que o espectador leva. Não cabe em uma frase → não é corte.
- **Autocontido para quem chega frio:** sem pronome solto, sem "como eu disse". Se o momento é uma
  resposta, o corte começa na pergunta.
- **Começa no forte:** o primeiro segundo já tem a afirmação, a pergunta ou a reação. Nada de saudação,
  "então", "bom".
- **Contém pergunta e resposta** (gancho → tensão → payoff) e **termina logo após o payoff**, com a reação.
- **Duração pelo momento:** acaba quando a resposta acaba. Os curtos ficam em 20–60 s.

Faça **duas passadas de seleção**: curtos (20–60 s) e **longos (60–180 s)**, marcados com
`"formato": "curto"|"longo"` (o `snap.py` só deduplica dentro do mesmo formato, porque o longo quase
sempre contém um curto). Sempre explore também os longos: o TikTok Creator Program só paga ≥ 1 min.
Régua extra do longo: arco completo (abre no forte, desenvolve, payoff claro no fim); algo novo a cada
~20–30 s (número, virada, exemplo, mini-payoff) e nenhum trecho morto de mais de ~15 s; autocontido
sem a tela. Não é o curto esticado com enrolação.
- **Variado:** não repita a mesma piada ou ponto em dois cortes.

Para cada candidato, escreva também:
- `gancho_tela`: ≤ 8 palavras, cria a pergunta sem entregar a resposta, fiel ao que foi dito.
- `titulo`: específico (pessoa + ação concreta ou número), nunca slogan, nunca o que a pessoa não disse.
- `teaser`: uma frase forte de 2–5 s de dentro do corte, ≥ 3 s depois do início. **A versão teaser é o
  padrão**: o `render.py` renderiza só ela, e a cronológica só quando o corte não tem
  teaser (`--versao ambas` se o usuário pedir as duas). Procure teaser em todo corte.
- `nota` 0–100: só serve para ordenar. É palpite, não previsão; o que vale é o número da conta depois.

Você julga sozinho, lendo o texto: sem heurística de pontuação por palavras-gatilho. As marcas de pausa
nas janelas ajudam a achar timing de piada e bordas.

### 2b. Revisão cética (uma passada, antes do snap)
Para cada candidato do rerank, dois céticos independentes, cada um tentando derrubá-lo (subagentes, se o agente tiver; senão, faça as
duas leituras você mesmo, uma de cada vez, relendo as palavras de `transcricao.json` sem olhar a sua nota):
- **Bordas e autocontido:** leem as palavras exatas de 3 s antes do início, do corte inteiro e de 3 s
  depois do fim em `transcricao.json`. O corte abre no forte, entende-se sem o resto do vídeo e sem a tela,
  termina logo após o payoff, e nenhuma palavra fica cortada na borda? No **longo**, também caçam trecho
  morto de mais de ~15 s no meio.
- **Payoff e fidelidade:** o payoff cabe numa frase e o trecho entrega? `gancho_tela`, `titulo` e teaser
  dizem só o que o falante disse? O teaser está dentro do corte, a ≥ 3 s do início, com 2–5 s?
Cada um devolve `mantem`, `ajusta` (com os tempos ou textos novos) ou `descarta`. Regra de junção:
qualquer `descarta` por problema no meio do corte derruba; `ajusta` aplica a correção (se os dois ajustam
o mesmo campo, fique com a que preserva o payoff inteiro). É **uma passada só**, sem loop nem nota de
corte: quem decide o resto é o usuário na tabela. No episódio de teste ela pegou corte terminando no meio
de uma palavra e derrubou 4 de 9 longos com trecho morto.

### 3. Encaixar bordas e mostrar a tabela
```bash
"$PY" "$SKILL_DIR/scripts/snap.py" "$PASTA"
```
O código move as bordas para a palavra mais próxima (o LLM erra a conta em milissegundos) e, dentro da
pausa, para o instante mais silencioso do `audio16k.wav` (não corta em respiração nem em começo de som;
nunca fica mais alto que a folga fixa antiga); segura de 0,8 a 1,5 s de reação no fim quando há pausa e
tira duplicados (≥ 25 % de sobreposição fica o de maior nota). Se a transcrição gruda as palavras (pausa
zero), não há onde escolher e vale a folga fixa: o ganho aparece mais no teaser e nas falas com pausa.
Mostre ao usuário a tabela que o script imprime (id, tempo, duração, tipo, gancho, payoff, avisos) e
**pare para ele aprovar, cortar ou ajustar**. Avisos de "abre com palavra de ligação" ou "pronome solto"
merecem nova proposta de início.

### 4. Layout (olhos baratos)
Para cada corte aprovado:
```bash
"$PY" "$SKILL_DIR/scripts/frames.py" "$PASTA" <id>
```
Olhe os 12 frames (abra as imagens) e grave em `cortes.json` o `layout`: `rosto` (uma pessoa em foco),
`split` (duas pessoas conversando, ambas no quadro na maior parte) ou `tela` (slide, tela, plano aberto
sem rosto útil). Tela compartilhada com cartão da webcam não precisa de layout: o reframe acha sozinho, trecho
a trecho, e usa `tela_rosto` (ver passo 5); com `tela`, o que não for tela + rosto vai para blur. Descarte o corte se o falante nem aparece no trecho ou se o som vem de outra fonte.
Se 25 % ou mais do corte é tela, ajuste `gancho_tela` e `titulo` para nomear o que aparece.

### 4b. Revisar as palavras da legenda
O ASR erra siglas, nomes e termos técnicos ("NPI" por "INPI"), e o erro vai queimado no vídeo.
Leia as palavras de cada corte aprovado (as de `transcricao.json` cujo meio cai no trecho) e grave
`$PASTA/correcoes.json` como `{"palavra_errada": "palavra_certa"}` (a chave é a palavra sem pontuação
final). Na dúvida, re-transcreva só aquele pedaço com `initial_prompt` contendo os termos do tema.
Cuidado para a chave não corrigir uma ocorrência legítima da mesma palavra em outro corte.

### 5. Reframe, legenda e render
```bash
"$PY" "$SKILL_DIR/scripts/reframe.py" "$PASTA" <id>
"$PY" "$SKILL_DIR/scripts/legenda.py" "$PASTA" <id>          # gera cronologica e teaser
"$PY" "$SKILL_DIR/scripts/render.py"  "$PASTA" <id>          # padrão: teaser (ou cronológica sem teaser)
```
- Reframe segue quem fala pela boca, com histerese; plano sem rosto vai para letterbox com fundo desfocado.
- Tela compartilhada (janela grande de bordas nítidas + rosto fora dela, como o cartão da webcam) vira
  `tela_rosto`: a tela 16:9 na largura cheia em cima (1080×608) e o rosto preenchendo o resto (1080×1312), com a
  cabeça inteira (topo do cabelo logo abaixo da tela); headline e legenda ficam empilhadas na emenda. Detecção
  automática por trecho: o corte pode alternar câmera aberta (crop) e tela, com a troca seca na mudança de plano.
- Visual padrão: Impact em caixa alta (a do sistema; para outra fonte, ponha o .ttf em `assets/fontes/`,
  carregada pelo `fontsdir` do render), ink `#30332C`, lime `#B4FF42`, paper `#F8F9F0`. Para usar as cores
  da sua marca, troque as constantes no topo de `scripts/legenda.py`.
- Legenda karaokê de até 3 palavras: paper com contorno ink, a palavra falada em lime; fora da área coberta
  pela interface (~580 px de baixo) e longe do rosto; nos trechos `tela_rosto`, sobre a emenda (80 px).
- Headline (gancho) durante o vídeo inteiro (dá o contexto a quem entra no meio): ink sobre caixa lime, no topo;
  nos trechos `tela_rosto`, apoiada na base da tela, logo acima da legenda (troca seca junto com o enquadramento).
- **Selo do canal:** só quando o usuário pedir: `render.py ... --selo` põe `assets/selo-canal.png` abaixo da
  legenda. Sem pedido, sem selo (ocupa muito espaço).
- Render em um passe só por versão (concatenar arquivos codificados desloca o lip sync), -14 LUFS.
- **Cópia para compartilhar:** depois de cada master, o `render.py` grava `render/share/<id>-<versao>.mp4`
  (720×1280, ~9,5 MB, nunca acima do bitrate do master) para mandar por WhatsApp ou e-mail. É só entrega:
  posta-se sempre o master. Corte acima de ~98 s passa de 10 MB (piso de 700 kbps) e o script avisa.
  Para refazer só a cópia: `render.py "$PASTA" <id> --so-share`.
- **Lote novo ou estilo novo:** renderize primeiro um corte-piloto, mostre ao usuário e só então o resto.
  Para ajustes, re-renderize só o corte alterado.

Edição: a escolha do trecho pesa mais, mas a edição não pode ser descuidada. Mantenha um padrão único
(um estilo de legenda, poucos efeitos). Filler e pausas **não** são removidos: em humor e reação, mexer
nas pausas mata o timing e muda a fala de outra pessoa.

### 6. QA
```bash
"$PY" "$SKILL_DIR/scripts/qa.py" "$PASTA" <id>
```
Confere 1080×1920, duração, volume, primeiro frame não preto e extrai frames em volta das junções.
Olhe esses frames. O QA automático não substitui ouvir: diga ao usuário quais cortes têm junção
(teaser→corte, troca de enquadramento) para ele ouvir esses pontos.

**Checklist antes de entregar** (responda sim/não para cada corte; conserte todo "não" antes de mostrar):
1. O gancho cai nos 3 primeiros segundos (na teaser, a frase do teaser é forte sozinha)?
2. O começo se entende com o som desligado (headline + imagem)?
3. O corte responde à pergunta que o gancho abre?
4. Todo número e afirmação na tela (headline, legenda, título) foi dito pelo falante?
5. Nos frames do QA, a legenda nunca cobre a boca nem o queixo, e a headline não cobre o rosto?
6. Nenhuma palavra ficou cortada na borda nem na junção do teaser (o QA não ouve: liste as junções ao usuário)?
7. Nenhum texto importante da fonte (números, tela) ficou fora do crop sem ser falado?
8. As correções de palavra (`correcoes.json`) foram aplicadas e não há sigla ou nome errado na legenda?

Escreva também 3 opções de legenda de post por corte em `cortes.json`
(`"legendas_post": [{"estilo", "texto"}]`): fiéis à fala (nada que não foi dito), específicas, com o
gancho na primeira linha (é o que aparece antes do "mais"), na voz do criador, sem cara de IA, até
~220 caracteres e no máximo 3 hashtags de tema. Confira cada uma contra as palavras do trecho.

### 7. Entregar e revisar
Mostre ao usuário uma tabela por corte: arquivo (`render/<id>-<versao>.mp4` e a cópia em `render/share/`),
duração, gancho, título, payoff, resultado do QA e as 3 legendas de post. Abra os vídeos para ele (`open` no Mac,
`start` no Windows). **Pare para ele aprovar ou recusar cada versão.** As notas vêm pelo chat ("no l02 aos 0:14 a
legenda cobre o queixo"): para localizar, converta o tempo do vídeo em tempo da fonte (na teaser, o teaser
vem antes do corte) e extraia um frame com FFmpeg se precisar ver. Aplique (bordas → `candidatos.json`/snap;
legenda → `correcoes.json` ou estilo; enquadramento → `layout`/reframe), re-renderize só os cortes
afetados e mostre de novo. Repita até ele aprovar.
Grave as decisões em `cortes.json` (`status` e, por versão, `versoes_aprovadas`). Cada nota sobre borda,
legenda ou enquadramento vira regra: acrescente em `references/notas.md` e leia esse arquivo no começo de
toda execução, para o usuário nunca dar a mesma nota duas vezes.

## Medir e realimentar

Quando o usuário trouxer números da conta (views, viewed vs swiped, retenção, likes), compare só dentro da
mesma conta e em pares (teaser × cronológica, título A × B, duração por faixa). Retenção é um sinal real,
mas o jogo é volume: use-a para ajustar ganchos e bordas, não como critério único. Like rate alto com poucas
views indica corte que só alcançou fãs (título dependente de contexto de fã). Registre o aprendizado em
`references/notas.md`.

## Sem fala

Gameplay, música ou ação: a transcrição não acha o momento. Avise o usuário; o caminho aqui é olhar frames
amostrados e picos de áudio, que este pipeline ainda não automatiza.
