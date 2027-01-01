const $ = (selector) => document.querySelector(selector);

// Progress shown to the user, and the graph nodes that belong to each step
const STEPS = [
  ["Understanding your question", ["query_parser"]],
  ["Choosing competitors", ["suggest_peers", "confirm_peers"]],
  ["Collecting financials, news and filings",
    ["Company_profile", "Financial_data", "News_retrieval", "Filings", "data_validator"]],
  ["Calculating ratios",
    ["profitability_node", "liquidity_node", "solvency_node", "growth_node",
      "cash_flow_node", "valuation_node", "peer_node", "market_risk_node"]],
  ["Studying sentiment, events and anomalies",
    ["sentiment_node", "anomaly_node", "event_node", "evidence_builder"]],
  ["Bull and bear debate", ["Bull_thesis", "Bear_thesis", "judge_node"]],
  ["Writing the report", ["thesis_node", "report_node", "save_node"]],
];

let run = null;          // the research on screen now: {query, threadId, done, steps}
let busy = false;        // true while the graph is working
let selected = "live";   // "live" or the id of a saved research

// ---------- small helpers ----------

// create an element: el("p", "card", "Hello")
function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined && text !== null) node.textContent = text;
  return node;
}

// turn Markdown into safe HTML
function markdown(text) {
  const box = el("div", "prose");
  if (window.marked && window.DOMPurify) {
    box.innerHTML = DOMPurify.sanitize(marked.parse(text || "Not available."));
  } else {
    box.textContent = text;
    box.style.whiteSpace = "pre-wrap";
  }
  box.querySelectorAll("a").forEach((a) => { a.target = "_blank"; a.rel = "noopener"; });
  return box;
}

