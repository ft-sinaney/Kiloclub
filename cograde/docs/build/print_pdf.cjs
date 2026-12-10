// node print_pdf.cjs <input.html> <output.pdf>
const { chromium } = require("playwright");
const path = require("path");

(async () => {
  const [, , input, output] = process.argv;
  const browser = await chromium.launch();
  const page = await browser.newPage();
  await page.goto("file://" + path.resolve(input), { waitUntil: "load" });
  await page.evaluate(() => document.fonts.ready);
  await page.pdf({
    path: output,
    format: "A4",
    printBackground: true,
    preferCSSPageSize: true,
    outline: true,
    tagged: true,
  });
  await browser.close();
})().catch((e) => {
  console.error(e);
  process.exit(1);
});
