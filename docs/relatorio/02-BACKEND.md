# Módulo Backend

**Estado: funcional (12/11/2026).** Django 6.1, app único `analise`, 9 endpoints com JWT,
importação transacional com anonimização, classificação assíncrona em workers Celery
(polaridade + emoções, int8 via ONNX), indicadores de sessão e a camada de avaliação. 197 testes
passando.

Detalhes de design em [docs/ARQUITETURA.md](../ARQUITETURA.md); contratos em
[docs/API.md](../API.md). Este documento é o estado verificado e o que falta.

## Composição

| Arquivo | Responsabilidade |
|---|---|
| `analise/views.py` | os endpoints |
| `analise/auth.py`, `analise/user/`, `analise/dtos/` | JWT (login, refresh, `ADMIN`/`USER`) e validação de payloads |
| `analise/importacao.py`, `analise/anonimizador.py` | leitura/validação de CSV/JSON e anonimização antes de gravar |
| `analise/tasks.py` | tarefa Celery `classificar_lote` |
| `analise/classificador.py` | cache dos modelos, mapper e classificação em lotes (polaridade + emoções) |
| `analise/mappers/ia_mapper.py` | sanitização, mitigação de prompt injection e redução de ruído |
| `analise/avaliacao.py`, `analise/avaliacao_emocoes.py` | split, F1, McNemar; F1 por emoção com IC |
| `analise/indicadores.py` | trajetória da conversa |
| `analise/modelos/` | léxico, clássico, BERTimbau (torch e ONNX), emoções (torch e ONNX) |
| `management/commands/` | 12 comandos: importação, treino, exportação, avaliação, anotação, bancada |
| testes | 197: `tests.py` 66, `test_api_analise.py` 47, `test_modelos.py` 41, `test_comandos.py` 31, `test_ia_mapper.py` 12 |

Cerca de 5.200 linhas de Python no app. Sem DRF nem microserviço.

## Modelo de dados

