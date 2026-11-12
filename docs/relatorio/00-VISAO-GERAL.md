# Relatório do Sistema — Visão Geral

Data do levantamento: 2026-11-12. Base: branch `feat/emocoes-pipeline` (PR #8), `db.sqlite3`
local, `models/metricas.json`, `models/metricas_emocoes.json` e a bancada.

Projeto: classificação de cada mensagem do cliente em conversas de atendimento em **polaridade**
(`positivo | negativo | neutro`) e **emoções** (alegria, raiva, tristeza, medo, surpresa, nojo),
com indicadores de trajetória da conversa. Entregável duplo: um web app (Django + Next) e um
artigo científico sobre o custo/benefício de cada degrau de modelo.

## Módulos

| Módulo | Documento | Estado |
|---|---|---|
| Frontend | [01-FRONTEND.md](01-FRONTEND.md) | **funcional** — 5 telas, emoções incluídas; telas novas ainda não vistas no navegador |
| Backend | [02-BACKEND.md](02-BACKEND.md) | **funcional** — 9 endpoints, JWT, classificação assíncrona (Celery), 197 testes |
| Polaridade | [03-MODELO-IA.md](03-MODELO-IA.md) | **fechado para a v1** — 3 degraus comparados por McNemar; BERTimbau 0,768 |
| Emoções | [04-MODELO-EMOCOES.md](04-MODELO-EMOCOES.md) | **fechado para a v1** — em produção; BRIGHTER 0,503 |

## Mapa em uma tela

```
Next.js (frontend/)  login · dashboard · conversas · conversa · upload
        ↓ HTTP/JSON + JWT
Django (app único `analise`)
  views.py ──> importacao.py    CSV/JSON → anonimização → banco, transação atômica
           ──> tasks.py         group Celery em lotes de 50 → workers (Redis)
                        └─> classificador.py
                              mapper → BERTimbau int8 (polaridade) + BERTimbau int8 (emoções)
           ──> indicadores.py   trajetória da conversa, calculada por consulta
                    ↓
      SQLite ou Postgres  +  models/bertimbau/, models/emocoes/
```

## Números do projeto

| | |
|---|---|
| Endpoints | 9 (+ `/api/docs` e `/api/openapi.yaml`) |
| Telas | 5 |
| Testes | 197 |
| Conversas no banco | 88.321 (63.071 b2w/olist, 25.248 BRIGHTER + GoEmotions-PT, 2 de chat de teste) |
| Mensagens classificadas em produção no banco local | 3 (polaridade), 0 (emoções) |
| Polaridade, BERTimbau | F1 macro 0,768 (teste de 12.615 reviews) |
| Emoções, BRIGHTER | F1 macro 0,503 (teto de um LLM: 0,651) |
| Pipeline (1 processo) | p50 19 ms, ~43 msg/s, 612 MB; ~95 msg/s com 4 processos |

## Progresso contra a spec

| # | Passo | Estado |
|---|---|---|
| 1 | Importação + models + carga da base pública | ✅ |
| 2 | Baselines léxico e TF-IDF com avaliação | ✅ |
| 3 | Fine-tune BERTimbau + McNemar | ✅ |
| 4 | API | ✅ (9 endpoints, JWT, assíncrona) |
| 5 | Frontend Next | ✅ 5 telas |
| 6 | Indicadores de sessão na UI | ✅ (com valores fixos de exemplo em parte da tela de conversa) |
| — | Emoções (fora da spec original) | ✅ treinado, em produção e no front |
| 7 | Artigo | ❌ não iniciado no repositório |

## O que falta para a versão final

**Bloqueia deploy:**

1. **Segredos no código.** `SECRET_KEY` está no `settings.py` e o `JWT_SECRET_KEY` cai nela sem
   variável de ambiente: quem lê o repositório assina um token de ADMIN. `DEBUG = True` e
   `ALLOWED_HOSTS = []` também estão fixos.
2. **Leitura sem login.** `GET /conversas`, `/conversas/<id>` e `/metricas` não exigem token.

**Bloqueia afirmar o desempenho no caso de uso:**

3. **Número no atendimento real.** A polaridade foi medida em reviews e as emoções em redes
   sociais. Há 2 mensagens de chat anotadas; o alvo são ~200 (`anotacao anotar`, ~40 min).
4. **Banco local não classificado.** Rodar a análise com BERTimbau sobre as bases para o
   dashboard mostrar dados reais.

**Qualidade conhecida, aceitável para v1:** neutro na polaridade (F1 0,605); medo, surpresa e
nojo nas emoções (F1 0,22–0,38 no BRIGHTER); valores fixos e botões sem ação na tela de conversa.
