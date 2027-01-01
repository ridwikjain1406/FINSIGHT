import pandas as pd
import yfinance as yf

def div(a, b):
    """a / b, or None if a value is missing or b is not positive."""
    if a is None or b is None or b <= 0:
        return None
    return round(a / b, 4)

def add(a, b):
    return None if a is None or b is None else a + b

def sub(a, b):
    return None if a is None or b is None else a - b

def by_year(state, formula):
    return {str(p["fiscal_year"]): formula(p)
            for p in state["financial_data"]["periods"]}

def profit_ratios(p):
    return {"gross_margin": div(p["gross_profit"], p["revenue"]),
            "operating_margin": div(p["operating_income"], p["revenue"]),
            "net_margin": div(p["net_income"], p["revenue"]),
            "roe": div(p["net_income"], p["equity"]),
            "roa": div(p["net_income"], p["total_assets"])}

def liquidity_ratios(p):
    return {"current_ratio": div(p["current_assets"], p["current_liabilities"]),
            "quick_ratio": div(sub(p["current_assets"], p["inventory"]), p["current_liabilities"]),
            "cash_ratio": div(p["cash"], p["current_liabilities"])}

def solvency_ratios(p):
    return {"debt_to_equity": div(p["total_debt"], p["equity"]),
            "debt_to_assets": div(p["total_debt"], p["total_assets"]),
            "interest_coverage": div(p["operating_income"], p["interest_expense"])}

def cash_ratios(p):
    fcf = add(p["operating_cash_flow"], p["capex"])
    return {"free_cash_flow": fcf,
            "fcf_margin": div(fcf, p["revenue"]),
            "cash_conversion": div(p["operating_cash_flow"], p["net_income"])}

def profitability(state):        # 15
    return {"profitability": by_year(state, profit_ratios)}

def liquidity(state):            # 16
    return {"liquidity": by_year(state, liquidity_ratios)}

def solvency(state):             # 17
    return {"solvency": by_year(state, solvency_ratios)}

def growth(state):               # 18
    periods = state["financial_data"]["periods"]
    result = {}
    for field in ["revenue", "net_income"]:
        yoy = {str(new["fiscal_year"]): div(sub(new[field], old[field]), abs(old[field] or 0))
               for new, old in zip(periods, periods[1:])}
        first, last = periods[-1], periods[0]
        years = last["fiscal_year"] - first["fiscal_year"]
        cagr = None
        if years > 0 and (first[field] or 0) > 0 and (last[field] or 0) > 0:
            cagr = round((last[field] / first[field]) ** (1 / years) - 1, 4)
        result[field] = {"yoy": yoy, "cagr": cagr}
    return {"growth": result}

def cash_flow(state):            # 19
    return {"cash_flow": by_year(state, cash_ratios)}

def valuation(state):            # 20
    p = state["financial_data"]["periods"][0]
    info = yf.Ticker(state["ticker"]).info
    if info.get("financialCurrency") != info.get("currency"):
        return {"valuation": {"note": "Price and statements use different currencies"}}
    cap = info.get("marketCap")
    ev = sub(add(cap, p["total_debt"]), p["cash"])
    ebitda = p["ebitda"] or info.get("ebitda")
    return {"valuation": {
        "pe": div(cap, p["net_income"]),
        "pb": div(cap, p["equity"]),
        "ev_ebitda": div(ev, ebitda),
        "fcf_yield": div(add(p["operating_cash_flow"], p["capex"]), cap)}}

def market_risk(state):          # 22
    ticker = state["ticker"]
    benchmark = "^NSEI" if ticker.endswith(".NS") else "^BSESN" if ticker.endswith(".BO") else "^GSPC"
    stock = pd.Series(state["market_data"].get("close", {}), dtype=float)
    index = yf.Ticker(benchmark).history(period=f"{state['years']}y")["Close"]
    index.index = index.index.strftime("%Y-%m-%d")

    df = pd.concat([stock, index], axis=1, keys=["stock", "index"]).dropna().sort_index()
    if len(df) < 30:
        return {"market_risk": {"note": "Not enough price data"}}
    r = df.pct_change().dropna()
    return {"market_risk": {
        "benchmark": benchmark,
        "volatility": float(r["stock"].std() * 252 ** 0.5),
        "beta": float(r["stock"].cov(r["index"]) / r["index"].var()),
        "max_drawdown": float((df["stock"] / df["stock"].cummax() - 1).min())}}