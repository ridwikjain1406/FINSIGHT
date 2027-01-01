// Small charts drawn with SVG, so no chart library is needed.

// 1234567890 -> "1.2B"
function short(number) {
  if (number === null || number === undefined) return "-";
  return new Intl.NumberFormat("en", { notation: "compact", maximumFractionDigits: 1 }).format(number);
}

// Line chart of the share price. prices = [["2026-01-02", 188.1], ...]
function priceChart(prices) {
  const points = prices.filter((p) => p[1] !== null);
  if (points.length < 2) return "";

  const values = points.map((p) => p[1]);
  const low = Math.min(...values);
  const high = Math.max(...values);
  const x = (i) => 56 + (i / (points.length - 1)) * 734;
  const y = (v) => 210 - ((v - low) / (high - low || 1)) * 190;

  const line = points.map((p, i) => `${x(i)},${y(p[1])}`).join(" ");
  const grid = [low, (low + high) / 2, high]
    .map((v) => `<line class="grid" x1="56" x2="790" y1="${y(v)}" y2="${y(v)}"/>
                 <text x="48" y="${y(v) + 4}" text-anchor="end">${short(v)}</text>`)
    .join("");

  return `<svg class="chart" viewBox="0 0 800 240" role="img" aria-label="Share price over time">
    ${grid}
    <polygon class="area" points="56,210 ${line} 790,210"/>
    <polyline class="price" points="${line}"/>
    <text x="56" y="232">${points[0][0]}</text>
    <text x="790" y="232" text-anchor="end">${points[points.length - 1][0]}</text>
  </svg>`;
}

// Bars for revenue and net profit of each year
function revenueChart(periods) {
  const years = [...periods].reverse(); // oldest first
  const values = years.flatMap((p) => [p.revenue || 0, p.net_income || 0]);
  const top = Math.max(...values, 0);
  const bottom = Math.min(...values, 0);
  if (top === bottom) return "";

  const y = (v) => 20 + ((top - v) / (top - bottom)) * 180;
  const width = 800 / years.length;

  const bar = (value, x, type) =>
    value === null
      ? ""
      : `<rect class="${type}" x="${x}" width="${width * 0.28}" y="${Math.min(y(value), y(0))}"
           height="${Math.abs(y(value) - y(0))}" rx="2"><title>${short(value)}</title></rect>
         <text x="${x + width * 0.14}" y="${Math.min(y(value), y(0)) - 5}" text-anchor="middle">${short(value)}</text>`;

  const bars = years
    .map((p, i) => {
      const left = i * width + width * 0.2;
      return (
        bar(p.revenue, left, "revenue") +
        bar(p.net_income, left + width * 0.32, p.net_income < 0 ? "loss" : "profit") +
        `<text x="${i * width + width / 2}" y="232" text-anchor="middle">${p.fiscal_year}</text>`
      );
    })
    .join("");

  return `<div class="legend">
      <span><i style="background:var(--accent)"></i>Revenue</span>
      <span><i style="background:var(--bull)"></i>Net profit</span>
    </div>
    <svg class="chart" viewBox="0 0 800 240" role="img" aria-label="Revenue and net profit by year">
      <line class="grid" x1="0" x2="800" y1="${y(0)}" y2="${y(0)}"/>${bars}
    </svg>`;
}
