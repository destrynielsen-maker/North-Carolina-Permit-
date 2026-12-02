"use strict";

async function lookupDetails(browser, rows, portal) {
  const permitPath = /^\/PermittingPublic\/PermitLandingPagePublic\/Index\/[0-9a-f-]{36}$/i;
  const isPermitUrl = (url) => url && URL.canParse(url) && new URL(url).origin === portal && permitPath.test(new URL(url).pathname);
  const result = [];
  let errors = 0;
  for (const row of rows.slice(0, 8)) {
    const page = await browser.newPage();
    try {
      if (isPermitUrl(row.prior_url)) {
        await page.goto(row.prior_url, { waitUntil: "domcontentloaded", timeout: 10_000 });
      } else {
        await page.goto(portal + "/Parcels/ParcelHome", { waitUntil: "domcontentloaded", timeout: 10_000 });
        await page.locator("#parcelSearch").pressSequentially(row.address, { timeout: 4_000 });
        const parcels = page.locator(".ui-autocomplete li:visible").filter({ hasText: row.address });
        await parcels.first().waitFor({ timeout: 7_000 });
        if (await parcels.count() !== 1) continue;
        await parcels.click();
        await page.getByText(row.permit, { exact: true }).click({ timeout: 8_000 });
      }
      await page.locator("[aria-label='Record number']").waitFor({ timeout: 8_000 });
      if (!isPermitUrl(page.url())) continue;
      const detail = await page.evaluate(() => {
        const text = (element) => element?.textContent?.replace(/\s+/g, " ").trim() || "";
        const cells = Array.from(document.querySelectorAll(".case-main-section-table-left td.project-section-field-value"), text);
        const dates = Object.fromEntries(Array.from(document.querySelectorAll(".case-main-section-table-right tr"), (tr) =>
          [text(tr.querySelector(".project-section-field-label")), text(tr.querySelector(".project-section-field-value"))]));
        const structures = [...document.querySelectorAll("#section_StructuresSection_panel tbody tr")];
        const structure = structures.length === 1 ? structures[0].cells : [];
        const description = structure[0]?.cloneNode(true);
        description?.querySelectorAll("a").forEach((a) => a.remove());
        const primary = document.querySelectorAll("#section_ContractorsSection_panel tr:has(input[name='primary-contractor-radio'][checked]) .contact-name");
        const inspections = [...document.querySelectorAll("#section_InspectionsSection_panel tbody tr")]
          .filter((tr) => /^(pass(?:ed)?|fail(?:ed)?|approved)$/i.test(text(tr.cells[2])))
          .map((tr) => text(tr.cells[1]));
        return {
          permit: text(document.querySelector("[aria-label='Record number'] > span")),
          type: text(document.querySelector(".case-header-title")),
          status: text(document.querySelector(".case-header-status-badge")),
          address: cells[0], place: cells[2], parcel: cells[3],
          issued: dates.Issued, applied: dates.Submitted,
          use: text(structure[1]), area: text(structure[3]), description: text(description),
          contractor: primary.length === 1 ? text(primary[0]) : "", inspections,
        };
      });
      if (detail.permit === row.permit) result.push({ ...detail, evidence: page.url() });
    } catch {
      errors += 1;
      if (errors >= 3) break;
    } finally {
      await page.close();
    }
  }
  return { details: result, errors };
}

module.exports = { lookupDetails };
