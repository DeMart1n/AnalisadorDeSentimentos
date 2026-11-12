# Módulo Frontend

**Estado: funcional (12/11/2026).** Next.js 16 + React 19 em `frontend/`, consumindo a API JSON
do Django. As cinco telas existem e falam com o backend; as telas de emoção entraram no PR #8.
Verificação feita: `tsc --noEmit` sem erros. As telas novas de emoção ainda não foram conferidas
no navegador.

## Stack

| Peça | Uso |
|---|---|
| Next.js 16 (App Router), React 19, TypeScript | páginas em `src/app/` |
| TanStack Query 5 | busca e cache (`['metricas']`, `['conversas']`, `['conversa', id]`) |
| axios (`src/lib/api.ts`) | cliente com `NEXT_PUBLIC_API_URL` (padrão `http://localhost:8000/api`), token no header e renovação automática pelo `/refresh` |
| Recharts | rosca de sentimento, barras de F1, linha da trajetória |
| Tailwind | estilo |

Os tipos da API estão em `src/lib/api.ts`, junto com `EMOCOES` (ordem, nome e cor de cada
emoção, usados em todas as telas).

## Telas

| Rota | Tela | Consome | Conteúdo |
|---|---|---|---|
| `/login` | Login | `POST /login` | guarda `access_token` e `refresh_token` no `localStorage` |
| `/` | Dashboard | `GET /metricas`, `GET /conversas` | KPIs, rosca de sentimento, F1 dos três modelos, **% de mensagens por emoção**, conversas com queda |
| `/conversas` | Conversas | `GET /conversas?limite=500` | tabela com abertura → encerramento e alertas; filtros (todas, negativas, positivas, queda, pendentes) no cliente |
| `/conversas/[id]` | Conversa | `GET /conversas/<id>` | KPIs de abertura/encerramento/predominante/pior momento, gráfico da trajetória, **resumo das emoções do cliente** e transcrição com **etiquetas de emoção** por mensagem (probabilidade no hover) |
| `/upload` | Upload | `POST /upload`, `POST /conversas/analisar`, `GET /conversas/analisar/<id>` | só `ADMIN`; envia o arquivo, escolhe o modelo (**BERTimbau por padrão**, o único que gera emoções; Léxico para comparação) e mostra o progresso dos lotes a cada 2 s |

## Limitações conhecidas

- **Valores fixos na tela de conversa.** Horários ("Hoje às 14:32", "14:38"), "Tempo de espera de
  12 min" e os números dos KPIs de abertura/encerramento (`+0.82`, `-0.78`) são texto fixo, não
  vêm da API. Os botões "Exportar PDF" e "Compartilhar com Gestor" não fazem nada.
- **Lista limitada a 500 conversas**, sem paginação; os filtros rodam só sobre essas 500.
- **Token no `localStorage`**: exposto a qualquer script injetado na página (XSS).
- **Lint**: `eslint` acusa `any` nos gráficos e aspas sem escape no tooltip, herdados das telas
  originais.
- Conversas classificadas antes das emoções existirem mostram "Sem emoções classificadas" até
  serem analisadas de novo com o BERTimbau.

## Como rodar

```bash
cd frontend
npm install
npm run dev        # http://localhost:3000
```

O backend precisa estar de pé (`uv run manage.py runserver`, Redis e ao menos um worker Celery
para analisar). Para outro endereço da API: `NEXT_PUBLIC_API_URL=http://host:8000/api`.
