# job-hunter

A small AI-agent pipeline in Python that reads the official DOU vacancy feed every 2 hours during the day for jobs with mobilization deferment (бронювання), scores them against my profile with an LLM, and sends the top matches to Telegram.

**Status:** Day 4 of 11 — the bot downloads the DOU feed with retries, stores every vacancy in SQLite (`data/hunter.db`) and scores each new one 0-10 with Claude Haiku against a candidate profile: strict JSON, prompt caching, tokens and price of every request in the log (`data/scored.json`, best first). 25 vacancies cost about $0.005.

## Roadmap

- [x] Collector: download the DOU RSS feed, logging
- [x] Parser: position, company, salary, cities, link, description → JSON
- [x] SQLite storage: only new vacancies, retries on network errors
- [x] LLM filter: score 0–10 with a reason, strict JSON output, token and cost log
- [ ] Cost/quality comparison on a small labeled eval set: Gemini vs OpenAI vs Anthropic vs local (Ollama)
- [ ] Delivery: Telegram with a webhook for 👍/👎 feedback, schedule every 2 hours, Google Sheets via OAuth
- [ ] Docker image and GitHub Actions CI (tests on every push)
- [ ] Deploy to AWS (EC2, Parameter Store, S3 logs)
- [ ] One step rewritten in LangGraph, compared with plain code

## Run

```bash
python -m venv .venv
# Windows: .venv\Scripts\Activate.ps1    Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # then edit .env: SC_ANTHROPIC_KEY
cp profile.example.md profile.md   # then describe the candidate
python -m hunter
python -m pytest
```

One small RSS request every 2 hours (08:00-20:00), with pauses between retries, for personal use only.
