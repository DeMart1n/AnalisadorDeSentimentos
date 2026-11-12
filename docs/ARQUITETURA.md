# Arquitetura

## Visão geral

```
frontend/ (Next.js)   login · dashboard · conversas · conversa · upload
        ↓  HTTP/JSON + JWT
Django  ──  analise/views.py      (9 endpoints + /api/docs)
              ↓
            importacao.py         (CSV/JSON → banco, anonimização, transação atômica)
            tasks.py              (group Celery em lotes de 50 conversas)
              ↓  Redis
            worker Celery ──> classificador.py
                                ├─ ConversaIAMapper   (sanitização; redução de ruído só na polaridade)
                                ├─ BERTimbau int8     polaridade (positivo | negativo | neutro)
                                └─ BERTimbau int8     emoções (6, multi-rótulo, par anterior+atual)
              ↓
            indicadores.py        (trajetória da conversa, calculada por consulta)
            avaliacao*.py         (split, F1 macro, McNemar; F1 por emoção com IC)
              ↓
            SQLite ou Postgres  +  models/bertimbau/, models/emocoes/ (pesos em disco)
```

Um único app Django (`analise`). A inferência saiu da request: `POST /api/conversas/analisar`
divide as conversas em lotes de 50 (`LOTE_CONVERSAS`), enfileira um `group` do Celery
(`analise/tasks.py: classificar_lote`) e responde 202 com `tarefa_id`; o progresso sai de
`GET /api/conversas/analisar/<tarefa_id>`. Os workers (Redis como broker, `--pool=solo`, escala
com `docker compose up --scale worker=N`) rodam os dois BERTimbau int8 via ONNX Runtime, sem torch.

## Estrutura de arquivos

```
AnalisadorDeSentimentos/     projeto Django (settings, urls raiz, wsgi/asgi, celery)
analise/
  models.py                  Conversa, Mensagem, RotuloEmocao, Users e as constantes de rótulo/autor/emoção
  importacao.py              leitura e validação de CSV/JSON
  anonimizador.py            e-mail, CPF/CNPJ, cartão, telefone e nomes, antes de gravar
  auth.py · user/ · dtos/    JWT (login, refresh, papéis ADMIN/USER) e validação de payloads
  cors_middleware.py         CORS e preflight
  tasks.py                   tarefa Celery `classificar_lote`
  classificador.py           aplica polaridade + emoções às mensagens já gravadas, em lotes de 256
  indicadores.py             indicadores de sessão
  mappers/ia_mapper.py       sanitização, mitigação de prompt injection e redução de ruído
  avaliacao.py               polaridade: split por conversa, F1 macro, matriz, McNemar
  avaliacao_emocoes.py       emoções: carga dos rótulos, split por fonte, F1 por emoção com IC
  views.py / urls.py         API
  tests.py, test_*.py        197 testes
  modelos/
    __init__.py              registro dos degraus e factory `carregar(nome)`
    lexico.py                degrau 1 (+ lexico_pt.txt, curado à mão)
    classico.py              degrau 2
    bertimbau.py             degrau 3, treino em PyTorch
    bertimbau_onnx.py        degrau 3 só para inferência (ONNX, sem torch)
    emocoes.py               modelo de emoções, treino em PyTorch
    emocoes_onnx.py          modelo de emoções só para inferência (ONNX)
  management/commands/       importação, treino, exportação, avaliação, anotação e bancada (ver README)
frontend/src/
  app/                       páginas: / (dashboard), conversas, conversas/[id], upload, login
  lib/api.ts                 cliente axios com refresh de token e os tipos da API
models/
  bertimbau/                 polaridade: pesos de treino + model.onnx + model.int8.onnx
  emocoes/                   emoções: idem + limiares.json
  metricas.json              saída de `avaliar --salvar`, consumida por GET /api/metricas
  metricas_emocoes.json      saída de `avaliar_emocoes --salvar`
  splits/polaridade.json     teste congelado da polaridade
  bancada/referencia.json    saídas de referência da bancada (local, fora do git)
```

## Modelo de dados

