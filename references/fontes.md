# Fontes e decisões do estudo

Estudo feito em 2026-10-18, cruzando as 23 fontes abaixo (vídeos de criadores e repositórios open source de cortes).
Reestudar em abril de 2027.

## Decisões da curadoria
- **D1 Qual a duração ideal de um corte?** Leitura do estudo: o momento define o tamanho (20–60 s, teto 90 s; até 3 min só em argumento/riso contínuo). Como o canal é TikTok/Instagram, considerar o piso de 1 min quando a meta for o Creator Program do TikTok.
- **D2 Quantos posts por dia: volume ou poucos?** Volume alto. O jogo do canal é volume; como não posta no YouTube, a penalidade de produção em massa de out/2026 não se aplica.
- **D3 Edição e embalagem dão alcance, ou o que pesa é a escolha do trecho?** Escolha do trecho pesa mais, mas a edição não pode ser descuidada: padrão de qualidade consistente em todo corte.
- **D4 Polêmica como motor de alcance?** Polêmica puxa views: priorizar trechos com opinião controversa e conflito, dentro da fidelidade (D7): só o que o falante disse de fato.
- **D5 Guardar o payoff para o fim ou mostrar o momento forte primeiro?** Sem regra fixa: gerar as duas versões (teaser na abertura + payoff no fim, e cronológica) e escolher/testar por corte.
- **D6 A retenção decide sozinha se o corte viraliza?** Retenção é um sinal real das plataformas, mas o jogo é volume: entra como mais um fator, não como critério decisivo.
- **D7 Criar narrativa por cima da fala ou manter fidelidade?** Fidelidade: narrativa só com trechos reais; nunca atribuir ao falante algo que ele não disse.
- **D8 Canal de um criador só ou de vários criadores por tema?** Ancorar num criador.
- **D9 Programa de clipping pago por view é um caminho seguro?** Fora do foco: programa de clipping pago por view não entra no modelo do canal.
- **D10 O YouTube desmonetiza canal de cortes?** Não se aplica: os cortes vão só para TikTok e Instagram, não para o YouTube.
- **D11 Sinais automáticos de áudio e palavras-gatilho ajudam o LLM ou atrapalham?** Deixar o LLM julgar, sem heurística de pontuação por sinais de áudio ou palavras-gatilho.
- **D12 Uma chamada sobre a transcrição inteira ou janelas pequenas com ranking global?** Leitura do estudo: janelas com sobreposição + rerank global.
- **D13 Quando não dá para recortar no rosto: fundo desfocado, outro formato ou deixar inteiro?** Letterbox com fundo desfocado quando não há rosto para recortar.
- **D14 Publicar no automático ou exigir aprovação humana?** Automatizar a produção, sugerir um calendário de postagens e sempre pedir aprovação antes de postar.
- **D15 Montar o corte final: recodificar segmentos e concatenar, ou selecionar os frames num passe só?** Leitura do estudo: passe único selecionando os frames exatos.
- **D16 Diarização e eventos de áudio: pagar uma API ou ficar no local?** Local sempre (Whisper/WhisperX), aceitando diarização mais frágil.
- **D17 O título importa no Shorts?** Leitura do estudo: título específico e fiel, testado em pares.
- **D18 Borda do corte por palavra ou por linha de legenda?** Sempre por palavra: transcrição completa com tempo por palavra e snap em silêncio.
- **D19 Tirar filler e comprimir pausa na fala de terceiros?** Leitura do estudo: desligado em humor/reação; quando ligar, só com silêncio dos dois lados e sem acelerar a voz.

## Fontes

01. Jenny Hoyos (Jay Clouse) · https://www.youtube.com/watch?v=As7abwNhG7Y
02. heyDominik · https://www.youtube.com/watch?v=Xqy9L-88wcw
03. Daniel Bitton (Jack Neel) · https://www.youtube.com/watch?v=RCu9Hlpmoi0
04. Logan Smith · https://www.youtube.com/watch?v=gEQ0BLyVJhY
05. Marcos Lemos · https://www.youtube.com/watch?v=XU1xPnPpRz0
06. RunnyIA · https://www.youtube.com/watch?v=iPqnzsbBuJ4
07. OpusClip · https://www.youtube.com/watch?v=IunLg0FY5hY
08. Christian Peverelli · https://www.youtube.com/watch?v=HzXD4GVqXwM
09. Jason Cooperson · https://www.youtube.com/watch?v=XeTAlZiIWHE
10. Nate Herk · https://www.youtube.com/watch?v=ZNbgOhxhzXg
11. Rafa Voss · https://www.youtube.com/watch?v=SjlKBdgWrZ4
12. claude-shorts · https://github.com/agricidaniel/claude-shorts
13. clipify · https://github.com/louisedesadeleer/clipify
14. vidIQ · https://vidiq.com/blog/post/youtube-reused-content-policy-guide/
15. Outlier Kit · https://outlierkit.com/resources/youtube-shorts-original-content-update/
16. AutoClip · https://github.com/zhouxiaoka/autoclip
17. OpenShorts · https://github.com/mutonby/openshorts
18. AI YouTube Shorts Generator · https://github.com/anil-matcha/ai-youtube-shorts-generator
19. SupoClip · https://github.com/fujiwarachoki/supoclip
20. video-use · https://github.com/browser-use/video-use
21. OpenMontage · https://github.com/calesthio/openmontage
22. Herk Edit Kit · https://github.com/nateherkai/herk-edit-kit
23. podcli · https://github.com/nmbrthirteen/podcli
