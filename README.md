# Análise de Sentimentos em Atendimentos via Chat

Classificação de cada mensagem do cliente em conversas de atendimento em duas dimensões:
**polaridade** (`positivo | negativo | neutro`) e **emoções** (`alegria`, `raiva`, `tristeza`,
`medo`, `surpresa`, `nojo`; multi-rótulo, nenhuma = neutro), com indicadores de trajetória da
conversa inteira. Backend Django + API JSON + frontend Next.js; classificação assíncrona em
workers Celery com dois BERTimbau int8 via ONNX. Na polaridade, três modelos comparados
estatisticamente (léxico → TF-IDF → BERTimbau fine-tuned).

O objetivo final é um artigo científico sobre o custo/benefício de cada degrau. O web app é a
camada de apresentação em cima do resultado.

## Documentação

| Documento | Conteúdo |
|---|---|
| [SPEC.md](SPEC.md) | Escopo travado, decisões, riscos assumidos |
| [docs/ARQUITETURA.md](docs/ARQUITETURA.md) | Estrutura do código, modelo de dados, fluxo |
| [docs/TREINAMENTO.md](docs/TREINAMENTO.md) | Dados, pré-processamento, hiperparâmetros, reprodução |
| [docs/RESULTADOS.md](docs/RESULTADOS.md) | Métricas, matrizes de confusão, McNemar, análise de erro |
| [docs/API.md](docs/API.md) | Os endpoints REST, formatos de request/response e autenticação |
| [docs/openapi.yaml](docs/openapi.yaml) | Especificação OpenAPI 3.1 servida com interface interativa **Scalar** em `/api/docs` |
| [docs/relatorio/](docs/relatorio/00-VISAO-GERAL.md) | Relatório do sistema por módulo: [frontend](docs/relatorio/01-FRONTEND.md), [backend](docs/relatorio/02-BACKEND.md), [polaridade](docs/relatorio/03-MODELO-IA.md), [emoções](docs/relatorio/04-MODELO-EMOCOES.md) |
| [docs/emocoes/](docs/emocoes/fontes.md) | Fontes de dados de emoção e [guia de anotação](docs/emocoes/guia-anotacao.md) |
| [docs/relatorios/](docs/relatorios/) | Relatórios semanais datados (técnico, não técnico, cronograma) |

## Estado atual (12/11/2026)

Os modelos estão fechados para a v1. O que falta é **medir no atendimento real** (há 2
mensagens anotadas; o alvo são ~200) e preparar o deploy (ver [visão geral](docs/relatorio/00-VISAO-GERAL.md)).

**Polaridade** — teste congelado de 12.615 reviews (b2w + olist):

| Degrau | F1 macro | F1 neutro | Acurácia |
|---|---|---|---|
| 1. Léxico | 0,489 | 0,32 | 0,50 |
| 2. TF-IDF + LR | 0,735 | 0,56 | 0,76 |
| 3. BERTimbau (1 época) | **0,768** | 0,605 | 0,789 |

**Emoções** — F1 macro do modelo em produção (int8, com o pré-processamento de produção):

| Teste | F1 macro | Observação |
|---|---|---|
| BRIGHTER PT-BR (2.226) | **0,503** | anotação humana em português; o número que vale |
| GoEmotions-PT (2.059) | 0,652 | Reddit traduzido; inflado pela tradução e por rótulos mais amplos |

Teto de referência: um LLM (Claude) tirou 0,651 no mesmo teste BRIGHTER. Detalhes por emoção em
[04-MODELO-EMOCOES.md](docs/relatorio/04-MODELO-EMOCOES.md).

**Produção** (`manage.py bancada`, 1 processo, polaridade + emoções por mensagem): p50 19 ms,
p95 53 ms, ~43 msg/s, 612 MB; ~95 msg/s com 4 processos. Mesma entrada → mesma saída verificado
em 16.555 entradas. A versão fp32 dá o mesmo F1 com o dobro de memória, por isso a int8 fica.

## Setup

```bash
uv sync
uv run manage.py migrate
```

