/* Draws the charts of the report pages. The numbers come from the database: the server
   puts them in <script id="report-data"> as JSON; every <canvas data-chart="name"> shows
   the chart called "name". */
(function () {
  "use strict";

  var dataElement = document.getElementById("report-data");
  if (!dataElement || typeof Chart === "undefined") { return; }
  var data = JSON.parse(dataElement.textContent);
  var PALETTE = ["#ea580c", "#334155", "#0d9488", "#2563eb", "#9333ea", "#ca8a04", "#db2777"];

  Chart.defaults.font.family = getComputedStyle(document.body).fontFamily;
  Chart.defaults.color = "#475569";

  function format(value) { return Number(value).toLocaleString("en-US"); }

  function build(spec) {
    var money = !!spec.money;
    var common = { responsive: true, maintainAspectRatio: false };
    var tooltipLabel = function (ctx) {
      var value = ctx.parsed.y !== undefined && spec.type !== "hbar" ? ctx.parsed.y : (ctx.parsed.x !== undefined ? ctx.parsed.x : ctx.parsed);
      return (money ? data.currency + " " : "") + format(value);
    };

    if (spec.type === "doughnut") {
      return {
        type: "doughnut",
        data: { labels: spec.labels, datasets: [{ data: spec.values, backgroundColor: spec.colors || PALETTE, borderWidth: 2 }] },
        options: Object.assign({}, common, { cutout: "62%", plugins: { legend: { position: "bottom" },
          tooltip: { callbacks: { label: function (ctx) { return ctx.label + ": " + (money ? data.currency + " " : "") + format(ctx.parsed); } } } } })
      };
    }
    var horizontal = spec.type === "hbar";
    var valueAxis = { beginAtZero: true, ticks: money ? { callback: format } : { precision: 0 } };
    var labelAxis = { grid: { display: false } };
    return {
      type: "bar",
      data: { labels: spec.labels, datasets: [{ label: spec.label || "", data: spec.values, borderRadius: 4,
                                                backgroundColor: horizontal ? "#334155" : "#ea580c" }] },
      options: Object.assign({}, common, {
        indexAxis: horizontal ? "y" : "x",
        plugins: { legend: { display: false }, tooltip: { callbacks: { label: tooltipLabel } } },
        scales: horizontal ? { x: valueAxis, y: labelAxis } : { y: valueAxis, x: labelAxis }
      })
    };
  }

  document.querySelectorAll("canvas[data-chart]").forEach(function (canvas) {
    var spec = data.charts[canvas.getAttribute("data-chart")];
    if (!spec) { return; }
    var total = spec.values.reduce(function (sum, v) { return sum + v; }, 0);
    var body = canvas.closest(".card-body");
    if (total === 0) {   // nothing to draw: show the "no data" message instead
      body.querySelector(".chart-box").classList.add("d-none");
      body.querySelector(".chart-empty").classList.remove("d-none");
      return;
    }
    new Chart(canvas, build(spec));
  });
})();
