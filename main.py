import json
import operator
import sqlite3
import uuid
from datetime import datetime
from pathlib import Path
from typing import TypedDict, Annotated, Optional

import pandas as pd
import yfinance as yf
from dotenv import load_dotenv
from pydantic import BaseModel, Field
from langchain_groq import ChatGroq
from langgraph.graph import StateGraph, START, END
from langgraph.types import interrupt, Command
from langgraph.checkpoint.memory import InMemorySaver
from markdown_pdf import MarkdownPdf, Section

from schemas import CompanyProfile, FinancialPeriod
from rag_news import news_rag
from rag_filings import filings_rag
from analysis import (profitability, liquidity, solvency, growth, cash_flow,
                      valuation, market_risk, profit_ratios, liquidity_ratios,
                      solvency_ratios, cash_ratios)
from intelligence import sentiment, anomaly_detection, event_impact

load_dotenv()
llm = ChatGroq(model="openai/gpt-oss-120b", temperature=0, max_retries=5)


# ==================== State ====================
class FinancialState(TypedDict, total=False):
    # User input
    user_query: str
    company: str
    ticker: str
    years: int
    peers: list
    suggested_peers: list

    # Data collection
    company_profile: dict
    financial_data: dict
    market_data: dict
    news_articles: list
    news_summary: str
    sec_filings: list
    filing_summary: str

    # Validation
    data_valid: bool
    missing_fields: list
    warnings: list

    # Quantitative analysis
    profitability: dict
    liquidity: dict
    growth: dict
    peer_comparison: dict
    solvency: dict
    cash_flow: dict
    valuation: dict
    market_risk: dict

    # Qualitative analysis
    anomalies: list
    sentiment: dict
    event_impact: dict
    evidence: str

    # Agent reasoning
    bull_thesis: str
    bear_thesis: str
    judge_verdict: str
    research_thesis: str

    # Sources and final report
    sources: Annotated[list, operator.add]
    final_report: str
    report_files: list
    research_id: int


# ==================== Helpers ====================
def find_ticker(company_name: str) -> Optional[str]:
    quotes = yf.Search(company_name, max_results=10).quotes
    stocks = [q for q in quotes if q.get("quoteType") == "EQUITY"]
    if not stocks:
        return None

    best = stocks[0]
    for q in stocks:
        if q["symbol"].endswith(".NS") and q.get("longname") == best.get("longname"):
            return q["symbol"]
    return best["symbol"]


def find_tickers(names, main_ticker):
    """Turn company names into tickers, skipping repeats and the main company."""
    tickers = []
    for name in names:
        ticker = find_ticker(name.strip()) if name.strip() else None
        if ticker and ticker != main_ticker and ticker not in tickers:
            tickers.append(ticker)
    return tickers


class ParsedQuery(BaseModel):
    company_name: Optional[str] = None
    peer_names: list[str] = Field(default_factory=list, description="Only competitors the user named")
    period_years: Optional[int] = Field(3, ge=1, le=10, description="Number of years of data to analyse")


SYSTEM_PROMPT = """Extract details from a financial research query.
- company_name: the company's common name with spelling corrected, without "Ltd", "Limited" or "Inc".
- period_years: the number of years the user asked for, otherwise 3.
- peer_names: names of other companies the user mentioned for comparison.
  If the user names no other company, leave it empty."""


def queryparser(state: FinancialState):
    response = llm.with_structured_output(ParsedQuery, method="json_schema").invoke([
        ("system", SYSTEM_PROMPT),
        ("human", state["user_query"]),
    ])
    name = response.company_name
    ticker = find_ticker(name) if name else None
    return {
        "company": name,
        "ticker": ticker,
        "years": response.period_years or 3,
        "peers": find_tickers(response.peer_names, ticker),
    }


def route_after_parser(state: FinancialState):
    return "suggest_peers" if state.get("ticker") else "insufficient_data"


class PeerSuggestion(BaseModel):
    company_names: list[str] = Field(description="Exactly 2 listed competitors")


