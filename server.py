"""Web server for FinSight. Run with:  uvicorn server:server"""
import ast
import json
import math
import sqlite3
import uuid
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import StreamingResponse
from fastapi.staticfiles import StaticFiles
from langgraph.types import Command
from pydantic import BaseModel

from main import app as graph          # your LangGraph app

server = FastAPI(title="FinSight")
Path("reports").mkdir(exist_ok=True)

# the parts of the graph state that the page shows
UI_KEYS = ["company", "ticker", "years", "company_profile", "financial_data",
           "profitability", "liquidity", "solvency", "growth", "cash_flow",
           "valuation", "market_risk", "peer_comparison", "sentiment", "anomalies",
           "event_impact", "news_articles", "sec_filings", "warnings", "sources",
           "research_thesis", "bull_thesis", "bear_thesis", "judge_verdict"]


# ---------- database ----------
def database():
    db = sqlite3.connect("finsight.db")
    db.row_factory = sqlite3.Row
    # "research" is the table your main.py already fills
    db.execute("""CREATE TABLE IF NOT EXISTS research (
                    id INTEGER PRIMARY KEY, created_at TEXT, company TEXT,
                    ticker TEXT, query TEXT, report TEXT)""")
    # extra data for charts and tabs
    db.execute("""CREATE TABLE IF NOT EXISTS research_details (
                    research_id INTEGER PRIMARY KEY, data TEXT)""")
    return db


def clean(value):
    """Replace NaN and infinity, which the browser cannot read."""
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if isinstance(value, dict):
        return {key: clean(item) for key, item in value.items()}
    if isinstance(value, list):
        return [clean(item) for item in value]
    return value


def build_result(state):
    """Pick what the page needs from the final graph state."""
    data = {key: state.get(key) for key in UI_KEYS}
    data["query"] = state.get("user_query")
    data["report"] = state.get("final_report", "")
    data["files"] = ["/" + f for f in state.get("report_files", [])]

    # about 250 share prices are enough to draw the chart
    prices = sorted(state.get("market_data", {}).get("close", {}).items())
    step = max(1, len(prices) // 250)
    sampled = prices[::step]
    if prices and sampled[-1] != prices[-1]:
        sampled.append(prices[-1])
    data["prices"] = sampled
    return clean(json.loads(json.dumps(data, default=str)))


# ---------- running the graph ----------
def run_graph(graph_input, thread_id):
    """Send one line of JSON to the page after every step of the graph."""
    def line(**event):
        return json.dumps(event) + "\n"

    config = {"configurable": {"thread_id": thread_id}}
    yield line(type="start", thread_id=thread_id)
    try:
        for update in graph.stream(graph_input, config, stream_mode="updates"):
            if "__interrupt__" in update:          # waiting for the user
                message = update["__interrupt__"][0].value
                listed = message.split("\n")[0].split(":", 1)[1].strip()
                yield line(type="confirm", peers=ast.literal_eval(listed))
                return
            for node in update:
                yield line(type="node", node=node)

        state = graph.get_state(config).values
        result = build_result(state)
        if state.get("research_id"):
            with database() as db:
                db.execute("INSERT OR REPLACE INTO research_details VALUES (?, ?)",
                           (state["research_id"], json.dumps(result)))
            result["id"] = state["research_id"]
        yield line(type="done", result=result)
    except Exception as error:
        yield line(type="error", message=f"{type(error).__name__}: {error}")


class Question(BaseModel):
    query: str


class Answer(BaseModel):
    thread_id: str
    answer: str


@server.post("/api/start")
def start(data: Question):
    events = run_graph({"user_query": data.query}, str(uuid.uuid4()))
    return StreamingResponse(events, media_type="application/x-ndjson")


@server.post("/api/resume")
def resume(data: Answer):
    config = {"configurable": {"thread_id": data.thread_id}}
    if not graph.get_state(config).next:
        raise HTTPException(404, "This research session has ended. Start a new one.")
    events = run_graph(Command(resume=data.answer), data.thread_id)
    return StreamingResponse(events, media_type="application/x-ndjson")


# ---------- past research ----------
@server.get("/api/history")
def history():
    db = database()
    rows = db.execute("SELECT id, created_at, company, ticker, query "
                      "FROM research ORDER BY id DESC LIMIT 100").fetchall()
    db.close()
    return [dict(row) for row in rows]


@server.get("/api/history/{research_id}")
def one_research(research_id: int):
    db = database()
    row = db.execute("SELECT * FROM research WHERE id = ?", (research_id,)).fetchone()
    details = db.execute("SELECT data FROM research_details WHERE research_id = ?",
                         (research_id,)).fetchone()
    db.close()
    if row is None:
        raise HTTPException(404, "Research not found.")
    if details:
        return json.loads(details["data"])
    # research saved before the website existed has only the report text
    return {"company": row["company"], "ticker": row["ticker"],
            "query": row["query"], "report": row["report"], "files": []}


# keep these two lines at the bottom
server.mount("/reports", StaticFiles(directory="reports"), name="reports")
server.mount("/", StaticFiles(directory="static", html=True), name="static")
