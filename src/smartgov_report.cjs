"use strict";

const { chromium } = require("playwright-core");

const reports = {
  burlington: {
    portal: "https://ci-burlington-nc.smartgovcommunity.com/Public/ReportsView",
    name: "Issued Residential Permits - Last 30 days",
  },
};

async function main() {
  const report = reports[process.argv[2]];
  if (!report) throw new Error("Unknown SmartGov report");
  const proxyUrl = process.env.HTTPS_PROXY || process.env.https_proxy;
  const browser = await chromium.launch({
    executablePath: process.env.NC_REPORT_BROWSER || "/usr/bin/google-chrome",
    headless: true,
    proxy: proxyUrl ? { server: proxyUrl } : undefined,
  });
  try {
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
    })();
    const [pdf] = await Promise.all([downloaded, trigger]);
    process.stdout.write(pdf);
  } finally {
    await browser.close();
  }
}

main().catch((error) => {
  console.error(error.message);
  process.exitCode = 1;
});