def suggest_peers(state: FinancialState):
    if state.get("peers"):              # user already named competitors
        return {}

    result = llm.with_structured_output(PeerSuggestion, method="json_schema").invoke(
        f"Name exactly 2 publicly listed competitors of {state['company']} "
        f"(ticker {state['ticker']}). Prefer the same industry and market.")

    return {"suggested_peers": find_tickers(result.company_names[:2], state["ticker"])}


def confirm_peers(state: FinancialState):
    if state.get("peers"):
        return {}

    peers = state.get("suggested_peers", [])
    while True:
        answer = interrupt(
            f"Competitors to compare: {peers}\n"
            "Press Enter to accept, or type other company names separated by commas: ")

        if answer.lower() == "yes":
            return {"peers": peers}

        peers = find_tickers(answer.split(","), state["ticker"])


def company_profile(state: FinancialState):
    info = yf.Ticker(state["ticker"]).info
    profile = CompanyProfile(
        ticker=state["ticker"],
        name=info.get("longName") or state["company"],
        sector=info.get("sector"),
        industry=info.get("industry"),
        market_cap=info.get("marketCap"),
        currency=info.get("currency") or "Unknown",
        description=info.get("longBusinessSummary"),
    )
    return {
        "company_profile": profile.model_dump(),
        "sources": [f"Yahoo Finance profile: {state['ticker']}"],
    }


def get_value(table, row, date):
    """Return one number from a table, or None if it is not there."""
    if row in table.index and date in table.columns:
        value = table.loc[row, date]
        if pd.notna(value):
            return float(value)
    return None


def financial_data(state: FinancialState):
    stock = yf.Ticker(state["ticker"])
    income = stock.income_stmt
    balance = stock.balance_sheet
    cashflow = stock.cashflow

    periods = []
    for date in income.columns[:state["years"]]: 
        period = FinancialPeriod(
            fiscal_year=date.year,
            revenue=get_value(income, "Total Revenue", date),
            gross_profit=get_value(income, "Gross Profit", date),
            operating_income=get_value(income, "Operating Income", date),
            net_income=get_value(income, "Net Income", date),
            ebitda=get_value(income, "EBITDA", date),
            interest_expense=get_value(income, "Interest Expense", date),
            total_assets=get_value(balance, "Total Assets", date),
            current_assets=get_value(balance, "Current Assets", date),
            inventory=get_value(balance, "Inventory", date),
            cash=get_value(balance, "Cash And Cash Equivalents", date),
            current_liabilities=get_value(balance, "Current Liabilities", date),
            total_debt=get_value(balance, "Total Debt", date),
            equity=get_value(balance, "Stockholders Equity", date),
            operating_cash_flow=get_value(cashflow, "Operating Cash Flow", date),
            capex=get_value(cashflow, "Capital Expenditure", date),
        )
        periods.append(period.model_dump())

    history = stock.history(period=f"{state['years']}y")
    prices = {}
    for date, price in history["Close"].items():
        prices[str(date.date())] = float(price)

    return {
        "financial_data": {"periods": periods},
        "market_data": {"close": prices},
        "sources": [f"Yahoo Finance financials: {state['ticker']}"],
    }


def news_retrieval(state: FinancialState):
    answer, articles = news_rag(state["company"])
    return {
        "news_articles": articles,
        "news_summary": answer,
        "sources": [a["url"] for a in articles],
    }


def filings(state: FinancialState):
    answer, files = filings_rag(state["company"], state["ticker"])
    return {"sec_filings": files, "filing_summary": answer, "sources": files}

CRITICAL = ["revenue", "net_income", "total_assets", "equity"]