function link(url, text) {
  if (!/^https?:\/\//.test(url)) return el("span", "", text);
  const a = el("a", "", text);
  a.href = url;
  a.target = "_blank";
  a.rel = "noopener";
  return a;
}

const PERCENT = ["gross_margin", "operating_margin", "net_margin", "roe", "roa", "fcf_margin",
  "fcf_yield", "volatility", "max_drawdown"];

function format(name, value) {
  if (value === null || value === undefined) return "-";
  if (typeof value !== "number") return String(value);
  if (PERCENT.includes(name)) return (value * 100).toFixed(1) + "%";
  if (name === "fiscal_year") return String(value);
  if (Math.abs(value) >= 1e6) return short(value);
  return value.toFixed(2);
}

function label(name) {
  const special = { roe: "Return on equity", roa: "Return on assets", pe: "Price to earnings",
    pb: "Price to book", ev_ebitda: "EV to EBITDA", fcf_margin: "Free cash flow margin",
    fcf_yield: "Free cash flow yield" };
  const words = name.replaceAll("_", " ");
  return special[name] || words[0].toUpperCase() + words.slice(1);
}

function scrollDown() {
  if (selected === "live") $("#scroll").scrollTop = $("#scroll").scrollHeight;
}

// ---------- building the report ----------

// data looks like {"2026": {"roe": 0.76}, "2025": {...}}
function table(title, data) {
  const card = el("div", "card");
  card.append(el("h3", "", title));
  const columns = Object.keys(data || {}).sort();
  if (!columns.length) {
    card.append(el("p", "neutral", "No data available."));
    return card;
  }
  const rows = [...new Set(columns.flatMap((c) => Object.keys(data[c])))];
  const grid = el("table");
  const head = grid.insertRow();
  ["Metric", ...columns].forEach((text) => head.append(el("th", "", text)));
  rows.forEach((name) => {
    const row = grid.insertRow();
    row.insertCell().textContent = label(name);
    columns.forEach((c) => (row.insertCell().textContent = format(name, data[c][name])));
  });
  const box = el("div", "table-scroll");
  box.append(grid);
  card.append(box);
  return card;
}

function chartCard(title, svg) {
  const card = el("div", "card");
  card.append(el("h3", "", title));
  const body = el("div");
  body.innerHTML = svg || "<p class='neutral'>No data available.</p>";
  card.append(body);
  return card;
}

function textCard(title, text, className = "") {
  const card = el("div", "card " + className);
  card.append(el("h3", "", title), markdown(text));
  return card;
}

function overviewTab(d) {
  return [chartCard("Share price", priceChart(d.prices || [])),
    textCard("Research thesis", d.research_thesis)];
}

function financialsTab(d) {
  const single = (title, values) => table(title, values ? { Value: values } : null);
  return [
    chartCard("Revenue and net profit", revenueChart(d.financial_data?.periods || [])),
    table("Profitability", d.profitability),
    table("Liquidity", d.liquidity),
    table("Solvency", d.solvency),
    table("Cash flow", d.cash_flow),
    single("Valuation", d.valuation),
    single("Market risk", d.market_risk),
  ];
}

function newsTab(d) {
  const parts = [];

  const mood = d.sentiment || {};
  const moodCard = el("div", "card");
  moodCard.append(el("h3", "", "News sentiment"), el("p", "tag " + mood.label, mood.label || "no news"));
  const moodList = el("ul", "list");
  (mood.articles || []).forEach((a) => {
    const item = el("li");
    item.append(el("span", "tag " + a.sentiment, a.sentiment), el("div", "", a.title),
      el("small", "neutral", a.reason));
    moodList.append(item);
  });
  moodCard.append(moodList);

  const eventCard = el("div", "card");
  eventCard.append(el("h3", "", "Major events and the share price"));
  const eventList = el("ul", "list");
  (d.event_impact?.events || []).forEach((e) => {
    const item = el("li");
    const move = e.price_move === null ? "not available" : format("volatility", e.price_move);
    item.append(el("span", "tag " + e.impact, e.impact), el("div", "", e.event),
      el("small", "neutral", `Price move after the article: ${move}. `), link(e.url, "Read article"));
    eventList.append(item);
  });
  eventCard.append(eventList);
  parts.push(eventCard, moodCard);

  const odd = el("div", "card");
  odd.append(el("h3", "", "Anomalies"));
  const oddList = el("ul", "list");
  (d.anomalies?.length ? d.anomalies : ["None found."]).forEach((a) => oddList.append(el("li", "", a)));
  odd.append(oddList);
  parts.push(odd);
  return parts;
}

function debateTab(d) {
  const sides = el("div", "debate");
  sides.append(textCard("Bull case", d.bull_thesis), textCard("Bear case", d.bear_thesis));
  return [sides, textCard("Judge's verdict", d.judge_verdict, "verdict")];
}

function sourcesTab(d) {
  const card = el("div", "card");
  card.append(el("h3", "", "Sources"));
  const list = el("ul", "list");
  [...new Set(d.sources || [])].forEach((source) => {
    const item = el("li");
    const article = (d.news_articles || []).find((a) => a.url === source);
    item.append(link(source, article ? article.title : source));
    list.append(item);
  });
  card.append(list);
  if (d.warnings?.length) card.append(el("p", "neutral", "Data gaps: " + d.warnings.join("; ")));
  return [card];
}

function buildReport(d) {
  const report = el("section");

  const head = el("div", "report-head");
  const name = el("div");
  const profile = d.company_profile || {};
  name.append(el("h2", "", profile.name || d.company || "Research"),
    el("p", "", [d.ticker, profile.sector, profile.industry].filter(Boolean).join(", ")));
  const downloads = el("div", "downloads");
  (d.files || []).forEach((file) => {
    const a = el("a", "", file.split(".").pop().toUpperCase());
    a.href = file;
    a.download = "";
    downloads.append(a);
  });
  head.append(name, downloads);
  report.append(head);

  // old saved research (or a failed one) has only the report text
  if (!d.research_thesis) {
    const card = el("div", "card");
    card.append(markdown(d.report));
    report.append(card);
    return report;
  }

  // headline numbers
  const latest = d.financial_data?.periods?.[0] || {};
  const year = latest.fiscal_year;
  const stats = el("div", "stats");
  [
    ["Market value", profile.market_cap ? `${profile.currency} ${short(profile.market_cap)}` : "-"],
    [`Revenue, FY${year}`, short(latest.revenue)],
    ["Net margin", format("net_margin", d.profitability?.[year]?.net_margin)],
    ["Revenue growth per year", format("net_margin", d.growth?.revenue?.cagr)],
    ["Price to earnings", format("pe", d.valuation?.pe)],
  ].forEach(([title, value]) => {
    const box = el("div");
    box.append(el("small", "", title), el("b", "", value));
    stats.append(box);
  });
  report.append(stats);

  // tabs
  const tabs = el("div", "tabs");
  tabs.setAttribute("role", "tablist");
  const panel = el("div");
  const pages = {
    "Overview": overviewTab,
    "Financials": financialsTab,
    "Peers": (data) => [table("Latest year of each company", data.peer_comparison)],
    "News": newsTab,
    "Bull vs bear": debateTab,
    "Sources": sourcesTab,
  };
  Object.entries(pages).forEach(([title, page], index) => {
    const button = el("button", "", title);
    button.type = "button";
    button.setAttribute("role", "tab");
    button.setAttribute("aria-selected", index === 0);
    button.onclick = () => {
      tabs.querySelectorAll("button").forEach((b) => b.setAttribute("aria-selected", b === button));
      panel.replaceChildren(...page(d));
    };
    tabs.append(button);
  });
  panel.replaceChildren(...overviewTab(d));
  report.append(tabs, panel);
  return report;
}

// ---------- live research ----------

function setBusy(value) {
  busy = value;
  $("#send").disabled = value;
  $("#new-research").disabled = value;
}

function drawSteps() {
  run.stepList.replaceChildren();
  let activeFound = false;
  STEPS.forEach(([title, nodes]) => {
    const done = run.finished || nodes.every((n) => run.done.has(n));
    const active = !done && !activeFound && busy;
    if (!done) activeFound = true;
    run.stepList.append(el("li", done ? "done" : active ? "active" : "", title));
  });
}

function showError(message) {
  const card = el("div", "card error");
  card.append(el("h3", "", "The research stopped"), el("p", "", message),
    el("p", "neutral", "Check the terminal and your API keys, then try again."));
  $("#thread").append(card);
}

function askCompetitors(peers) {
  const card = el("div", "card");
  card.append(el("h3", "", "Compare with these companies?"));
  const chips = el("div", "chips");
  peers.forEach((p) => chips.append(el("span", "", p)));
  if (!peers.length) chips.append(el("p", "neutral", "No competitors found. Type names below, or continue without any."));

  const accept = el("button", "button", peers.length ? "Use these companies" : "Continue without competitors");
  const row = el("div", "row");
  const input = el("input");
  input.placeholder = "Or type other names, separated by commas";
  input.setAttribute("aria-label", "Other competitor names");
  const lookup = el("button", "button plain", "Look up");

  const answer = (text) => {
    card.remove();
    stream("/api/resume", { thread_id: run.threadId, answer: text });
  };
  accept.onclick = () => answer("yes");
  lookup.onclick = () => (input.value.trim() ? answer(input.value.trim()) : input.focus());
  input.onkeydown = (event) => { if (event.key === "Enter") lookup.onclick(); };

  row.append(input, lookup);
  card.append(chips, accept, row);
  $("#thread").append(card);
  scrollDown();
}

// handle one message from the server
function handle(event) {
  if (event.type === "start") run.threadId = event.thread_id;
  if (event.type === "node") run.done.add(event.node);
  if (event.type === "confirm") {
    setBusy(false);
    askCompetitors(event.peers);
  }
  if (event.type === "error") {
    setBusy(false);
    showError(event.message);
  }
  if (event.type === "done") {
    setBusy(false);
    run.finished = Boolean(event.result.research_thesis);
    const report = buildReport(event.result);
    $("#thread").append(report);
    if (event.result.id) run.id = event.result.id;
    if (selected === "live") report.scrollIntoView();
    loadHistory();
  }
  drawSteps();
}

// read the server's answer line by line, as it arrives
async function stream(url, body) {
  setBusy(true);
  drawSteps();
  let ended = false;
  try {
    const response = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    if (!response.ok) throw new Error((await response.json()).detail);

    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let text = "";
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      text += decoder.decode(value, { stream: true });
      const lines = text.split("\n");
      text = lines.pop();                    // keep the unfinished line
      for (const line of lines) {
        const event = JSON.parse(line);
        if (["confirm", "done", "error"].includes(event.type)) ended = true;
        handle(event);
      }
    }
    if (!ended) throw new Error("The connection closed before the research finished.");
  } catch (error) {
    setBusy(false);
    showError(error.message);
    drawSteps();
  }
}

