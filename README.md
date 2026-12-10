# MeetIQ

So I chose option 3 (Meeting Intelligence System) from the assignment because I feel like it is the right challenging assignment to do within the given time. I named it as MeetIQ, which is a local web app for meeting transcripts. You can import .txt transcript files with speakers and timestamps, and get source linked insights and ask questions across meetings with citations back to exact transcript lines.

Plus, I have added audio to text transcription as well. You can record there and you can save it as a meeting, and then you can do the same thing like get insights of that as well.

**Loom video (live demo):** https://www.loom.com/share/2d0fc8fb673c4c80b806890ca4f140d1

## Features

- **Library** – you can import up to 5 transcripts at once as files, each accepted or rejected separately. You can search or delete, and there is one-click sample data.
- **Meeting page** – transcript plus AI insights. I have separated it into summary, topics, decisions (marked as agreed, proposed, rejected or unclear), action items, blockers and open questions. Every insight links back to the transcript line it came from.
- **AI assistant** – chat across all meetings or selected ones. You can ask any question and it can answer from a particular meeting or multiple meetings, and it shows where it come from with citations. You can ask follow-up questions too, and if the answer is not in the transcripts it says it couldn't find it instead of making something up.
- **Record meeting** – record audio (or import an audio file), it gets transcribed, you review and fix the draft and save it as a meeting. The audio is deleted after transcription.
- **Works without an API key** – import, search and transcript still work, and AI buttons are disabled with a reason.

## Quick start