```
Conversa
  id, origem_id, fonte, criada_em
  UNIQUE(fonte, origem_id)      → reimportar atualiza, não duplica

Mensagem
  conversa (FK), ordem, autor, texto, enviada_em,
  rotulo_pred, score, rotulo_real,
  emocoes_pred (JSON: ["raiva"]; [] = neutro; null = não classificada),
  emocoes_score (JSON: probabilidade por emoção)
  UNIQUE(conversa, ordem)       → ordem é a posição na conversa, não pode repetir
  ordering = [conversa_id, ordem]

RotuloEmocao                    → rótulos de referência das emoções (a previsão fica na Mensagem)
  mensagem (FK, PROTECT), origem (humano | llm | original_dataset), anotador,
  alegria, raiva, tristeza, medo, surpresa, nojo (bool), intensidades, criado_em
  UNIQUE(mensagem, origem, anotador)  → vários anotadores por mensagem, daí sai o Kappa

Users
  name, email (único), role (ADMIN | USER), password (hash), created_at, updated_at
```

`autor` ∈ `usuario | atendente | sistema`. **Só mensagens de `usuario` são classificadas** —
mensagens de sistema ("você está na fila") e do atendente não representam o sentimento do
cliente e poluiriam os indicadores.

`rotulo_real` é o rótulo de referência (vem do rating do dataset público ou de anotação
manual); `rotulo_pred` e `score` são a saída do modelo. Os dois convivem: é o que permite
avaliar sem reimportar.

Indicadores de sessão **não são persistidos** — são calculados por consulta em
`indicadores.py`. Materializar só se ficar lento.

## Interface comum dos modelos

Todo degrau implementa a mesma coisa, para que a avaliação seja idêntica entre eles:

```python
treinar(textos, rotulos) -> None
prever(textos) -> (rotulos, scores)
nome: str
```

`carregar(nome)` resolve pelo `REGISTRO`. O `classico` e o `bertimbau` têm import tardio:
`sklearn` e `torch` pesam centenas de MB e o processo web não usa nenhum dos dois.

## Cache do modelo

`classificador.modelo()` é `@lru_cache(maxsize=2)` e vive no processo do worker, não no web.
Carregar o BERTimbau custa segundos e cada worker atende muitos lotes; `maxsize=2` permite
alternar entre dois degraus sem recarregar, sem segurar três modelos em memória. Para
`bertimbau` o cache guarda o `BertimbauOnnx`, e `classificador.modelo_emocoes()` guarda o
`EmocoesOnnx` (os dois `model.int8.onnx` gerados por `manage.py exportar_onnx`).
`BERTIMBAU_ONNX=model.onnx` troca os dois para fp32 e `ONNX_THREADS` limita os núcleos por worker.

## Pipeline de produção (`classificador.classificar_conversas`)

Com `bertimbau` (o padrão), cada lote de até 256 mensagens de cliente passa por:

1. **Mapper** (`ConversaIAMapper`): o texto completo da polaridade passa por sanitização +
   redução de ruído; o das emoções passa só pela sanitização (`texto_emocoes`). A redução de
   ruído derrubava surpresa de 0,35 para 0,28 no BRIGHTER e não muda a polaridade.
2. **Polaridade**: `BertimbauOnnx.prever` → `rotulo_pred`, `score`.
3. **Emoções**: `EmocoesOnnx.prever` com o par (mensagem anterior na conversa, de qualquer autor;
   mensagem atual), igual ao treino → `emocoes_pred` (emoções acima do limiar de cada uma em
   `models/emocoes/limiares.json`) e `emocoes_score`.
4. `bulk_update` dos quatro campos.

`lexico` e `classico` só fazem polaridade. Com `apenas_nao_classificadas`, entram as mensagens
sem polaridade ou sem emoções, para a base antiga ganhar as emoções sem reclassificar tudo.

## Mapeamento e Otimização para IA (`ConversaIAMapper`)

Antes de qualquer mensagem ser enviada à inferência (`bertimbau`, `classico` ou `lexico`), ela passa
pelo `ConversaIAMapper` (`analise/mappers/ia_mapper.py`). As emoções usam só o item 1:

