# FinSight AI

A multi-agent equity research app built with LangGraph. Ask about a listed company and it
collects financial statements, news and SEC filings, calculates the ratios, runs a bull vs
bear debate with a judge, and writes a report.

## Features
- Parallel LangGraph workflow with human-in-the-loop competitor approval
- RAG over news and SEC filings (FAISS, BGE embeddings)
- Ratios calculated in Python, not by the LLM
- Web interface with live progress, charts and past research
- PDF, Markdown and JSON reports, saved in SQLite

##Workflow
<img width="1717" height="1682" alt="workflow" src="https://github.com/user-attachments/assets/d6231072-11e3-45db-ba90-0501c002d741" />


## Run it
```
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
```
Create `.env` with `GROQ_API_KEY`, `TAVILY_API_KEY` and `SEC_USER_AGENT`, then:
```
uvicorn server:server
```
Open http://127.0.0.1:8000

> Reports are AI-generated and not verified. They are not investment advice.