Esquema completo em [ARQUITETURA.md](../ARQUITETURA.md#modelo-de-dados): `Conversa`, `Mensagem`
(com `rotulo_pred`/`score` e `emocoes_pred`/`emocoes_score`), `RotuloEmocao` (rótulos de
referência das emoções, por anotador) e `Users`.

`autor ∈ usuario | atendente | sistema`. **Só mensagens de `usuario` são classificadas** —
sistema e atendente não representam o sentimento do cliente.

### Conteúdo real do banco (`db.sqlite3`, ~26 MB, 12/11/2026)

| Fonte | Conversas | Uso |
|---|---|---|
| b2w | 36.000 | polaridade (treino/teste) |
| olist | 27.071 | polaridade (treino/teste) |
| goemotions_pt | 20.596 | emoções (treino/teste) |
| brighter_ptbr | 4.652 | emoções (treino/teste) |
| atendimento-real, amostra | 2 | chat de teste manual |
| **total** | **88.321** | |

**O banco local está praticamente sem predições** (3 mensagens com `rotulo_pred`, nenhuma com
emoções). As bases foram importadas com o rótulo de referência e a avaliação usa esse rótulo,
não a predição. Para o dashboard mostrar dados, rode a análise com BERTimbau sobre as fontes.

## API

Contratos completos em [API.md](../API.md).

| Método | Rota | Acesso |
|---|---|---|
| POST | `/api/register`, `/api/login`, `/api/refresh` | público (cadastro sempre cria `USER`) |
| POST | `/api/upload` | `ADMIN` |
| POST | `/api/conversas/analisar` | JWT |
| GET | `/api/conversas/analisar/<tarefa_id>` | JWT |
| GET | `/api/conversas`, `/api/conversas/<id>`, `/api/metricas` | **público** |
| GET | `/api/docs`, `/api/openapi.yaml` | público |

### `POST /api/upload`

Recebe `multipart/form-data` com `arquivo` (CSV ou JSON UTF-8; formato decidido pela extensão)
e `fonte` opcional (padrão: nome do arquivo sem extensão).

Comportamento que importa:

- **Ou entra tudo, ou nada.** `importar()` é `@transaction.atomic`. Qualquer erro de esquema
  aborta o arquivo inteiro. Um CSV meio importado é pior que um erro.
- **Reimportar substitui.** Mesma `(fonte, origem_id)` → mensagens antigas apagadas e regravadas.
- **O upload só importa.** Classificar é `POST /api/conversas/analisar`, que enfileira lotes
  de 50 conversas e responde 202 com `tarefa_id`; nenhuma inferência roda dentro da request.
- 400 com `detalhes` (até 20 itens) na validação; 400 em não-UTF-8 e JSON malformado.

### `GET /api/conversas`

`fonte` filtra, `limite` corta em 500 (padrão 100). `total` é a contagem **sem** limite.
`prefetch_related("mensagens")` e indicadores calculados em Python.

### `GET /api/conversas/<id>`

Conversa completa com todas as mensagens em ordem, inclusive sistema e atendente; as do cliente
trazem polaridade e emoções. 404 com `{"erro": "conversa não encontrada"}`.

### `GET /api/metricas`

- `distribuicao`, `emocoes` e `total_conversas`: agregados **ao vivo** do banco sobre as
  predições. `emocoes` conta em Python (JSONField de lista não tem `contains` no SQLite); trocar
  por agregação no banco quando passar de milhões de mensagens.
- `modelos`: conteúdo de `models/metricas.json` (léxico, clássico e BERTimbau, de 13/10).

## Indicadores de sessão

Calculados sobre a sequência de `rotulo_pred` das mensagens de usuário, em ordem:

| Indicador | Definição |
|---|---|
| `abertura` | rótulo da primeira mensagem do usuário |
| `encerramento` | rótulo da última |
| `delta` | valor(encerramento) − valor(abertura), com positivo=1, neutro=0, negativo=−1 |
| `trocas_de_polaridade` | inversões de sinal, **ignorando neutros** |
| `pior_momento` | posição (1-based) da mensagem mais negativa |
| `n_mensagens` | mensagens de usuário com rótulo |

Neutros são descartados na contagem de trocas de propósito: `negativo → neutro → negativo` é a
mesma insatisfação continuando, não duas viradas. Sem nenhum rótulo, devolve `None`.

**Nunca foram avaliados.** Não existe referência anotada contra a qual medir — precisa de
conversa real com CSAT ou anotação manual.

## Cache do modelo

`classificador.modelo()` é `@lru_cache(maxsize=2)`, padrão `bertimbau`, e vive no worker, não no
processo web. Carregar o modelo custa segundos e cada worker atende muitos lotes; `maxsize=2`
permite alternar entre dois degraus sem recarregar nem segurar três modelos em RAM. O
`bertimbau` do worker é o `BertimbauOnnx` (int8, sem torch), e `modelo_emocoes()` guarda o
`EmocoesOnnx`. `classificar_conversas` pagina por pk em lotes de 256 mensagens, então a memória
não cresce com o tamanho da conversa. Fluxo completo em
[ARQUITETURA.md](../ARQUITETURA.md#pipeline-de-produção-classificadorclassificar_conversas).

## Comandos de gerenciamento

Lista completa no [README](../../README.md#comandos-de-gerenciamento). Os dois que medem o
sistema:

- `bancada` — mede o pipeline de produção sobre os testes congelados: F1 (int8), consistência
  (duas rodadas iguais e comparação com `models/bancada/referencia.json`, que guarda o hash dos
  pesos), latência p50/p95/p99 e vazão com 1, 2 e 4 processos. Último resultado: saídas
  idênticas em 16.555 entradas; p50 19 ms; 43 → 70 → 95 msg/s.
- `anotacao anotar` — anotação humana de emoções no terminal (ver
  [04-MODELO-EMOCOES.md](04-MODELO-EMOCOES.md#3-anotação)).

## Decisões deliberadas (não são dívida acidental)

- **Sem sessão, sem CSRF.** A autenticação é por JWT no header, então `@csrf_exempt` não abre
  brecha de CSRF.
- **SQLite por padrão.** Com `DATABASE_HOST` definido vira Postgres (RDS); no SQLite, `timeout`
  de 20 s para os workers esperarem o lock em vez de falhar.
- **Sem paginação por cursor.** Corte em 500; cursor entra quando doer.
- **Inferência em fila, não na request.** Lotes de 50 conversas num `group` do Celery; workers
  `--pool=solo` escalam com `docker compose up --scale worker=N` e `ONNX_THREADS` ≈ núcleos ÷
  workers. 503 se falta algum `model.int8.onnx` ou se o Redis está fora.

## Riscos e pendências do backend

| # | Item | Gravidade |
|---|---|---|
| 1 | `SECRET_KEY` no código e `JWT_SECRET_KEY` caindo nela: quem lê o repositório assina token de ADMIN. `DEBUG = True`, `ALLOWED_HOSTS = []` fixos | **alta — bloqueia deploy** |
| 2 | `GET /conversas`, `/conversas/<id>` e `/metricas` sem autenticação | alta antes de expor fora da rede local |
| 3 | Banco local sem predições: dashboard sem dados até rodar a análise | média |
| 4 | `GET /api/conversas` calcula indicadores em Python sobre até 500 conversas | média |
| 5 | `/metricas` conta emoções em Python | baixa (até milhões de mensagens) |
| — | ~~Classificação síncrona no upload~~, ~~CORS~~, ~~`metricas.json` sem BERTimbau~~ | resolvidos |
