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
| Recharts | rosca de sentimento, linha da trajetória |
| Tailwind | estilo |

Os tipos da API estão em `src/lib/api.ts`, junto com `EMOCOES` (ordem, nome e cor de cada
emoção, usados em todas as telas).

## Telas

| Rota | Tela | Consome | Conteúdo |
|---|---|---|---|
| `/login` | Login | `POST /login` | guarda `access_token` e `refresh_token` no `localStorage` |
| `/` | Dashboard | `GET /metricas`, `GET /conversas` | KPIs por mensagem de cliente (analisadas, % positivo/negativo/neutro), rosca de sentimento ao lado do **% de mensagens por emoção**, conversas com queda. O F1 dos modelos não aparece na interface (é métrica de pesquisa; continua em `GET /metricas`) |
| `/conversas` | Conversas | `GET /conversas?limite=500` | tabela com abertura → encerramento e alertas; filtros (todas, negativas, positivas, queda, pendentes) no cliente |
| `/conversas/[id]` | Conversa | `GET /conversas/<id>` | sentimento inicial e final (cor e ícone pelo rótulo, confiança e variação), predominante, pior momento com o trecho da mensagem, gráfico da trajetória, **resumo das emoções do cliente** e transcrição com **etiquetas de emoção** por mensagem (probabilidade no hover) |
| `/upload` | Upload | `POST /upload`, `POST /conversas/analisar`, `GET /conversas/analisar/<id>` | só `ADMIN`; envia o arquivo, escolhe o modelo (**BERTimbau por padrão**, o único que gera emoções; Léxico para comparação) e mostra o progresso dos lotes a cada 2 s |

## Limitações conhecidas

- **Sem horário das mensagens.** A API não devolve `enviada_em`, então a tela de conversa não mostra
  horários nem tempo de espera. Exportar PDF e compartilhar com gestor foram retirados até existirem.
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
