from dotenv import load_dotenv
from tavily import TavilyClient
from langchain_groq import ChatGroq
from langchain_huggingface import HuggingFaceEmbeddings
from langchain_community.vectorstores import FAISS
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_core.documents import Document

load_dotenv()

llm = ChatGroq(model="openai/gpt-oss-120b", temperature=0)
embeddings = HuggingFaceEmbeddings(model_name="BAAI/bge-small-en-v1.5")
splitter = RecursiveCharacterTextSplitter(chunk_size=1000, chunk_overlap=200)

BAD_URLS = ["headtopics.com", "/topic/", "latest-news", "stockinvest.us/news"]


def ask_rag(docs, question):
    chunks = splitter.split_documents(docs)
    if not chunks:
        return "No news found."

    store = FAISS.from_documents(chunks, embeddings)
    results = store.similarity_search(question, k=6)
    context = "\n\n".join(
        f"[Source: {d.metadata['source']} | Date: {d.metadata['date']}]\n{d.page_content}"
        for d in results)

    prompt = f"""Answer using only this context.
If reports conflict, follow the newest one and mention what changed.
Do not treat a headline in a list of links as a confirmed fact.
After each claim, give the source URL.

Context:
{context}

Question: {question}"""
    return llm.invoke(prompt).content


def news_rag(company):
    results = TavilyClient().search(
        f"{company} stock latest news",
        topic="news",
        max_results=10,
        include_raw_content=True,
        exclude_domains=["facebook.com", "everydev.ai"],
    )["results"]

    # skip listing pages
    results = [r for r in results if not any(b in r["url"] for b in BAD_URLS)]

    docs = [Document(page_content=r.get("raw_content") or r["content"],
                     metadata={"source": r["url"],
                               "date": r.get("published_date", "unknown")})
            for r in results]

    answer = ask_rag(docs, f"What are the major recent events and risks for {company}?")
    articles = [{"title": r["title"], "url": r["url"],
                 "date": r.get("published_date"),
                 "snippet": r["content"][:500]} for r in results]
    return answer, articles