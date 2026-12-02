"use strict";

const { chromium } = require("playwright-core");
const fs = require("node:fs");

const reports = {
  burlington: {
    portal: "https://ci-burlington-nc.smartgovcommunity.com/Public/ReportsView",
    name: "Issued Residential Permits - Last 30 days",
  },
  catawba: {
    portal: "https://co-catawba-nc.smartgovcommunity.com/Public/ReportsView",
    name: "Residential Building Permits Issued by Date Range",
    datePrompt: "run-report",
  },
  garner: {
    portal: "https://twn-garner-nc.smartgovcommunity.com/Public/ReportsView",
    name: "Issued Permits with Valuation",
    datePrompt: "date-range",
  },
  henderson: {
    portal: "https://co-henderson-nc.smartgovcommunity.com/Public/ReportsView",
    name: "Residential Building Permits Issued by Date Range",
    datePrompt: "run-report",
  },
};

async function main() {
  const command = process.argv[2];
  const report = reports[command];
  const detailReport = command?.endsWith("_details") ? reports[command.slice(0, -8)] : undefined;
  if (!report && !detailReport) throw new Error("Unknown SmartGov request");
  const [start, end = start] = process.argv.slice(3);
  const datePattern = /^\d{2}\/\d{2}\/\d{4}$/;
  if (report?.datePrompt && (!datePattern.test(start || "") || !datePattern.test(end || ""))) {
    throw new Error("Expected the report date bounds");
  }
  const proxyUrl = process.env.HTTPS_PROXY || process.env.https_proxy;
  const browser = await chromium.launch({
    executablePath: process.env.NC_REPORT_BROWSER || undefined,
    headless: true,
    proxy: proxyUrl ? { server: proxyUrl } : undefined,
  });
  let exportTimer;
  try {
    if (detailReport) {
      const { lookupDetails } = require("./smartgov_details.cjs");
      const rows = JSON.parse(fs.readFileSync(0, "utf8"));
      process.stdout.write(JSON.stringify(await lookupDetails(browser, rows, new URL(detailReport.portal).origin)));
      return;
    }
    const page = await browser.newPage();
    let finish, fail;
    const downloaded = new Promise((resolve, reject) => { finish = resolve; fail = reject; });
    await page.route("https://reports-new.smartgovcommunity.com/exago/ExecuteExport.aspx?*", async (route) => {
      try {
        // Preserve the PDF bytes before Chromium hands the document to its PDF viewer.
        const response = await route.fetch({ timeout: 15_000 });
        const body = await response.body();
        if (!response.ok() || body.length > 8 * 1024 * 1024 || body.subarray(0, 5).toString() !== "%PDF-") {
          throw new Error("SmartGov did not return the expected PDF");
        }
        finish(body);
      } catch {
        fail(new Error("SmartGov report PDF download failed"));
      } finally {
        await route.abort();
      }
    });
    const trigger = (async () => {
      await page.goto(report.portal, { waitUntil: "domcontentloaded", timeout: 18_000 });
      await page.getByRole("link", { name: report.name, exact: true }).click({ timeout: 18_000 });
      if (report.datePrompt) {
        const range = report.datePrompt === "date-range";
        const run = page.getByRole("button", { name: range ? "Okay" : "Run Report", exact: true });
        await run.waitFor({ timeout: 18_000 });
        const dates = page.locator("input[id$=DateTimeEditTB]:visible");
        if (await dates.count() !== 2) throw new Error("The report date filter changed");
        await dates.nth(0).fill(start);
        await dates.nth(1).fill(end);
        if (range) {
          const filters = page.locator("button[title='Delete Row']:visible");
          if (await filters.count() !== 2 ||
              await page.getByText("Permit Structures.Usage", { exact: true }).count() !== 1) {
            throw new Error("Garner report filters changed");
          }
          // Scope is determined individually from each public structure entry.
          await filters.nth(1).click();
        }
        await run.click();
      }
    })();
    const deadline = new Promise((_, reject) => {
      exportTimer = setTimeout(() => reject(new Error("SmartGov did not start the report PDF download")), 52_000);
    });
    const [pdf] = await Promise.all([Promise.race([downloaded, deadline]), trigger]);
    process.stdout.write(pdf);
  } finally {
    clearTimeout(exportTimer);
    await browser.close();
  }
}

main().catch((error) => {
  console.error(error.message);
  process.exitCode = 1;
});