def data_validator(state: FinancialState):
    all_periods = state.get("financial_data", {}).get("periods", [])
    periods = [p for p in all_periods
               if any(v is not None for k, v in p.items() if k != "fiscal_year")]

    missing = []
    warnings = []
    for p in periods:
        year = p["fiscal_year"]
        for field, value in p.items():
            if value is None:
                missing.append(f"{year}: {field}")

        revenue, gross = p["revenue"], p["gross_profit"]
        if revenue is not None and gross is not None and gross > revenue:
            warnings.append(f"{year}: gross profit is more than revenue")

        total, current = p["total_assets"], p["current_assets"]
        if total is not None and current is not None and current > total:
            warnings.append(f"{year}: current assets are more than total assets")

    if len(periods) < state["years"]:
        warnings.append(f"Asked for {state['years']} years, got {len(periods)}")
    if not state.get("market_data", {}).get("close"):
        warnings.append("No share price data")
    if not state.get("news_articles"):
        warnings.append("No news found")
    if not state.get("sec_filings"):
        warnings.append("No filings found")

    valid = bool(periods) and all(periods[0][f] is not None for f in CRITICAL)

    return {
        "financial_data": {"periods": periods},
        "data_valid": valid,
        "missing_fields": missing,
        "warnings": warnings,
    }


def insufficient_data(state: FinancialState):
    reasons = state.get("warnings", []) + state.get("missing_fields", [])[:10]
    message = (
        f"Could not analyse {state.get('company')} ({state.get('ticker')}): "
        "the company or its key financial data was not found.\n"
        + "\n".join(f"- {r}" for r in reasons)
        + "\nPlease check the company name."
    )
    return {"final_report": message}


def peer_comparison(state: FinancialState):
    result = {}
    for ticker in [state["ticker"]] + state.get("peers", []):
        data = financial_data({"ticker": ticker, "years": 1})["financial_data"]
        if not data["periods"]:
            result[ticker] = {"note": "No financial data found"}
            continue

        p = data["periods"][0]                   # latest year
        end = yf.Ticker(ticker).income_stmt.columns[0]
        result[ticker] = {
            "fiscal_year": p["fiscal_year"],
            "period_end": str(end.date()),
            **profit_ratios(p),
            **liquidity_ratios(p),
            **solvency_ratios(p),
            **cash_ratios(p),
        }
    return {"peer_comparison": result}

def evidence_builder(state: FinancialState):
    """Put all the findings into one text for the agents."""
    keys = ["company_profile", "profitability", "liquidity", "solvency", "growth",
            "cash_flow", "valuation", "market_risk", "peer_comparison",
            "sentiment", "anomalies", "event_impact",
            "news_summary", "filing_summary", "warnings"]
    text = ""
    for key in keys:
        value = state.get(key)
        if value:
            text += f"\n## {key}\n{json.dumps(value)}\n"
    return {"evidence": text}


BULL_PROMPT = """You are a bull analyst. Make the strongest honest case
FOR the company: its strengths and opportunities.

Rules:
- Use only the evidence given. Do not add facts or numbers from your own knowledge.
- Give 3 to 5 points. After each point, name the evidence section it came from.
- Ratios and growth values are fractions: 0.55 means 55%.
- If something important is missing from the evidence, say so.
- Keep it under 300 words. Do not give buy or sell advice."""

BEAR_PROMPT = """You are a bear analyst. Make the strongest honest case
AGAINST the company: its weaknesses and risks.

Rules:
- Use only the evidence given. Do not add facts or numbers from your own knowledge.
- Give 3 to 5 points. After each point, name the evidence section it came from.
- Ratios and growth values are fractions: 0.55 means 55%.
- If something important is missing from the evidence, say so.
- Keep it under 300 words. Do not give buy or sell advice."""

JUDGE_PROMPT = """You are an impartial judge of two analyst cases.

Rules:
- Check each point against the evidence. Reject claims the evidence does not support.
- Say which points are strongest on each side, and why.
- Say which side is better supported: bull, bear or balanced.
- Do not add new facts. Do not give buy or sell advice.
- Keep it under 300 words."""

