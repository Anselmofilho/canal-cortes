# Notas do canal

Cada correção do usuário sobre bordas, legenda, enquadramento, gancho ou título vira uma regra aqui, com data.
Leia antes de toda execução, para a mesma nota nunca ser dada duas vezes.

- 2026-10-19 · Legendas e headlines seguem a identidade visual do canal: Impact em caixa alta, legenda paper
  (`#F8F9F0`) com a palavra falada em lime (`#B4FF42`), headline ink (`#30332C`) sobre caixa lime. Não voltar
  para amarelo/Arial.
- 2026-10-19 · O formato padrão é o teaser (frase forte na abertura); renderizar só a teaser por padrão.
- 2026-10-19 · Os cortes curtos sozinhos ficaram curtos demais: sempre explorar também cortes longos, de 60 s a 3 min.
- 2026-12-10 · O selo do canal (cartão com foto, "ANSELMO FILHO" e "vídeo completo no YouTube") só entra quando o
  usuário pedir: ocupa muito espaço. Render com `--selo`; imagem em `assets/selo-canal.png`.
- 2026-12-10 · Nos trechos de tela compartilhada (`tela_rosto`), o recorte de baixo fecha no rosto, sem ombros, mas
  com a cabeça inteira: o topo do cabelo aparece logo abaixo da tela (recorte só do rosto ficou estranho). A boca não
  precisa ficar acima da legenda.
- 2026-12-10 · Layout `tela_rosto` escolhido entre 3 variantes: headline de 56 px apoiada na base da tela e legenda de
  80 px sobre a emenda, os dois empilhados no meio do vídeo; o rosto embaixo fica sem texto. Descartadas: headline
  atravessando a emenda com a legenda por cima do cabelo, e headline no alto da tela (cobre o conteúdo da tela).
- 2026-10-20 · A headline fica na tela o vídeo inteiro: em 3 s não dava para ler com tanta informação na tela,
  e ela dá o contexto do assunto.
