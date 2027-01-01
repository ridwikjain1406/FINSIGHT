import os
from pathlib import Path
import requests
from bs4 import BeautifulSoup
from dotenv import load_dotenv
from langchain_groq import ChatGroq
from langchain_huggingface import HuggingFaceEmbeddings
from langchain_community.vectorstores import FAISS
from langchain_community.document_loaders import PyPDFLoader
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_core.documents import Document

load_dotenv()

llm = ChatGroq(model="openai/gpt-oss-120b", temperature=0)
embeddings = HuggingFaceEmbeddings(model_name="BAAI/bge-small-en-v1.5")
splitter = RecursiveCharacterTextSplitter(chunk_size=1000, chunk_overlap=200)

HEADERS = {"User-Agent": os.getenv("SEC_USER_AGENT")}
QUERIES = [
    "risk factors: export controls and government regulation",
    "risk factors: competition and customer concentration",
    "risk factors: supply chain and manufacturing dependence",
    "revenue growth drivers and demand",
]


def fetch(url):
    r = requests.get(url, headers=HEADERS, timeout=60)
    r.raise_for_status()
    return r


def download_filing(ticker):
    """Download the latest 10-K or 20-F from SEC, only once."""
    companies = fetch("https://www.sec.gov/files/company_tickers.json").json()
    cik = next((c["cik_str"] for c in companies.values()
                if c["ticker"] == ticker), None)
    if cik is None:
        return

    data = fetch(f"https://data.sec.gov/submissions/CIK{cik:010d}.json").json()
    recent = data["filings"]["recent"]
    for form, number, doc in zip(recent["form"], recent["accessionNumber"],
                                 recent["primaryDocument"]):
        if form in ("10-K", "20-F"):
            path = Path("filings", ticker, f"{number}.htm")
            if not path.exists():
                url = (f"https://www.sec.gov/Archives/edgar/data/{cik}/"
                       f"{number.replace('-', '')}/{doc}")
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(fetch(url).content)
            return


def load_filings(ticker):
    docs, files = [], []
    for path in Path("filings", ticker).glob("*"):
        if path.suffix == ".pdf":
            docs += PyPDFLoader(str(path)).load()
        elif path.suffix == ".htm":
            soup = BeautifulSoup(path.read_bytes(), "html.parser")
            for tag in soup.find_all("ix:header"):     # hidden data tags
                tag.decompose()
            docs.append(Document(page_content=soup.get_text(" ", strip=True),
                                 metadata={"source": str(path)}))
        else:
            continue
        files.append(str(path))
    return docs, files


def ask_rag(docs, question):
    chunks = splitter.split_documents(docs)
    if not chunks:
        return "No filings found."

    store = FAISS.from_documents(chunks, embeddings)

    found = {}
    for q in QUERIES:                       # search each topic separately
        for d in store.similarity_search(q, k=3):
            found[d.page_content] = d       # removes duplicates

    context = "\n\n".join(
        f"[Source: {d.metadata['source']}]\n{d.page_content}"
        for d in found.values())

    prompt = f"""Answer using only this context.
After each claim, give the source file.

Context:
{context}

Question: {question}"""
    return llm.invoke(prompt).content


def filings_rag(company, ticker):
    download_filing(ticker)
    docs, files = load_filings(ticker)
    answer = ask_rag(docs, f"What are the key business risks and growth drivers of {company}?")
    return answer, files