THESIS_PROMPT = """You are a research analyst writing the final thesis.

Use these headings:
1. Summary
2. Strengths
3. Risks
4. Comparison with peers
5. Data gaps
6. Conclusion

Rules:
- Use only the evidence and the judge's verdict. Do not use rejected claims.
- Ratios and growth values are fractions: 0.55 means 55%.
- Keep it under 500 words. Do not give buy or sell advice."""


def bull_agent(state: FinancialState):
    response = llm.invoke([
        ("system", BULL_PROMPT),
        ("human", f"Company: {state['company']}\n\nEvidence:\n{state['evidence']}"),
    ])
    return {"bull_thesis": response.content}


def bear_agent(state: FinancialState):
    response = llm.invoke([
        ("system", BEAR_PROMPT),
        ("human", f"Company: {state['company']}\n\nEvidence:\n{state['evidence']}"),
    ])
    return {"bear_thesis": response.content}


def judge_agent(state: FinancialState):
    response = llm.invoke([
        ("system", JUDGE_PROMPT),
        ("human", f"""Company: {state['company']}

Evidence:
{state['evidence']}

Bull case:
{state['bull_thesis']}

Bear case:
{state['bear_thesis']}"""),
    ])
    return {"judge_verdict": response.content}


def thesis_generator(state: FinancialState):
    response = llm.invoke([
        ("system", THESIS_PROMPT),
        ("human", f"""Company: {state['company']}

Evidence:
{state['evidence']}

Judge's verdict:
{state['judge_verdict']}"""),
    ])
    return {"research_thesis": response.content}

def show(value):
    """Make a value easy to read in the report."""
    if value is None:
        return "-"
    if isinstance(value, float) and abs(value) >= 1_000_000:
        return f"{value / 1_000_000_000:.2f} billion"
    if isinstance(value, float):
        return f"{value:.2f}"
    return str(value)


def make_table(title, data):
    """data looks like {"2026": {"roe": 0.76}, "2025": {...}}"""
    if not data:
        return ""
    columns = list(data.keys())
    metrics = []
    for column in columns:
        for name in data[column]:
            if name not in metrics:
                metrics.append(name)

    table = f"\n## {title}\n\n"
    table += "| Metric | " + " | ".join(columns) + " |\n"
    table += "|---" * (len(columns) + 1) + "|\n"
    for name in metrics:
        row = [show(data[column].get(name)) for column in columns]
        table += f"| {name} | " + " | ".join(row) + " |\n"
    return table


def report_generator(state: FinancialState):
    report = f"# {state['company']} ({state['ticker']}) Research Report\n\n"
    report += f"Date: {datetime.now():%d %B %Y}\n\n"
    report += state.get("research_thesis", "") + "\n"

    report += make_table("Profitability", state.get("profitability"))
    report += make_table("Liquidity", state.get("liquidity"))
    report += make_table("Solvency", state.get("solvency"))
    report += make_table("Cash Flow", state.get("cash_flow"))
    report += make_table("Peer Comparison", state.get("peer_comparison"))
    report += "\nMargins and returns are fractions (0.55 = 55%).\n"

    report += "\n## Bull Case\n\n" + state.get("bull_thesis", "")
    report += "\n\n## Bear Case\n\n" + state.get("bear_thesis", "")
    report += "\n\n## Judge's Verdict\n\n" + state.get("judge_verdict", "")

    report += "\n\n## Sources\n\n"
    for source in dict.fromkeys(state.get("sources", [])):
        report += f"- {source}\n"
    report += "\nThis report is AI-generated, not verified, and not investment advice.\n"

    Path("reports").mkdir(exist_ok=True)
    name = f"reports/{state['ticker']}_{datetime.now():%Y%m%d_%H%M%S}"

    Path(name + ".md").write_text(report, encoding="utf-8")

    data = dict(state)
    data.pop("market_data", None)   
    data.pop("evidence", None)    
    Path(name + ".json").write_text(json.dumps(data, indent=2, default=str),
                                    encoding="utf-8")

    pdf = MarkdownPdf()
    pdf.add_section(Section(report, toc=False))
    pdf.save(name + ".pdf")

    return {"final_report": report,
            "report_files": [name + ".md", name + ".json", name + ".pdf"]}