function startResearch(query) {
  run = { query, done: new Set(), stepList: el("ol", "steps") };
  const progress = el("div", "card");
  progress.append(run.stepList);
  $("#welcome").hidden = true;
  $("#thread").replaceChildren(el("div", "question", query), progress);
  showLive();
  stream("/api/start", { query });
  loadHistory();
}

// ---------- sidebar ----------

function showLive() {
  selected = "live";
  $("#live").hidden = false;
  $("#saved").hidden = true;
  $("#composer").hidden = false;
  markSelected();
}

async function openSaved(id) {
  document.body.classList.remove("menu-open");
  try {
    const response = await fetch(`/api/history/${id}`);
    if (!response.ok) throw new Error();
    const data = await response.json();
    selected = id;
    $("#saved").replaceChildren(el("div", "question", data.query), buildReport(data));
  } catch {
    selected = id;
    $("#saved").replaceChildren(el("div", "card error", "Could not open this research."));
  }
  $("#live").hidden = true;
  $("#saved").hidden = false;
  $("#composer").hidden = true;
  $("#scroll").scrollTop = 0;
  markSelected();
}

function markSelected() {
  document.querySelectorAll("#history button").forEach((b) =>
    b.classList.toggle("active", b.dataset.id === String(selected)));
}

function historyButton(id, title, subtitle, onClick) {
  const button = el("button");
  button.dataset.id = id;
  button.append(el("b", "", title), el("small", "", subtitle));
  button.onclick = onClick;
  return button;
}

