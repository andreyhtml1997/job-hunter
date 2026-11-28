# job-hunter

A small AI-agent pipeline in Python that reads the official DOU vacancy feed every morning for jobs with mobilization deferment (бронювання), scores them against my profile with an LLM, and sends the top matches to Telegram.

**Status:** Day 1 of 11 — the collector downloads the DOU feed and logs how many vacancies it found.

## Roadmap

- [x] Collector: download the DOU RSS feed, logging
- [ ] Parser: title, company, city, link, description → JSON
- [ ] SQLite storage: only new vacancies, retries on network errors
- [ ] LLM filter: score 0–10 with a reason, strict JSON output
- [ ] Cost/quality comparison: Gemini vs OpenAI vs Anthropic vs local (Ollama)
- [ ] Delivery: Telegram, daily schedule, Google Sheets via OAuth
- [ ] Deploy to AWS (EC2, Parameter Store, S3 logs)
- [ ] One step rewritten in LangGraph, compared with plain code

## Run

```bash
python -m venv .venv
# Windows: .venv\Scripts\Activate.ps1    Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # then edit .env
python -m hunter
python -m pytest
```

Requests are made rarely and with pauses, for personal use only.
