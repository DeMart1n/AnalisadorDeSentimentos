# Os modelos de IA do projeto, explicados sem termos técnicos

*Situação em 16/11/2026. A versão técnica está nos relatórios 03 (polaridade) e 04 (emoções).*

## O que o sistema faz

Um atendimento por chat é uma troca de mensagens entre o cliente e o atendente. O sistema lê
cada mensagem do cliente e responde duas perguntas:

1. **A mensagem é positiva, negativa ou neutra?** Essa resposta é chamada de polaridade.
2. **Que emoção aparece nela?** As opções são alegria, raiva, tristeza, medo, surpresa e nojo.
   Uma mensagem pode ter mais de uma emoção ao mesmo tempo, ou nenhuma.

Cada pergunta é respondida por um modelo diferente. Os dois modelos foram treinados pela equipe
a partir de um mesmo modelo de linguagem em português, o BERTimbau, criado por pesquisadores
brasileiros. A partir das respostas, o sistema mostra como o humor do cliente mudou do começo ao
fim da conversa.

## Como o modelo aprende

O modelo não recebe regras. Ele vê milhares de textos que já vêm com a resposta certa e ajusta
seus próprios parâmetros até acertar a maior parte deles. Depois disso, ele é testado em textos
que **nunca viu** no treino. Só esse teste final conta como resultado: acertar textos que já
apareceram no treino não prova nada.

## Polaridade: positivo, negativo ou neutro

**Com que dados treinamos.** Usamos cerca de 63 mil avaliações de produtos escritas por
compradores de lojas online brasileiras (Americanas e Olist). Cada avaliação vem com uma nota de 1
a 5 estrelas. Usamos as notas 1 e 2 como negativas, a nota 3 como neutra e as notas 4 e 5 como
positivas.

**Como fomos.** Para saber se um modelo grande vale o custo, comparamos três abordagens, da mais
simples para a mais sofisticada, todas no mesmo teste com 12.615 avaliações:

| Abordagem | Como funciona | Nota (0 a 1) |
|---|---|---|
| Lista de palavras | conta palavras boas e ruins do texto | 0,49 |
| Método estatístico simples | aprende quais palavras e pares de palavras indicam cada classe | 0,73 |
| **BERTimbau (modelo em uso)** | entende a frase inteira, com a ordem e o contexto das palavras | **0,77** |

A nota é uma média de acertos que dá o mesmo peso às três classes, para que a classe mais
frequente não esconda o desempenho nas outras. Na prática, o modelo em uso acerta cerca de
**4 de cada 5 mensagens**.

**O resultado mais interessante.** Quase todo o ganho está na passagem da lista de palavras para o
método estatístico simples. Esse método treina em segundos. O BERTimbau leva cerca de uma hora
de treino e ocupa mais de 400 MB, e melhora a nota em só 3 pontos. O método simples chega a 96%
do desempenho do modelo grande. Um teste estatístico confirmou que o BERTimbau é de fato melhor,
mas a diferença é pequena. Treinar o BERTimbau por mais tempo (duas rodadas em vez de uma) não
melhorou nada.

**Onde ele erra.** O modelo quase nunca confunde positivo com negativo. O erro está quase todo na
classe neutra, que ele acerta em cerca de 3 de cada 5 casos. A explicação está nos dados: uma
avaliação de 3 estrelas costuma ter elogio e reclamação juntos ("chegou rápido, mas a qualidade
deixa a desejar"). Ela não é neutra de verdade, e sim morna.

## Emoções

**Com que dados treinamos.** Usamos dois conjuntos públicos de mensagens de redes sociais
marcadas com emoções. O primeiro, o BRIGHTER, foi escrito e marcado por pessoas no português do
Brasil. O segundo, o GoEmotions, foi escrito em inglês e traduzido para o português com IA. O
modelo também lê a mensagem anterior da conversa, porque muitas vezes a emoção só fica clara com
o contexto.

**Resultado.** No teste com o BRIGHTER, que é o mais confiável, a nota do modelo é **0,50**. Como
referência, o Claude, um modelo de IA muito maior que o nosso, tirou 0,65 no mesmo teste. Por
emoção:

| Emoção | Nota | Leitura |
|---|---|---|
| alegria | 0,71 | funciona bem |
| raiva | 0,71 | funciona bem |
| tristeza | 0,66 | funciona bem |
| medo | 0,38 | quando marca, costuma acertar, mas deixa passar 3 de cada 4 casos |
| surpresa | 0,36 | mesmo comportamento do medo |
| nojo | 0,22 | a mais fraca; só 1 de cada 4 marcações está certa, e há poucos exemplos para aprender |

## Como os modelos rodam no sistema

Os dois modelos foram compactados para rodar mais rápido e gastar menos memória. A versão
compactada tem praticamente o mesmo desempenho da original (a nota muda na terceira casa
decimal), e as respostas são sempre as
mesmas para a mesma mensagem.

Durante os testes, descobrimos que uma limpeza de texto aplicada antes da classificação apagava
pistas de surpresa, como "?!?!" e "nossaaaa". Hoje o modelo de emoções recebe só a parte dessa
limpeza que protege dados pessoais, e a nota de surpresa voltou ao nível original.

## O que os números ainda não dizem

Estes pontos precisam aparecer no artigo:

1. **Nenhum número foi medido em conversa de atendimento real.** A polaridade foi testada em
   avaliações de produtos, e as emoções em redes sociais. São textos parecidos, mas não iguais a
   um chat com atendente. O mais provável é que o desempenho caia um pouco em conversas reais.
2. **O neutro do treino não é o neutro do atendimento.** No treino, neutro é uma avaliação morna,
   com sentimentos misturados. No atendimento, neutro é uma mensagem sem sentimento nenhum, como
   "meu pedido é o 4512". O modelo aprendeu o primeiro tipo e vai ser cobrado pelo segundo.
3. **O resumo da conversa não foi validado.** O sistema calcula como a conversa começou, como
   terminou e qual foi o pior momento, mas ninguém comparou esses resumos com a opinião de uma
   pessoa.
4. **Para medir no atendimento real, falta um conjunto de conversas reais marcado à mão.** O
   alvo é de cerca de 200 mensagens, com uma segunda pessoa marcando parte delas para conferir se
   as duas concordam. A ferramenta para isso já está pronta. Por enquanto só 2 mensagens reais
   foram marcadas.

## Em uma frase

Os modelos funcionam e estão prontos, mas o desempenho deles em atendimento real ainda precisa
ser medido com conversas reais marcadas à mão.
