# canal-de-cortes

Skill para o [Codex](https://developers.openai.com/codex) e o [Claude Code](https://claude.com/claude-code)
que transforma um vídeo longo (podcast, live, entrevista ou vídeo do seu canal) em cortes verticais curtos
para TikTok e Instagram Reels. Roda no Windows, no Mac e no Linux.

O agente lê a transcrição e escolhe os momentos. Os scripts cuidam do resto: borda no ponto exato,
reenquadramento em 9:16 seguindo quem fala, legenda karaokê queimada e render final. A skill **não publica
nem agenda nada**: ela entrega os arquivos e para para você aprovar.

## O que ela faz

1. **Baixa** o vídeo na melhor resolução (`yt-dlp`) ou usa o arquivo bruto que você já tem.
2. **Transcreve** com tempo por palavra, no motor que você escolher (veja abaixo).
3. **Monta o mapa do episódio** e divide a transcrição em janelas de 12 min com sobreposição.
4. **Seleciona os momentos:** o agente lê as janelas, propõe cortes curtos (20–60 s) e longos (60–180 s)
   e faz um ranking global. Você pode dar um foco opcional ("só a parte de custos").
5. **Revisão cética:** dois revisores por candidato, um para bordas e outro para payoff e fidelidade,
   mantêm, ajustam ou descartam cada um.
6. **Encaixa as bordas** na palavra e no ponto mais silencioso da pausa (`snap.py`).
   **Primeira parada: você aprova a tabela de candidatos.**
7. **Reenquadra** em 9:16 seguindo o falante pela boca (MediaPipe). Sem rosto, usa letterbox com fundo desfocado.
8. **Legenda karaokê** de até 3 palavras, headline fixa no topo e, nos vídeos do canal, o selo do canal.
9. **Renderiza** num passe só de FFmpeg (-14 LUFS), na versão teaser (frase forte na abertura) ou
   cronológica, e grava uma cópia 720p de ~10 MB para mandar no WhatsApp.
10. **QA automático e checklist** de 8 perguntas. **Segunda parada: você aprova os vídeos.**

O passo a passo completo, com as regras de seleção, está em [`SKILL.md`](SKILL.md). O formato de cada
arquivo intermediário está em [`references/contrato.md`](references/contrato.md).

## Requisitos

- Codex ou Claude Code
- Python 3.10 ou mais novo (Windows: `winget install -e --id Python.Python.3.12`)
- Windows: winget (já vem no Windows 10 e 11). Mac: [Homebrew](https://brew.sh). Linux: FFmpeg com libass e
  deno ou node instalados pelo gerenciador de pacotes.

## Instalação

Codex (Windows, no PowerShell):

```powershell
git clone https://github.com/Anselmofilho/canal-cortes "$env:USERPROFILE\.agents\skills\canal-de-cortes"
```

Codex (Mac ou Linux):

```bash
git clone https://github.com/Anselmofilho/canal-cortes ~/.agents/skills/canal-de-cortes
```

Claude Code:

```bash
git clone https://github.com/Anselmofilho/canal-cortes ~/.claude/skills/canal-de-cortes
```

Sem git, baixe o ZIP pelo botão **Code** do GitHub e descompacte na mesma pasta. Depois peça ao agente
"faz o setup do canal de cortes". Ele roda `scripts/setup.py --detectar`, mostra o que achou na sua máquina e
pergunta como você quer transcrever:

| Opção | Onde roda | Custo | Quando usar |
|---|---|---|---|
| `mlx` | Mac com chip Apple | grátis | sempre que for Mac M1 ou mais novo |
| `local` | seu PC (faster-whisper) | grátis | com placa NVIDIA é rápido; só com processador, 1 h de áudio leva uns 20 min num processador rápido e pode passar de 1 h num notebook simples |
| `groq` | API do Groq | ~US$ 0,04 por hora de áudio | PC sem NVIDIA e pressa; chave em `GROQ_API_KEY` |
| `openai` | API da OpenAI (`whisper-1`) | ~US$ 0,36 por hora de áudio | se você já tem chave de API da OpenAI (`OPENAI_API_KEY`); o login do ChatGPT no Codex não serve |

Com a escolha feita, ele roda `setup.py --transcricao <opção>`, que instala o FFmpeg com libass (winget no
Windows, Homebrew no Mac), o resto das dependências num venv dentro da pasta da skill e grava a escolha em
`config.json`. No Windows, se ele instalar programa novo, feche e abra o Codex e peça o setup de novo. A chave
de API você define como variável de ambiente (`setx GROQ_API_KEY "sua-chave"` no Windows); não cole a
chave no chat.

## Uso

Mande o link ou o arquivo e peça os cortes:

> faz cortes desse vídeo: C:\Users\voce\Videos\episodio-12.mp4

> faz cortes desse episódio: https://www.youtube.com/watch?v=...

Os arquivos ficam em `~/cortes/<criador>/<AAAA-MM-DD>-<slug>/`, e os vídeos prontos em `render/`. Prefira o
arquivo bruto quando tiver: ele tem mais qualidade que o baixado.

## Personalizar

- **Selo do canal:** os vídeos do canal listado em `CANAIS_COM_SELO`, no topo de `scripts/render.py`, saem com
  `assets/selo-canal.png` abaixo da legenda. Para arquivo local, diga ao agente de que canal é o vídeo (ele passa
  `--canal @handle`). Para usar o seu, troque o PNG e a lista.
- **Cores e fonte da legenda:** constantes no topo de `scripts/legenda.py`. Para uma fonte que não está
  instalada, ponha o arquivo em `assets/fontes/`.
- **Regras do canal:** `references/notas.md` já traz as regras de estilo deste canal. Cada nota nova que você
  der vira regra ali, lida a cada execução.

## Direitos

Cortar conteúdo de terceiros exige permissão do criador. A ferramenta não resolve direitos autorais: a
responsabilidade é de quem publica. A skill também segue uma regra de fidelidade: nunca atribui ao falante,
no gancho, no título ou costurando trechos, algo que ele não disse.

## Licença

[MIT](LICENSE)
