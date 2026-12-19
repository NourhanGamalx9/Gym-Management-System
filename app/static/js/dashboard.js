/* Draws the dashboard charts. The numbers come from the database: the server
   puts them in <script id="dashboard-data"> as JSON and we only display them. */
(function () {
  "use strict";

  var dataElement = document.getElementById("dashboard-data");
  if (!dataElement || typeof Chart === "undefined") { return; }

  var data = JSON.parse(dataElement.textContent);
  var currency = data.currency;
  var COLORS = { orange: "#ea580c", slate: "#334155", green: "#16a34a", red: "#dc2626", grey: "#94a3b8" };

  Chart.defaults.font.family = getComputedStyle(document.body).fontFamily;
  Chart.defaults.color = "#475569";

  function formatNumber(value) { return Number(value).toLocaleString("en-US"); }

  // Show the chart, or a "no data" message when every value is zero.
  function draw(canvasId, chartData, buildConfig) {
    var canvas = document.getElementById(canvasId);
    if (!canvas) { return; }
    var total = chartData.values.reduce(function (sum, v) { return sum + v; }, 0);
    if (total === 0) {
      canvas.closest(".card-body").querySelector(".chart-box").classList.add("d-none");
      canvas.closest(".card-body").querySelector(".chart-empty").classList.remove("d-none");
      return;
    }
    new Chart(canvas, buildConfig(chartData));
  }

  // Monthly revenue (bar chart)
  draw("revenueChart", data.charts.revenue, function (c) {
    return {
      type: "bar",
      data: { labels: c.labels, datasets: [{ label: "Revenue", data: c.values, backgroundColor: COLORS.orange, borderRadius: 4 }] },
      options: {
        responsive: true, maintainAspectRatio: false,
        plugins: {
          legend: { display: false },
          tooltip: { callbacks: { label: function (ctx) { return currency + " " + formatNumber(ctx.parsed.y); } } }
        },
        scales: { y: { beginAtZero: true, ticks: { callback: formatNumber } }, x: { grid: { display: false } } }
      }
    };
  });

  // Member status (doughnut)
  draw("statusChart", data.charts.status, function (c) {
    return {
      type: "doughnut",
      data: { labels: c.labels, datasets: [{ data: c.values, backgroundColor: [COLORS.green, COLORS.red, COLORS.grey], borderWidth: 2 }] },
      options: { responsive: true, maintainAspectRatio: false, cutout: "62%", plugins: { legend: { position: "bottom" } } }
    };
  });

  // Active subscriptions per plan (horizontal bar)
  draw("planChart", data.charts.plans, function (c) {
    return {
      type: "bar",
      data: { labels: c.labels, datasets: [{ label: "Active subscriptions", data: c.values, backgroundColor: COLORS.slate, borderRadius: 4 }] },
      options: {
        indexAxis: "y", responsive: true, maintainAspectRatio: false,
        plugins: { legend: { display: false } },
        scales: { x: { beginAtZero: true, ticks: { precision: 0 } }, y: { grid: { display: false } } }
      }
    };
  });
})();