async function loadHistory() {
  let rows = [];
  try {
    rows = await (await fetch("/api/history")).json();
  } catch { /* the server is not reachable */ }

  const nav = $("#history");
  nav.replaceChildren();

  // the current research, until it is saved
  if (run && !run.id) {
    nav.append(el("h2", "", "Current"));
    const item = historyButton("live", run.query, "Open conversation", () => {
      showLive();
      document.body.classList.remove("menu-open");
    });
    item.className = "running";
    nav.append(item);
  }

  let group = "";
  const today = new Date().toDateString();
  rows.forEach((row) => {
    const date = new Date(row.created_at);
    const day = date.toDateString() === today ? "Today"
      : date.toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });
    if (day !== group) {
      group = day;
      nav.append(el("h2", "", day));
    }
    nav.append(historyButton(row.id, row.company || row.ticker, row.query, () => openSaved(row.id)));
  });
  if (!rows.length && !run) nav.append(el("h2", "", "Your past research will appear here."));
  markSelected();
}

// ---------- events ----------

$("#composer").onsubmit = (event) => {
  event.preventDefault();
  const query = $("#query").value.trim();
  if (!query || busy) return;
  $("#query").value = "";
  startResearch(query);
};

$("#query").onkeydown = (event) => {
  if (event.key === "Enter" && !event.shiftKey) {
    event.preventDefault();
    $("#composer").requestSubmit();
  }
};

$("#examples").onclick = (event) => {
  if (event.target.tagName !== "BUTTON") return;
  $("#query").value = event.target.textContent;
  $("#query").focus();
};

$("#new-research").onclick = () => {
  run = null;
  $("#thread").replaceChildren();
  $("#welcome").hidden = false;
  document.body.classList.remove("menu-open");
  showLive();
  loadHistory();
  $("#query").focus();
};

$("#menu").onclick = () => document.body.classList.add("menu-open");
$("#shade").onclick = () => document.body.classList.remove("menu-open");

loadHistory();