1. **Segurança e Defesa em Profundidade:**
   - **Caracteres de controle e invisíveis:** Remoção de bytes nulos (`\x00`), caracteres de controle ASCII e *zero-width spaces* (`\u200b`, `\ufeff`).
   - **Mitigação de Prompt Injection:** Neutralização de tentativas de injeção ou subversão de contexto (ex.: `ignore all previous instructions`, delimitadores de sistema `<|im_start|>`, etc.), substituídos por `[REMOVIDO]`.
   - **Tags HTML e URLs:** Remoção de tags/scripts e substituição de URLs longas por `[URL]` (eliminando parâmetros de tracking que inflacionam tokens sem valor semântico).
2. **Redução de Ruído Cognitivo e Economia de Tokens:**
   - **Alongamento léxico:** Contração de letras repetidas em excesso (ex.: `"péssimooooo"` ➔ `"péssimoo"`), prevenindo a fragmentação da palavra em múltiplos subwords desconhecidos pelo tokenizador.
   - **Pontuação redundante:** Compressão de pontuações repetidas (`"?????"` ➔ `"?"`, `"!!!!!"` ➔ `"!"`).
   - **Normalização de espaços:** Comprime espaços e quebras de linha em espaço simples.
   - **Truncamento defensivo:** Limite seguro por mensagem (`limite_caracteres=512`).
3. **Atalhos Heurísticos Opcionais:**
   - Mensagens vazias ou saudações estritas e curtas (`"ok"`, `"obrigado"`) podem ser resolvidas de forma direta sem custo de GPU/inferência quando habilitado.

## Indicadores de sessão

Calculados sobre a sequência de `rotulo_pred` das mensagens do usuário, em ordem:

| Indicador | Definição |
|---|---|
| `abertura` | rótulo da primeira mensagem do usuário |
| `encerramento` | rótulo da última |
| `delta` | valor(encerramento) − valor(abertura), com positivo=1, neutro=0, negativo=−1 |
| `trocas_de_polaridade` | quantas vezes o sinal inverte, **ignorando neutros** |
| `pior_momento` | posição (1-based) da mensagem mais negativa |
| `n_mensagens` | mensagens de usuário com rótulo |

Neutros são descartados na contagem de trocas de propósito: `negativo → neutro → negativo`
é a mesma insatisfação continuando, não duas viradas.

Sem nenhuma mensagem rotulada, `indicadores()` devolve `None` — a conversa aparece na lista,
mas sem trajetória.

## Decisões deliberadas

- **Autenticação por JWT** (`analise/auth.py`): `@admin_required` no upload, `@jwt_required` na
  análise e no status dela. `GET /conversas`, `/conversas/<id>` e `/metricas` **não exigem token**:
  qualquer um que alcance a API lê as conversas (já anonimizadas). Proteger antes de expor fora
  da rede local. O cadastro (`/register`) sempre cria `USER`; ADMIN só pelo banco. Sem sessão,
  então sem CSRF (`@csrf_exempt`).
- **Segredos e `DEBUG`.** Hoje `SECRET_KEY` está no `settings.py`, `JWT_SECRET_KEY` cai nela se a
  variável de ambiente não existir, e `DEBUG = True`. **Bloqueia deploy:** quem lê o repositório
  consegue assinar um token de ADMIN. Mover para variáveis de ambiente antes de publicar.
- **SQLite local, Postgres com vários workers** (`DATABASE_HOST`): o SQLite trava o arquivo
  inteiro a cada escrita.
- **Importação atômica.** `importar()` é `@transaction.atomic`: ou o arquivo inteiro entra, ou
  nada entra. Um CSV meio importado é pior que um erro.
- **Reimportar substitui.** Mesma `(fonte, origem_id)` → as mensagens antigas são apagadas e
  regravadas. Corrigir um arquivo e reenviar não duplica. Exceção: mensagem com rótulo de
  emoção (`RotuloEmocao`, FK `PROTECT`) faz a reimportação falhar, para não perder anotação humana.
- **int8, não fp32.** Mesmo F1 (polaridade 0,768 × 0,769; BRIGHTER 0,503 × 0,503 medido na bancada)
  com menos da metade da memória e ~20% mais vazão.
