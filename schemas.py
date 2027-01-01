import operator
from datetime import date
from typing import Annotated, Literal, Optional, TypedDict

from pydantic import BaseModel, Field

class CompanyProfile(BaseModel):
    ticker: str
    name: str
    sector: Optional[str] = None
    industry: Optional[str] = None
    market_cap: Optional[float] = None
    currency: str = "USD"
    description: Optional[str] = None
    
class FinancialPeriod(BaseModel):
    fiscal_year: int
    revenue: Optional[float] = None
    gross_profit: Optional[float] = None
    operating_income: Optional[float] = None
    net_income: Optional[float] = None
    ebitda: Optional[float] = None
    total_assets: Optional[float] = None
    current_assets: Optional[float] = None
    inventory: Optional[float] = None
    cash: Optional[float] = None
    current_liabilities: Optional[float] = None
    total_debt: Optional[float] = None
    equity: Optional[float] = None
    interest_expense: Optional[float] = None
    operating_cash_flow: Optional[float] = None
    capex: Optional[float] = None    