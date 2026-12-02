function renderSourceStatus(report, latestArchiveIssue) {
  const dateOnly = new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeZone: "UTC" });
  const dateAndTime = new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" });
  const number = new Intl.NumberFormat();

  function formatDate(value, includeTime = false) {
    const date = new Date(value && !includeTime ? `${value.slice(0, 10)}T00:00:00Z` : value || NaN);
    return Number.isNaN(date.getTime()) ? "" : (includeTime ? dateAndTime : dateOnly).format(date);
  }

  function status(source) {
    if (source.collection_mode === "historic_snapshot") {
      const older = source.download_check?.state === "older_than_published_snapshot";
      return ["limited", "Archive only", older
        ? "The county’s latest downloadable file is older than the archive."
        : "Permits are available as a dated archive."];
    }
    if (source.state === "collected") {
      if (source.report_mode === "Downloaded county weekly reports" || source.report_mode === "downloaded_reports") {
        return ["limited", "Using saved reports", "The latest report download was unavailable. Permits are showing from the saved reporting period."];
      }
      return ["good", "Collecting normally", "The latest successful check published eligible permits."];
    }
    if (source.state?.startsWith("degraded")) {
      if (source.detail?.includes("issuance") || source.detail?.includes("issue-date cutoff")) {
        return ["limited", "Source delayed", "The source has fallen behind. Its records are held out of the current feed."];
      }
      return ["limited", "Limited coverage", "The latest check found no permits eligible for the current feed."];
    }
    if (source.state?.startsWith("paused")) {
      return ["blocked", "No issued-permit feed", source.id === "fayetteville"
        ? "Weekly reports appear in project activity. Individual permit issue dates are unavailable."
        : "Issued-permit collection is paused for this source."];
    }
    return ["blocked", "Collection unavailable", source.retained_count > 0
      ? "The latest check failed. Previously saved permits are available in historical results."
      : "The latest check failed. There are zero current permits from this source."];
  }

  const groups = {
    blocked: { title: "Unavailable", cards: [] },
    limited: { title: "Limited or delayed", cards: [] },
    good: { title: "Working", cards: [] },
  };
  const panel = document.getElementById("sources");
  const refreshed = formatDate(report.last_checked_utc, true);
  const overdue = Date.now() - Date.parse(report.last_checked_utc) > 18 * 3600 * 1000;
  document.getElementById("checked").textContent = refreshed
    ? `Dashboard last refreshed ${refreshed}.${overdue ? " The next refresh is overdue." : ""}`
    : "Refresh time is unavailable.";

  for (const source of report.sources || []) {
    const [level, label, explanation] = status(source);
    const archived = source.collection_mode === "historic_snapshot";
    const card = document.createElement("article");
    card.className = "source-card";
    card.dataset.level = level;
    card.dataset.sourceId = source.id;
    const header = document.createElement("header");
    const name = document.createElement("h4");
    name.textContent = source.name;
    const badge = document.createElement("span");
    badge.className = "source-badge";
    badge.textContent = label;
    header.append(name, badge);
    const message = document.createElement("p");
    message.className = "muted";
    message.textContent = explanation;
    card.append(header, message);

    const fields = document.createElement("dl");
    function field(label, value) {
      if (!value) return;
      const term = document.createElement("dt");
      const description = document.createElement("dd");
      term.textContent = label;
      description.textContent = value;
      fields.append(term, description);
    }
    if (archived) {
      field("Archived permits", number.format(source.archived_count || 0));
      field("Latest archived issue", latestArchiveIssue);
      field("Official file last checked", formatDate(source.download_check?.checked_utc, true));
    } else {
      field("Permits in current feed", number.format(source.qualified || 0));
      field("Latest qualifying issue", formatDate(source.newest_qualified_issue_date));
      field("Last successful check", formatDate(source.last_success_utc, true));
      if (source.retained_count) field("Older permits kept", number.format(source.retained_count));
    }
    card.appendChild(fields);

    const link = document.createElement("a");
    link.href = archived ? "https://maps.mecklenburgcountync.gov/openmapping/data.html" : source.source_url;
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    link.textContent = archived ? "Official download catalog" : "Official source";
    card.appendChild(link);

    const details = document.createElement("details");
    const summary = document.createElement("summary");
    summary.textContent = "Technical details";
    details.appendChild(summary);
    const checked = formatDate(source.last_attempt_utc, true);
    for (const value of [source.detail, source.report_note, source.download_check?.detail,
      checked && `Last attempt ${checked}`]) {
      if (!value) continue;
      const paragraph = document.createElement("p");
      paragraph.textContent = value;
      details.appendChild(paragraph);
    }
    if (details.children.length > 1) card.appendChild(details);
    groups[level].cards.push(card);
  }

  const sections = [];
  for (const { title, cards } of Object.values(groups)) {
    if (!cards.length) continue;
    const section = document.createElement("section");
    section.className = "source-group";
    const heading = document.createElement("h3");
    heading.textContent = `${title} (${cards.length})`;
    const grid = document.createElement("div");
    grid.className = "source-grid";
    grid.append(...cards);
    section.append(heading, grid);
    sections.push(section);
  }
  panel.replaceChildren(...sections);
}
