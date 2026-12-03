// Draws the page from window.SITE_DATA (aggregates only). No network, no libraries.
(() => {
  "use strict";

  const data = window.SITE_DATA;
  const $ = (selector) => document.querySelector(selector);
  const $$ = (selector) => [...document.querySelectorAll(selector)];
  if (!data) {
    $("#load-error").hidden = false;
    return;
  }

  const BUYER = "known_destination";
  const ORIGIN = "player_and_origin";
  const VARIANT_NAMES = { [BUYER]: "Buyer known", [ORIGIN]: "Player and selling club only" };
  const FAMILY_NAMES = {
    historical_median: "Overall historical median",
    conditioned_median: "Median by age, position, country",
    ridge: "Ridge regression",
    hist_gradient_boosting: "Gradient boosting",
  };
  const FEATURE_NAMES = {
    dest_prior_median_log_fee: "Buying club's earlier median fee",
    origin_prior_median_log_fee: "Selling club's earlier median fee",
    age: "Age at 31 May",
    national_caps: "Senior national caps",
    dest_country: "Buying club's country",
    origin_country: "Selling club's country",
    latest_spell_apps: "Appearances in the latest spell",
    latest_spell_goals: "Goals in the latest spell",
    career_apps: "Career appearances",
    career_goals: "Career goals",
    goals_per_app: "Goals per appearance",
    dest_big5: "Buyer in a big-five country",
    origin_big5: "Seller in a big-five country",
    dest_prior_paid_per_window: "Buyer's earlier paid deals per window",
    origin_prior_paid_per_window: "Seller's earlier paid deals per window",
    window_year: "Window year",
    parent_clubs: "Number of parent clubs",
    position_group: "Position",
    years_since_debut: "Years since senior debut",
    senior_spells: "Number of senior spells",
  };
  const GROUP_NAMES = {
    "destination country": "Buying club's country",
    "origin country": "Selling club's country",
    "destination big five": "Buyer in a big-five country",
    "origin big five": "Seller in a big-five country",
    position: "Position",
    "age band": "Age",
    season: "Summer window",
    "player seen in fitting data": "Player already in the fitting data",
    "model-expectation tercile": "Size of the model expectation",
    "article links destination": "Pre-window article already links the buyer",
  };
  const GROUP_ORDER = {
    "age band": ["<22", "22–25", "26–29", "30+"],
    "model-expectation tercile": ["low", "middle", "high"],
  };
  const POSITIONS = { GK: "Goalkeeper", DF: "Defender", MF: "Midfielder", FW: "Forward" };

  let variant = data.meta.primary_variant;
  let showAllInputs = false;

  // -------------------------------------------------------------- helpers

  function el(tag, attributes = {}, ...children) {
    const node = document.createElement(tag);
    for (const [name, value] of Object.entries(attributes)) {
      if (name === "style") Object.assign(node.style, value);
      else if (value !== null && value !== undefined) node.setAttribute(name, value);
    }
    node.append(...children.filter((child) => child !== null && child !== undefined));
    return node;
  }

  const decimals = (value, places = 2) => value.toFixed(places);
  const signed = (value) => (value >= 0 ? "+" : "−") + Math.abs(value).toFixed(2);
  const percent = (value, places = 0) => `${(value * 100).toFixed(places)}%`;
  const count = (value) => value.toLocaleString("en-GB");
  // null means disclosure control removed the number.
  const shown = (value, format = count) => (value === null ? "withheld" : format(value));
  const millions = (euros) => {
    const m = euros / 1e6;
    if (m < 1) return `€${m.toFixed(2)}m`;
    return `€${m < 10 ? m.toFixed(1) : Math.round(m)}m`;
  };
  const at = (value, max) => `${Math.max(0, Math.min(100, (value / max) * 100))}%`;

  const track = (...marks) => el("div", { class: "track", "aria-hidden": "true" }, ...marks);

  const bar = (value, max, tone = "") =>
    el("div", { class: `bar ${tone}`, style: { left: "0", width: at(value, max) } });

  const scale = (...labels) =>
    el("span", { class: "scale", "aria-hidden": "true" }, ...labels.map((t) => el("span", {}, t)));

  const legend = (...items) =>
    el("p", { class: "legend" },
      ...items.map(([key, text]) => el("span", {}, el("i", { class: `key ${key}`, "aria-hidden": "true" }), text)));

  /**
   * A table whose rows may include a drawn mark. Columns: {title, kind, scale}.
   * kind "head" is the row name, "num" a number, "plot" a mark.
   */
  function table(caption, columns, rows, rowClass = () => null) {
    // Explicit roles keep table semantics when narrow screens restyle rows as blocks.
    const head = el("tr", { role: "row" }, ...columns.map((c) =>
      el("th", { scope: "col", role: "columnheader", class: c.kind === "head" ? null : c.kind },
        c.title, c.scale ? scale(...c.scale) : null)));
    const body = rows.map((cells, index) =>
      el("tr", { role: "row", class: rowClass(index) }, ...cells.map((cell, i) => {
        const column = columns[i];
        if (column.kind === "head") return el("th", { scope: "row", role: "rowheader" }, cell);
        const label = column.kind === "num" ? column.title : null;
        return el("td", { role: "cell", class: column.kind, "data-label": label }, cell);
      })));
    return el("table", { class: "stack", role: "table" },
      el("caption", {}, caption),
      el("thead", { role: "rowgroup" }, head),
      el("tbody", { role: "rowgroup" }, ...body));
  }

  const show = (selector, ...nodes) => $(selector).replaceChildren(...nodes);

  // -------------------------------------------------------------- sections

  function fillValues() {
    for (const node of $$("[data-v]")) {
      const value = data.values[node.dataset.v];
      node.textContent = value === undefined ? "?" : value;
    }
  }

  function disclosure() {
    const split = $("#disclosure-by").value;
    const rows = data.disclosure[split];
    const name = $("#disclosure-by").selectedOptions[0].textContent;
    show("#disclosure-chart", table(
      `Share of non-free permanent deals with a published fee, by ${name.toLowerCase()}`,
      [
        { title: name, kind: "head" },
        { title: "Share with a fee", kind: "plot", scale: ["0%", "100%"] },
        { title: "Share", kind: "num" },
        { title: "Non-free deals", kind: "num" },
        { title: "With a fee", kind: "num" },
      ],
      rows.map((r) => [
        POSITIONS[r.value] || r.value,
        track(bar(r.share, 1)),
        percent(r.share, 1),
        count(r.non_free),
        count(r.disclosed),
      ])));
    $("#disclosure-note").textContent = split === "By player prominence quartile"
      ? "Prominence is the number of Wikipedia language editions today. It partly reflects later careers, so it describes who is in the sample, not why a fee was published. It is never a model input."
      : split === "By national list"
        ? "A national list is the Wikipedia page a deal was listed on."
        : "";
  }

  const METRICS = {
    log_mae: {
      title: "Log error", max: 1.6, format: decimals, ticks: ["0", "1.6"],
      note: "Lower is better. Lines are 95% intervals from resampling whole players.",
    },
    median_ae_eur: {
      title: "Median miss", max: 10e6, format: millions, ticks: ["€0", "€10m"],
      note: "Half of expectations missed the reported fee by less than this. Euro misses are dominated by expensive deals; the models were not chosen on this measure.",
    },
    median_ratio: {
      title: "Expected ÷ reported", max: 1.2, format: decimals, ticks: ["0", "1.2"],
      note: "The median of model expectation divided by reported fee. The vertical line marks 1; below it, the expectation is typically under the report.",
    },
  };

  function models() {
    const key = $("input[name=metric]:checked").value;
    const metric = METRICS[key];
    const marks = (m) => {
      const parts = [];
      if (key === "median_ratio") parts.push(el("div", { class: "reference", style: { left: at(1, metric.max) } }));
      for (const split of ["validation", "holdout"]) {
        if (key === "log_mae") {
          const [low, high] = m[split].ci;
          parts.push(el("div", { class: `span ${split}`, style: { left: at(low, metric.max), width: at(high - low, metric.max) } }));
        }
        parts.push(el("div", { class: `dot ${split}`, style: { left: at(m[split][key], metric.max) } }));
      }
      return track(...parts);
    };
    const text = (m, split) => {
      const value = metric.format(m[split][key]);
      if (key !== "log_mae") return value;
      const [low, high] = m[split].ci;
      return `${value} (${decimals(low)}–${decimals(high)})`;
    };
    const rows = data.models;
    const isPrimary = (m) => m.family === "hist_gradient_boosting" && m.variant === data.meta.primary_variant;
    const label = (m) => {
      if (m.family === "historical_median") return FAMILY_NAMES[m.family];
      const suffix = m.variant === BUYER ? "buyer known" : "without the buyer";
      return `${FAMILY_NAMES[m.family]}, ${suffix}${isPrimary(m) ? " (primary)" : ""}`;
    };
    show("#models-chart",
      legend(["blue round", "Validation, 2022"], ["", "Holdout, 2024 and 2025"]),
      table(
        `${metric.title} by model`,
        [
          { title: "Model", kind: "head" },
          { title: metric.title, kind: "plot", scale: metric.ticks },
          { title: "2022", kind: "num" },
          { title: "Holdout", kind: "num" },
        ],
        rows.map((m) => [label(m), marks(m), text(m, "validation"), text(m, "holdout")]),
        (i) => (isPrimary(rows[i]) ? "primary" : null)));
    $("#models-note").textContent = metric.note;
  }

  function ratioChart() {
    const bins = data.ratio_bins[variant];
    const max = Math.max(...bins.map((b) => b.n || 0));
    const few = "withheld";
    const half = bins.length / 2;
    show("#ratio-chart",
      legend(["", "Reported fee below model expectation"], ["blue", "Reported fee above model expectation"]),
      table(
        "Held-out deals by reported fee relative to model expectation",
        [
          { title: "Reported fee, relative to expectation", kind: "head" },
          { title: "Deals", kind: "plot", scale: ["0", String(max)] },
          { title: "Count", kind: "num" },
        ],
        bins.map((b, i) => [
          b.label,
          track(bar(b.n || 0, max, i < half ? "orange" : "")),
          b.n === null ? few : count(b.n),
        ])));
  }

  function outsideTable() {
    show("#outside-table", table(
      "Held-out reported fees inside and outside each interval",
      [
        { title: "Interval", kind: "head" },
        { title: "Inside", kind: "num" },
        { title: "Above model expectation", kind: "num" },
        { title: "Below model expectation", kind: "num" },
      ],
      data.outside[variant].map((r) => [r.interval, count(r.inside), shown(r.above), shown(r.below)])));
  }

  // The ruler: a hypothetical expectation, divided and multiplied by each factor.
  const STEPS = [1, 1.5, 2, 3, 4, 5, 6, 8, 10, 12, 15, 20, 25, 30, 40, 50, 60, 80, 100];
  const RULER = { low: 0.1, high: 1000 };
  const position = (m) =>
    (Math.log10(m / RULER.low) / Math.log10(RULER.high / RULER.low)) * 100;

  function ruler() {
    const expected = STEPS[Number($("#expectation").value)];
    const [first, second] = data.intervals[variant];
    const text = millions(expected * 1e6);
    $("#expectation-value").textContent = text;
    $("#expectation").setAttribute("aria-valuetext", text);
    const range = (interval, name) => {
      const left = position(expected / interval.fee_factor);
      const right = position(expected * interval.fee_factor);
      return el("div", { class: name, style: { left: `${left}%`, width: `${right - left}%` } });
    };
    show("#ruler-scale",
      el("div", { class: "axis" }),
      ...[0.1, 1, 10, 100, 1000].map((m) =>
        el("div", { class: "tick", style: { left: `${position(m)}%` } },
          el("span", {}, m < 1 ? `€${m}m` : m === 1000 ? "€1bn" : `€${m}m`))),
      range(second, "range90"),
      range(first, "range80"),
      el("div", { class: "centre", style: { left: `${position(expected)}%` } }));
    const bounds = (i) => `${millions((expected / i.fee_factor) * 1e6)} to ${millions(expected * i.fee_factor * 1e6)}`;
    show("#ruler-text",
      el("strong", {}, `80% interval: ${bounds(first)}.`),
      ` 90% interval: ${bounds(second)}. The scale is logarithmic: equal distances are equal ratios.`);
  }

  function coverageChart() {
    const intervals = data.intervals[variant];
    const grouped = data.coverage_by_group[variant];
    const find = (group, value, level) =>
      grouped.find((r) => r.group === group && r.value === value && r.level === level);
    const keys = [{ name: "All held-out deals", values: intervals.map((i) => i.coverage), n: Number(data.values.holdout_n) }];
    for (const group of ["season", "reported fee band"]) {
      const values = [...new Set(grouped.filter((r) => r.group === group).map((r) => r.value))];
      if (group === "reported fee band") {
        const order = data.meta.fee_bands;
        values.sort((a, b) => order.indexOf(a) - order.indexOf(b));
      }
      for (const value of values) {
        const rows = data.meta.levels.map((level) => find(group, value, level));
        keys.push({
          name: group === "season" ? `Summer ${value}` : `Reported ${value}`,
          values: rows.map((r) => r.coverage),
          n: rows[0].n,
        });
      }
    }
    show("#coverage-chart",
      legend(["blue round", "80% interval"], ["", "90% interval"], ["line", "Nominal 80% and 90%"]),
      table(
        "Share of reported fees inside each interval",
        [
          { title: "Deals", kind: "head" },
          { title: "Share inside", kind: "plot", scale: ["0%", "100%"] },
          { title: "Inside 80%", kind: "num" },
          { title: "Inside 90%", kind: "num" },
          { title: "n", kind: "num" },
        ],
        keys.map((k) => [
          k.name,
          track(
            ...data.meta.levels.map((level) => el("div", { class: "reference", style: { left: at(level, 1) } })),
            ...["level80", "level90"].map((tone, i) =>
              k.values[i] === null ? null : el("div", { class: `dot ${tone}`, style: { left: at(k.values[i], 1) } }))
              .filter(Boolean)),
          shown(k.values[0], percent),
          shown(k.values[1], percent),
          count(k.n),
        ])));
  }

  function bandsChart() {
    const order = data.meta.fee_bands;
    const rows = data.subgroups[variant]
      .filter((r) => r.group === "reported fee band")
      .sort((a, b) => order.indexOf(a.value) - order.indexOf(b.value));
    // Log scale centred on 1, from one eighth to eight times.
    const span = Math.log(8);
    const ratioMark = (ratio) => {
      const width = (Math.min(Math.abs(Math.log(ratio)), span) / span) * 50;
      return track(
        el("div", {
          class: `bar ${ratio > 1 ? "orange" : "leftward"}`,
          style: { left: `${ratio > 1 ? 50 : 50 - width}%`, width: `${width}%` },
        }),
        el("div", { class: "reference", style: { left: "50%" } }));
    };
    show("#bands-chart",
      legend(["", "Expectation typically higher than the report"], ["blue", "Expectation typically lower"]),
      table(
        "Median of model expectation divided by reported fee, by reported fee",
        [
          { title: "Reported fee", kind: "head" },
          { title: "Expected ÷ reported", kind: "plot", scale: ["×⅛", "×1", "×8"] },
          { title: "Median ratio", kind: "num" },
          { title: "Log error", kind: "num" },
          { title: "n", kind: "num" },
        ],
        rows.map((r) => [r.value, ratioMark(r.median_ratio), `×${decimals(r.median_ratio)}`, decimals(r.log_mae), count(r.n)])));
  }

  function groupValue(group, value) {
    if (value === "True") return "Yes";
    if (value === "False") return "No";
    if (group === "position") return POSITIONS[value] || value;
    if (group === "model-expectation tercile") return value.charAt(0).toUpperCase() + value.slice(1);
    return value;
  }

  function groupsChart() {
    const group = $("#group-by").value;
    const order = GROUP_ORDER[group] || [];
    const rows = data.subgroups[variant]
      .filter((r) => r.group === group)
      .sort((a, b) => order.indexOf(a.value) - order.indexOf(b.value));
    const max = 1.4;
    show("#groups-chart", table(
      `Holdout error: ${GROUP_NAMES[group].toLowerCase()}`,
      [
        { title: "Group", kind: "head" },
        { title: "Log error", kind: "plot", scale: ["0", String(max)] },
        { title: "Log error", kind: "num" },
        { title: "Mean log error, signed", kind: "num" },
        { title: "n", kind: "num" },
      ],
      rows.map((r) => [
        groupValue(group, r.value),
        track(bar(r.log_mae, max)),
        decimals(r.log_mae),
        signed(r.mean_log_error),
        count(r.n),
      ])));
    $("#groups-note").textContent =
      "A positive signed error means the model expected more than was reported. " +
      "Groups are small and were not tested against each other: treat differences of about 0.1 as noise. " +
      `Groups below the minimum size are not shown (${data.hidden_groups[variant]} across all groupings). ` +
      "“Country” is the club's country; division is not recorded.";
  }

  function importanceChart() {
    const all = data.importance[variant];
    const rows = showAllInputs ? all : all.slice(0, 10);
    const max = Math.max(...all.map((r) => r.log_mae_increase + r.std));
    show("#importance-chart", table(
      `Rise in holdout log error when one input is shuffled: ${VARIANT_NAMES[variant].toLowerCase()}`,
      [
        { title: "Input", kind: "head" },
        { title: "Rise in log error", kind: "plot", scale: ["0", decimals(max)] },
        { title: "Rise", kind: "num" },
        { title: "Spread (s.d.)", kind: "num" },
      ],
      rows.map((r) => {
        const low = Math.max(0, r.log_mae_increase - r.std);
        const high = Math.max(0, r.log_mae_increase + r.std);
        return [
          FEATURE_NAMES[r.feature] || r.feature,
          track(
            bar(r.log_mae_increase, max),
            el("div", { class: "whisker", style: { left: at(low, max), width: at(high - low, max) } })),
          decimals(r.log_mae_increase, 3).replace("-", "−"),
          decimals(r.std, 3),
        ];
      })));
    const button = $("#importance-all");
    button.setAttribute("aria-expanded", String(showAllInputs));
    button.textContent = showAllInputs ? "Show the ten largest" : `Show all ${all.length} inputs`;
  }

  function methodTables() {
    show("#funnel-table", table(
      "From table rows to model rows",
      [{ title: "Stage", kind: "head" }, { title: "Count", kind: "num" }],
      data.funnel.map((r) => [r.stage.replaceAll("_", " "), count(Number(r.count))])));
    const columns = Object.keys(data.splits[0]);
    show("#splits-table", table(
      "Size, reported fee level and league mix of each period",
      columns.map((c, i) => ({
        title: c.charAt(0).toUpperCase() + c.slice(1).replace("EUR m", "(€m)").replace("EUR 1m", "€1m"),
        kind: i === 0 ? "head" : "num",
      })),
      data.splits.map((r) => columns.map((c) => r[c]))));
  }

  const variantSections = () => {
    ratioChart();
    outsideTable();
    ruler();
    coverageChart();
    bandsChart();
    groupsChart();
    importanceChart();
  };

  // -------------------------------------------------------------- controls

  function variantSwitches() {
    $$("[data-variant-switch]").forEach((fieldset, index) => {
      for (const key of [BUYER, ORIGIN]) {
        const input = el("input", { type: "radio", name: `variant-${index}`, value: key });
        input.checked = key === variant;
        input.addEventListener("change", () => {
          variant = key;
          for (const other of $$("[data-variant-switch] input")) other.checked = other.value === key;
          variantSections();
        });
        fieldset.append(el("label", {}, input, el("span", {}, VARIANT_NAMES[key])));
      }
    });
  }

  function selects() {
    for (const key of Object.keys(data.disclosure)) {
      const name = key.replace(/^By /, "").replace(/ \(.*\)$/, "");
      $("#disclosure-by").append(el("option", { value: key }, name.charAt(0).toUpperCase() + name.slice(1)));
    }
    for (const group of Object.keys(GROUP_NAMES)) {
      if (data.subgroups[variant].some((r) => r.group === group)) {
        $("#group-by").append(el("option", { value: group }, GROUP_NAMES[group]));
      }
    }
    $("#disclosure-by").addEventListener("change", disclosure);
    $("#group-by").addEventListener("change", groupsChart);
  }

  function currentSection() {
    const links = new Map($$("nav a").map((a) => [a.getAttribute("href").slice(1), a]));
    const observer = new IntersectionObserver((entries) => {
      for (const entry of entries) {
        if (!entry.isIntersecting) continue;
        for (const [id, link] of links) {
          if (id === entry.target.id) link.setAttribute("aria-current", "true");
          else link.removeAttribute("aria-current");
        }
      }
    }, { rootMargin: "-20% 0px -70% 0px" });
    $$("main section").forEach((section) => observer.observe(section));
  }

  const slider = $("#expectation");
  slider.min = "0";
  slider.max = String(STEPS.length - 1);
  slider.step = "1";
  slider.value = String(STEPS.indexOf(15));
  slider.addEventListener("input", ruler);
  $$("input[name=metric]").forEach((input) => input.addEventListener("change", models));
  $("#importance-all").addEventListener("click", () => {
    showAllInputs = !showAllInputs;
    importanceChart();
  });

  fillValues();
  variantSwitches();
  selects();
  disclosure();
  models();
  variantSections();
  methodTables();
  currentSection();
})();
