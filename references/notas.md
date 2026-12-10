# Notas do canal

Cada correção do usuário sobre bordas, legenda, enquadramento, gancho ou título vira uma regra aqui, com data.
Leia antes de toda execução, para a mesma nota nunca ser dada duas vezes.

- 2026-10-19 · Legendas e headlines seguem a identidade visual do canal: Impact em caixa alta, legenda paper
  (`#F8F9F0`) com a palavra falada em lime (`#B4FF42`), headline ink (`#30332C`) sobre caixa lime. Não voltar
  para amarelo/Arial.
- 2026-10-19 · O formato padrão é o teaser (frase forte na abertura); renderizar só a teaser por padrão.
- 2026-10-19 · Os cortes curtos sozinhos ficaram curtos demais: sempre explorar também cortes longos, de 60 s a 3 min.
- 2026-10-19 · Cortes dos vídeos do canal @Anselmo_Filho levam o selo do canal (cartão com foto, "ANSELMO FILHO"
  em Impact e "vídeo completo no YouTube") logo abaixo da legenda, do 0,5 s ao fim. O `render.py` aplica sozinho
  quando o `uploader_id` de `fonte.info.json` está em `CANAIS_COM_SELO`; com arquivo local, passe
  `--canal @Anselmo_Filho` no `baixar.py`. Imagem em `assets/selo-canal.png`.
- 2026-10-20 · A headline fica na tela o vídeo inteiro: em 3 s não dava para ler com tanta informação na tela,
  e ela dá o contexto do assunto.
