function renderSourceStatus(report, latestArchiveIssue) {
  const dateOnly = new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeZone: "UTC" });
  const dateAndTime = new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" });
  const number = new Intl.NumberFormat();

  function formatDate(value, includeTime = false) {
    if (!value) return "";
    const date = new Date(includeTime ? value : `${value.slice(0, 10)}T00:00:00Z`);
    return Number.isNaN(date.getTime()) ? "" : (includeTime ? dateAndTime : dateOnly).format(date);
  }

  function element(tag, text, className) {
    const node = document.createElement(tag);
    if (text) node.textContent = text;
    if (className) node.className = className;
    return node;
  }

  function status(source) {
    if (source.collection_mode === "historic_snapshot") {
      const older = source.download_check?.state === "older_than_published_snapshot";
      return ["limited", "Archive only", older
        ? "The county download is older than the permits in our archive."
        : "A dated permit archive is available."];
    }
    if (source.state === "collected") {
      if (source.report_mode === "Downloaded county weekly reports" || source.report_mode === "downloaded_reports") {
        return ["limited", "Using saved reports", "The latest report download failed. Permit coverage comes from saved official reports."];
      }
      if (source.report_mode === "Partial individual permit checks") {
        return ["limited", "Limited coverage", "Some permit details could not be confirmed. The feed shows the permits that matched the town report."];
      }
      if (source.report_mode === "Partial Civic Access detail checks") {
        return ["limited", "Limited coverage", "Some permits are waiting for an individual record check."];
      }
      if (source.report_mode === "Saved town permit checks") {
        return ["limited", "Using saved permit checks", "The town source could not be reached. These permits use the last saved official checks."];
      }
      return ["good", "Working", ""];
    }
    if (source.state?.startsWith("degraded")) {
      if (/issuance|issue-date cutoff/i.test(source.detail || "")) {
        return ["limited", "Source delayed", "The most recent permits are older than expected. They are outside the current feed."];
      }
      return ["limited", "Limited coverage", "The latest check found no permits that met the dashboard’s criteria."];
    }
    if (source.access_policy_url) {
      return ["blocked", "Access hold", source.detail];
    }
    if (source.state?.startsWith("paused")) {
      return ["blocked", "No issued-permit feed", source.id === "fayetteville"
        ? "Weekly reports are available in project activity. The reports omit individual permit issue dates."
        : source.detail || "Issued-permit collection is paused for this source."];
    }
    return ["blocked", "Collection failed", source.retained_count > 0
      ? "The latest check failed. Previously collected permits are available under Historical and retained permits."
      : "The latest check failed. This source has no permits in the current feed."];
  }

  const groups = {
    blocked: { title: "Unavailable", description: "Check each source for retained coverage.", cards: [] },
    limited: { title: "Limited or delayed", description: "Check each source for coverage limits.", cards: [] },
    good: { title: "Working", description: "These sources are collecting normally.", cards: [] },
  };
  const panel = document.getElementById("sourceGroups");
  const checked = document.getElementById("checked");
  const refreshed = formatDate(report.last_checked_utc, true);
  const overdue = Date.now() - Date.parse(report.last_checked_utc) > 18 * 3600 * 1000;
  checked.textContent = refreshed ? `Dashboard refreshed ${refreshed}` : "Dashboard refresh time is unavailable.";
  if (overdue) checked.append(" ", element("span", "Refresh overdue", "source-badge source-refresh-warning"));

  const sources = [...(report.sources || [])].sort((left, right) => left.name.localeCompare(right.name));
  for (const source of sources) {
    const [level, label, explanation] = status(source);
    const archived = source.collection_mode === "historic_snapshot";
    const card = element("article", "", "source-card");
    card.dataset.level = level;
    card.dataset.sourceId = source.id;

    const identity = element("div");
    const heading = element("div", "", "source-name");
    heading.append(element("h4", source.name), element("span", label, "source-badge"));
    identity.appendChild(heading);
    if (explanation) identity.appendChild(element("p", explanation, "source-message"));

    const fields = element("dl", "", "source-facts");
    const lastCheck = formatDate(archived ? source.download_check?.checked_utc : source.last_attempt_utc, true);
    const facts = [
      [archived ? "Archived permits" : "Permits in feed", number.format((archived ? source.archived_count : source.qualified) ?? 0)],
      [archived ? "Latest archived issue" : "Latest issue found", archived
        ? formatDate(latestArchiveIssue || source.download_check?.baseline_latest_issue_date)
        : formatDate(source.newest_qualified_issue_date)],
      [archived ? "Last download check" : "Last source check", lastCheck],
    ];
    for (const [name, value] of facts) {
      const fact = element("div");
      fact.append(element("dt", name), element("dd", value || "Not available"));
      fields.appendChild(fact);
    }

    const notes = element("details", "", "source-notes");
    notes.appendChild(element("summary", "Collection notes"));
    const lastSuccess = formatDate(source.last_success_utc, true);
    for (const value of [source.detail === explanation ? "" : source.detail, source.report_note, source.download_check?.detail,
      source.last_success_utc !== source.last_attempt_utc && lastSuccess && `Last successful collection ${lastSuccess}`,
      source.retained_count > 0 && `Historical permits kept ${number.format(source.retained_count)}`]) {
      if (value) notes.appendChild(element("p", value));
    }

    const actions = element("div", "", "source-actions");
    if (source.source_url) {
      const link = element("a", archived ? "Official download catalog" : "Official source");
      link.href = archived ? "https://maps.mecklenburgcountync.gov/openmapping/data.html" : source.source_url;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      actions.appendChild(link);
    }
    if (notes.children.length > 1) actions.appendChild(notes);

    card.append(identity, fields, actions);
    groups[level].cards.push(card);
  }

  if (!sources.length) {
    panel.replaceChildren(element("p", "No source status was reported.", "muted"));
    return;
  }

  const sections = [];
  for (const [level, { title, description, cards }] of Object.entries(groups)) {
    const section = element("details", "", "source-group");
    section.dataset.level = level;
    section.open = cards.length > 0 && (level !== "good" || sections.every(group => !group.open));
    const summary = element("summary", "", "source-group-summary");
    const heading = element("h3");
    const count = element("span", number.format(cards.length), "source-count");
    count.setAttribute("aria-label", `${number.format(cards.length)} sources`);
    heading.append(title, count, element("small", description));
    summary.appendChild(heading);
    const list = element("div", "", "source-list");
    if (cards.length) list.append(...cards);
    else list.appendChild(element("p", "No sources in this group.", "muted"));
    section.append(summary, list);
    sections.push(section);
  }
  panel.replaceChildren(...sections);
}