O banco (`db.sqlite3`, ~26 MB) e os pesos (`models/bertimbau/` e `models/emocoes/`, ~420 MB de
treino + 105 MB de int8 cada) **não estão no repositório** — são artefatos reconstrutíveis e o segundo passa do limite do GitHub. Para
gerar do zero, veja [docs/TREINAMENTO.md](docs/TREINAMENTO.md) (polaridade) e
[04-MODELO-EMOCOES.md](docs/relatorio/04-MODELO-EMOCOES.md#como-regenerar) (emoções).

## Uso rápido

```bash
uv run manage.py exportar_onnx   # uma vez por treino: gera model.int8.onnx em models/bertimbau e models/emocoes
redis-server &
uv run manage.py runserver
uv run celery -A AnalisadorDeSentimentos worker --pool=solo -l info   # 1 terminal por worker
```

A classificação (`POST /api/conversas/analisar`) roda nos workers Celery, não no processo web.
Cada worker é um processo com os dois BERTimbau int8 via ONNX Runtime (~610 MB, sem torch). Para ter
mais vazão, suba mais workers (`docker compose up --scale worker=N`) e ajuste
`ONNX_THREADS` ≈ núcleos ÷ workers. Com vários workers, use Postgres/RDS (`DATABASE_HOST`): o
SQLite trava o arquivo inteiro a cada escrita.

Frontend: `cd frontend && npm install && npm run dev` (http://localhost:3000; `NEXT_PUBLIC_API_URL`
aponta para a API). Telas: login, dashboard, conversas, conversa e upload (só `ADMIN`).

Acesse a documentação interativa em: **http://localhost:8000/api/docs** (Scalar) ou a especificação em **http://localhost:8000/api/openapi.yaml**.

```bash
TOKEN=$(curl -s -X POST http://localhost:8000/api/login -H 'Content-Type: application/json' -d '{"email":"admin@exemplo.com","password":"..."}' | python3 -c 'import json,sys; print(json.load(sys.stdin)["access_token"])')
curl -H "Authorization: Bearer $TOKEN" -F arquivo=@conversas.csv -F fonte=piloto http://localhost:8000/api/upload   # só ADMIN
curl http://localhost:8000/api/conversas
curl http://localhost:8000/api/conversas/1
curl http://localhost:8000/api/metricas
```

## Comandos de gerenciamento

| Comando | O quê |
|---|---|
| `importar_kaggle --dir <pasta> --bases b2w olist` | Converte o dataset público de polaridade para o esquema do projeto |
| `importar_conversas <arquivo> --fonte <nome>` | Importa CSV/JSON de conversas no esquema do projeto |
| `importar_brighter` · `importar_goemotions` | Importam os datasets de emoção ([fontes](docs/emocoes/fontes.md)) |
| `treinar_bertimbau --epocas 1` | Fine-tune da polaridade, salva em `models/bertimbau/` |
| `treinar_emocoes --epocas 2 --batch 32` | Fine-tune das emoções, salva em `models/emocoes/` com os limiares |
| `exportar_onnx` | Exporta os dois modelos para `model.onnx` (fp32) e `model.int8.onnx` (usado pelos workers) |
| `avaliar --modelos lexico classico bertimbau --salvar` | Compara os degraus de polaridade e grava `models/metricas.json` |
| `avaliar_emocoes --salvar` | F1 por emoção com IC 95% em cada teste (modelo torch) |
| `emocoes_llm exportar\|importar` | Rótulos de emoção por LLM: teto de comparação e notas para o treino |
| `anotacao anotar --fontes <f> --anotador <nome>` | Anotação humana às cegas no terminal, retomável ([guia](docs/emocoes/guia-anotacao.md)) |
| `anotacao exportar\|importar\|kappa` | O mesmo ciclo por CSV, e a concordância entre anotadores |
| `bancada` | Precisão, consistência (mesma entrada → mesma saída), latência e escala do pipeline de produção |

Todos rodam com `uv run manage.py <comando>`.

## Testes

```bash
uv run manage.py test analise
```

197 testes cobrindo importação e anonimização, os modelos, comandos, split/McNemar, indicadores,
mapper, a pipeline com emoções e os endpoints. Os modelos ONNX são substituídos por falsos nos
testes (não precisam dos pesos); a bancada é que mede os modelos reais.

## Stack

Python 3.12, Django 6.1, scikit-learn 1.9, PyTorch 2.13 (backend MPS no Apple Silicon),
transformers 5.16 (só treino), ONNX Runtime 1.31 (inferência), Celery 5.6 + Redis,
SQLite local ou Postgres (RDS). Dependência de dev: `kagglehub` para baixar o dataset.
