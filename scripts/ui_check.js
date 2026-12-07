/* 可选的浏览器自检脚本（需要 Playwright + Edge）。
   先启动服务：python app.py --port 8765
   无模型时可临时：HRG_ALLOW_DEGRADED=1 python app.py --port 8765
   运行：NODE_PATH=<playwright node_modules> node scripts/ui_check.js
*/
const { chromium } = require("playwright");

(async () => {
  const browser = await chromium.launch({ channel: "msedge", headless: true });
  const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } });
  const errors = [];
  page.on("pageerror", (error) => errors.push(`pageerror: ${error.message}`));
  page.on("console", (message) => {
    if (message.type() === "error") errors.push(`console: ${message.text()}`);
  });

  await page.goto("http://127.0.0.1:8765/?sample=S01", { waitUntil: "networkidle" });
  await page.waitForSelector("#result:not([hidden])", { timeout: 15000 });
  await page.waitForTimeout(700);

  const info = await page.evaluate(() => {
    const checked = [...document.querySelectorAll(".check-option")].filter((el) =>
      ["老年群体", "慢性病患者", "AI换脸"].some((label) => el.textContent.includes(label))
    );
    return {
      checkedStyles: checked.map((el) => {
        const style = getComputedStyle(el);
        return {
          text: el.textContent.trim(),
          checked: el.querySelector("input")?.checked,
          background: style.backgroundColor,
          color: style.color,
          border: style.borderColor,
        };
      }),
      overflow: document.documentElement.scrollWidth - window.innerWidth,
      bars: document.querySelectorAll("#riskBars .bar-row").length,
      dimensions: document.querySelectorAll("#dimensionGrid .dimension-card").length,
      verdict: document.querySelector("#verdictLabel").textContent,
      score: document.querySelector("#riskScore").textContent,
      cardTitle: document.querySelector("#cardTitle").textContent,
    };
  });
  console.log(JSON.stringify(info, null, 2));

  await page.screenshot({ path: "outputs/ui-check-overview.png", fullPage: true });
  await page.click('.tab[data-tab="dimensions"]');
  await page.waitForTimeout(250);
  await page.screenshot({ path: "outputs/ui-check-dimensions.png", fullPage: true });
  await page.click('.tab[data-tab="evidence"]');
  await page.waitForTimeout(250);
  await page.screenshot({ path: "outputs/ui-check-evidence.png", fullPage: true });
  await page.click('.tab[data-tab="card"]');
  await page.waitForTimeout(250);
  await page.screenshot({ path: "outputs/ui-check-card.png", fullPage: true });

  console.log("errors:", errors.length ? errors : "none");
  await browser.close();
})();
