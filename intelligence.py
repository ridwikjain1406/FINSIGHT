from typing import Literal
import pandas as pd
from pydantic import BaseModel
from langchain_groq import ChatGroq
from dotenv import load_dotenv

load_dotenv()
llm = ChatGroq(model="openai/gpt-oss-120b", temperature=0)


def make_news_text(articles):
    """Join all articles into one numbered text for the LLM."""
    text = ""
    number = 0
    for a in articles:
        text += f"{number}. {a['title']}: {a['snippet']}\n"
        number += 1
    return text


# ---------- Node 23: Sentiment ----------
class ArticleSentiment(BaseModel):
    title: str
    sentiment: Literal["positive", "neutral", "negative"]
    reason: str

class NewsSentiment(BaseModel):
    articles: list[ArticleSentiment]

def sentiment(state):
    news = state.get("news_articles", [])
    if len(news) == 0:
        return {"sentiment": {"label": "no news"}}

    prompt = (f"Say whether each article is positive, neutral or negative "
              f"for {state['company']}, with a short reason.\n\n"
              + make_news_text(news))
    result = llm.with_structured_output(NewsSentiment, method="json_schema").invoke(prompt)

    positive = 0
    neutral = 0
    negative = 0
    details = []

    for item in result.articles:
        if item.sentiment == "positive":
            positive += 1
        elif item.sentiment == "negative":
            negative += 1
        else:
            neutral += 1
        details.append(item.model_dump())

    # the overall label is whichever side has more articles
    if positive > negative:
        label = "positive"
    elif negative > positive:
        label = "negative"
    else:
        label = "neutral"

    return {"sentiment": {"label": label, "positive": positive,
                          "neutral": neutral, "negative": negative,
                          "articles": details}}


# ---------- Node 24: Anomaly detection ----------
def anomaly_detection(state):
    found = []
    periods = state["financial_data"]["periods"]    # newest year first

    # 1. big change in revenue from one year to the next
    for i in range(len(periods) - 1):
        new = periods[i]
        old = periods[i + 1]
        if new["revenue"] and old["revenue"]:
            change = (new["revenue"] - old["revenue"]) / old["revenue"]
            if change > 0.5 or change < -0.2:
                found.append(f"{new['fiscal_year']}: revenue changed {change:.0%}")

    # 2. profit is high but little cash came in
    for p in periods:
        profit = p["net_income"]
        cash = p["operating_cash_flow"]
        if profit is not None and cash is not None:
            if profit > 0 and cash < 0.5 * profit:
                found.append(f"{p['fiscal_year']}: cash flow is less than half of profit")

    # 3. share price moved more than 10% in one day
    prices = state["market_data"].get("close", {})
    previous = None
    for day in sorted(prices):
        price = prices[day]
        if previous is not None:
            move = (price - previous) / previous
            if abs(move) > 0.10:
                found.append(f"{day}: price moved {move:.1%}")
        previous = price

    return {"anomalies": found}


# ---------- Node 25: Event impact ----------
class Event(BaseModel):
    article_number: int
    event: str
    impact: Literal["positive", "negative", "neutral"]

class Events(BaseModel):
    events: list[Event]

def price_change(prices, date):
    """Price change over about 3 trading days from the article date."""
    date = pd.to_datetime(date, errors="coerce")
    if pd.isna(date):
        return None

    event_day = date.strftime("%Y-%m-%d")
    before = []
    after = []
    for day in sorted(prices):
        if day < event_day:
            before.append(prices[day])
        else:
            after.append(prices[day])

    if len(before) == 0 or len(after) == 0:
        return None

    old_price = before[-1]           # last price before the news
    new_price = after[:3][-1]        # price up to 3 days later
    return round((new_price - old_price) / old_price, 4)

def event_impact(state):
    news = state.get("news_articles", [])
    if len(news) == 0:
        return {"event_impact": {"events": []}}

    prompt = (f"List up to 5 major events about {state['company']} from these "
              f"articles. Skip predictions and do not repeat events.\n\n"
              + make_news_text(news))
    result = llm.with_structured_output(Events, method="json_schema").invoke(prompt)

    prices = state["market_data"].get("close", {})
    events = []

    for e in result.events:
        if 0 <= e.article_number < len(news):
            article = news[e.article_number]
            events.append({
                "event": e.event,
                "impact": e.impact,
                "url": article["url"],
                "price_move": price_change(prices, article["date"]),
            })

    return {"event_impact": {"events": events}}