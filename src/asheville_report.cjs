"use strict";

const { chromium } = require("playwright-core");
const fs = require("node:fs/promises");

async function main() {
  const [url, start, end] = process.argv.slice(2);
  if (![start, end].every(date => /^\d{2}\/\d{2}\/\d{4}$/.test(date || ""))) {
    throw new Error("Expected the Asheville report date bounds");
  }
  const browser = await chromium.launch({ executablePath: process.env.NC_REPORT_BROWSER || undefined });
  try {
    const report = await browser.newPage({ acceptDownloads: true });
    report.setDefaultTimeout(12_000);
    await report.goto(url, { waitUntil: "domcontentloaded", timeout: 18_000 });
    const dates = [report.getByLabel("From Date:", { exact: true }), report.getByLabel("To Date:", { exact: true })];
    await dates[0].pressSequentially(start.replaceAll("/", ""));
    await dates[1].pressSequentially(end.replaceAll("/", ""));
    await report.getByLabel("Date Type:", { exact: true }).selectOption({ label: "Issued" });
    await report.getByLabel("Report Type:", { exact: true }).selectOption({ label: "All" });
    if (await dates[0].inputValue() !== start || await dates[1].inputValue() !== end) {
      throw new Error("Asheville did not accept the issue-date filter");
    }
    const [download] = await Promise.all([
      report.waitForEvent("download", { timeout: 45_000 }),
      report.getByRole("link", { name: "Submit", exact: true }).click(),
    ]);
    const file = await download.path();
    if (download.suggestedFilename() !== "PermitsByCensusCategory.xls" || (await fs.stat(file)).size > 2_000_000) {
      throw new Error("Unexpected Asheville census report download");
    }
    process.stdout.write(await fs.readFile(file));
  } finally {
    await browser.close();
  }
}

main().catch(error => {
  console.error(error.message);
  process.exitCode = 1;
});