Use Docker for simplest implementation. Just you need an API key. For our implementation I use OpenAI (I'll explain why below), but any OpenAI-compatible endpoint works by changing `LLM_BASE_URL` and `LLM_MODEL` in `.env`.

```
cp .env.example .env        # set LLM_API_KEY
docker compose up --build   # open http://127.0.0.1:8000
```

Set `AUDIO_ENABLED=true` in `.env` for the recording feature. Data is saved in `./data`.

**Local development**

```
cd backend
uv sync
uv run uvicorn app.main:create_default_app --factory --host 127.0.0.1 --port 8000
```

```
cd frontend
npm ci
npm run dev      # http://localhost:5173
```

Transcript format: one line per turn, like `[00:00:12] Sarah: Let's prioritise auth.`

## Architecture

- **Frontend** – React 19 plus TypeScript, Tailwind for CSS, and TanStack Query for data fetching.
- **Backend** – FastAPI. There is no authentication or authorization, just a simple single web app which uses a modular monolith. Separate backend and frontend folders.
- **Storage** – I use SQLite because it is simple for me to integrate instead of going with Postgres. SQLite is the source of truth and Qdrant (embedded) is the search index.
- One container serves both the API and the built UI. I haven't chose multiple containers or something to make it difficult.

### RAG pipeline

1. It will parse the transcript text into turns with speaker and timestamp.
2. It will chunk by turns, so a turn is never cut in the middle and the chunks don't miss the context. Each chunk is around 320 tokens, overlapping by one turn so that it won't miss the context.
3. Embed with dense BGE small model vectors plus BM25 sparse vectors, which is local and free and easy for development.
4. I chose hybrid retrieval. When the user searches a query, it will look for the top 20 vectors as well as the top 20 exact keyword matches, and then use reciprocal rank fusion to get the top 8 chunks, ranked by the reciprocal rank fusion algorithm with a combination of vectors and exact keywords.
5. It rechecks in SQL that each meeting still exists and is in scope or not.
6. Then it goes to the LLM, and the model returns JSON with citation labels.
7. The server validates it and then rebuilds the citations and shows it in the UI.

## Key decisions

- **Hybrid retrieval** – because the meetings contain some exact keywords like AUTH-104 or ticket numbers that might be missed if I only chose embeddings. So I included hybrid, and I have built an evaluation pipeline to evaluate it.
- **Citations are rebuilt on the server, never copied from the model.** The model only picks the labels and the quoted text always comes from the stored transcript.
- **SQLite as the source of truth, Qdrant as a derived index.** So deleting or changing a meeting can't leave stale results, because every hit is rechecked in SQL.
- **Local embeddings and remote LLM.** Embedding is free and offline, so I did that.
- **LLM choice** – I tried multiple models from Groq, like GPT-OSS 120B and some more models, but they hit the API limit. The free tier only allows 8,000 tokens per minute, and one question with its evidence is already around 6,000 tokens, so it didn't suit my use case. So I gone with OpenAI's gpt-6.1-terra model, which has good reasoning and provides valuable summaries and insights.

## Evaluation

Retrieval evaluation on 21 hand-labelled questions over the sample meetings. Full results are in [evals/results/retrieval-2026-12-09.md](evals/results/retrieval-2026-12-09.md).

| Mode | Hit@1 | Hit@3 | MRR |
|---|---|---|---|
| Dense only | 0.50 | 0.78 | 0.66 |
| BM25 only | 0.67 | 0.83 | 0.78 |
| Hybrid | 0.61 | 0.89 | 0.77 |

Hybrid improves a lot compared to dense only, and it has the best Hit@3. But BM25 alone is still slightly better at Hit@1, so hybrid is not better everywhere. The set is small, so I didn't tune anything to change these numbers.

### Model choice

I ran the same demo questions on three OpenAI models:

| Model | Valid answer on first try | Cost per question (approx.) |
|---|---|---|
| gpt-6-luna | 2 of 3 | $0.001 |
| gpt-6.1-terra | 3 of 3 | $0.008 |
| gpt-6.2-sol | 3 of 3 | $0.015 |

All three were accurate. Terra was as good as Sol for half the price, and Luna needed a retry, so I chose Terra.

## Testing

For testing, I used pytest with multiple tests using fake LLM and transcription providers, so no paid API is needed (161 backend tests). The frontend has Vitest tests, and GitHub Actions runs lint, typecheck, tests and build on every push. The live test with the real model is opt-in: `uv run pytest -m live`.

## Limitations

- There is no speaker detection. It just gives us the transcription and we have to label the speakers manually in the draft, because due to the time constraint I couldn't build that.
- It is not built for mobile, only for web (desktop) screens.
- The evaluation golden set is really small. Answer quality was checked manually, only retrieval is evaluated automatically.

## With more time

- An answer quality eval, like checking each claim against its cited evidence, with human review.
- A bigger corpus to tune RRF and top K, plus a re-ranker.
- Speaker detection, and live captions via OpenAI's live transcription.
- Streaming answers, multi-user support and login.

## How I would productionize this

Right now it is a single user local app, so to serve millions of people I would change these things:

- **Database** – move from SQLite to Postgres, with each company's data separated (multi-tenant). SQLite is fine for one user but not for many users writing at the same time.
- **Search index** – move from embedded Qdrant to a Qdrant cluster (or similar), split by tenant. SQL stays the source of truth, and I would keep the index in sync with an outbox table so it never goes stale.
- **Background jobs** – right now indexing and transcription run inside the API process. At scale I would put them in a queue with separate workers, so they can retry and scale on their own.
- **Embeddings** – run them as a separate service on GPUs with batching, instead of inside the API.
- **Transcription** – hosted Whisper gets very expensive with millions of audio minutes, so I would self-host a speech model on GPUs and add speaker detection, so we don't need to label speakers manually.
- **LLM** – add a gateway in front of the model with rate limits and budget per customer, caching, a fallback provider, and routing easy questions to a cheaper model.
- **Users** – add login (SSO), organizations and roles, so people only see meetings they have access to. Also integrations with Zoom, Google Meet and Teams so meetings come in automatically instead of uploading files.
- **Quality** – a bigger evaluation set that runs in CI on every prompt or model change, plus monitoring of real answers (feedback, citation clicks, how often it says not found).
- **Monitoring and security** – tracing and dashboards for latency and cost per question, encryption, data retention and proper deletion (GDPR), and deploying on Kubernetes with autoscaling across zones.

What I would keep the same is the core idea: hybrid retrieval, citations rebuilt on the server, SQL as the source of truth, and saying "not found" instead of guessing. Scaling changes the infrastructure, not how the answers are trusted.