def save_research(state: FinancialState):
    db = sqlite3.connect("finsight.db")
    db.execute("""CREATE TABLE IF NOT EXISTS research (
                    id INTEGER PRIMARY KEY, created_at TEXT, company TEXT,
                    ticker TEXT, query TEXT, report TEXT)""")
    cursor = db.execute(
        "INSERT INTO research (created_at, company, ticker, query, report) "
        "VALUES (?, ?, ?, ?, ?)",
        (datetime.now().isoformat(), state["company"], state["ticker"],
         state["user_query"], state["final_report"]))
    db.commit()
    db.close()
    return {"research_id": cursor.lastrowid}


# ==================== Graph ====================
data_nodes = {"Company_profile": company_profile, "Financial_data": financial_data,
              "News_retrieval": news_retrieval, "Filings": filings}

analysis_nodes = {"profitability_node": profitability, "liquidity_node": liquidity,
                  "solvency_node": solvency, "growth_node": growth,
                  "cash_flow_node": cash_flow, "valuation_node": valuation,
                  "peer_node": peer_comparison, "market_risk_node": market_risk}

intel_nodes = {"sentiment_node": sentiment, "anomaly_node": anomaly_detection,
               "event_node": event_impact}


def route_after_validation(state: FinancialState):
    return list(analysis_nodes) if state["data_valid"] else "insufficient_data"


graph = StateGraph(FinancialState)

for name, fn in {**data_nodes, **analysis_nodes, **intel_nodes}.items():
    graph.add_node(name, fn)

graph.add_node("query_parser", queryparser)
graph.add_node("suggest_peers", suggest_peers)
graph.add_node("confirm_peers", confirm_peers)
graph.add_node("data_validator", data_validator)
graph.add_node("insufficient_data", insufficient_data)
graph.add_node("evidence_builder", evidence_builder)
graph.add_node("Bull_thesis", bull_agent)
graph.add_node("Bear_thesis", bear_agent)
graph.add_node("judge_node", judge_agent)
graph.add_node("thesis_node", thesis_generator)
graph.add_node("report_node", report_generator)
graph.add_node("save_node", save_research)

graph.add_edge(START, "query_parser")
graph.add_conditional_edges("query_parser", route_after_parser,
                            ["suggest_peers", "insufficient_data"])
graph.add_edge("suggest_peers", "confirm_peers")

for name in data_nodes:
    graph.add_edge("confirm_peers", name)
graph.add_edge(list(data_nodes), "data_validator")

graph.add_conditional_edges("data_validator", route_after_validation,
                            list(analysis_nodes) + ["insufficient_data"])
graph.add_edge("insufficient_data", END)

for name in intel_nodes:
    graph.add_edge(list(analysis_nodes), name)
graph.add_edge(list(intel_nodes), "evidence_builder")

graph.add_edge("evidence_builder", "Bull_thesis")
graph.add_edge("evidence_builder", "Bear_thesis")
graph.add_edge(["Bull_thesis", "Bear_thesis"], "judge_node")
graph.add_edge("judge_node", "thesis_node")
graph.add_edge("thesis_node", "report_node")
graph.add_edge("report_node", "save_node")
graph.add_edge("save_node", END)

app = graph.compile(checkpointer=InMemorySaver())

if __name__ == "__main__":
    app.get_graph().draw_mermaid_png(output_file_path="workflow.png")

    config = {"configurable": {"thread_id": str(uuid.uuid4())}}
    query = input("What do you want to research? ")
    response = app.invoke({"user_query": query}, config)

    while "__interrupt__" in response:
        question = response["__interrupt__"][0].value
        answer = input(question).strip() or "yes"
        response = app.invoke(Command(resume=answer), config)

    print(response.get("final_report"))
    print("\nFiles:", response.get("report_files"))