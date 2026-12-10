/* Deterministic Playwright probe used by TestOrchestrator.
 *
 * Usage: node supervisor/browser_probe.js <spec.json>
 * spec: {url, screenshot, video, video_dir, root, timeout_ms, wait_ms,
 *        viewport:{width,height}, channel}
 * Prints one JSON object on stdout; diagnostics go to stderr.
 */
const fs = require('fs');
const path = require('path');

function loadPlaywright(root) {
  const candidates = [
    path.join(root, '_e2e', 'pw', 'node_modules', 'playwright-core'),
    path.join(root, 'node_modules', 'playwright-core'),
    path.join(root, '..', 'node_modules', 'playwright-core'),
  ];
  for (const candidate of candidates) {
    try {
      return require(candidate);
    } catch (error) {
      // try the next one
    }
  }
  return null;
}

(async () => {
  const specPath = process.argv[2];
  if (!specPath) {
    process.stdout.write(JSON.stringify({ ok: false, error: 'missing spec path' }) + '\n');
    process.exit(1);
  }
  const spec = JSON.parse(fs.readFileSync(specPath, 'utf8'));
  const root = spec.root || process.cwd();
  const pw = loadPlaywright(root);
  if (!pw) {
    process.stdout.write(JSON.stringify({ ok: false, error: 'playwright-core not installed' }) + '\n');
    process.exit(0);
  }
  const errors = [];
  const pageErrors = [];
  const failed = [];
  const httpErrors = [];
  let browser;
  let context;
  try {
    browser = await pw.chromium.launch({
      channel: spec.channel || 'msedge',
      headless: spec.headless !== false,
    });
    const viewport = spec.viewport || { width: 1440, height: 900 };
    context = await browser.newContext({
      viewport,
      recordVideo: spec.video ? {
        dir: spec.video_dir || path.dirname(spec.video),
        size: viewport,
      } : undefined,
    });
    const page = await context.newPage();
    page.on('console', (message) => {
      if (message.type() === 'error') errors.push(message.text());
    });
    page.on('pageerror', (error) => pageErrors.push(String(error.message || error)));
    page.on('requestfailed', (request) => failed.push({
      url: request.url(), error: request.failure() ? request.failure().errorText : 'request failed',
    }));
    page.on('response', (response) => {
      if (response.status() >= 400) httpErrors.push({ url: response.url(), status: response.status() });
    });
    await page.goto(spec.url, { waitUntil: spec.wait_until || 'networkidle', timeout: spec.timeout_ms || 30000 });
    if (spec.wait_ms) await page.waitForTimeout(spec.wait_ms);
    if (spec.screenshot) {
      fs.mkdirSync(path.dirname(spec.screenshot), { recursive: true });
      await page.screenshot({ path: spec.screenshot, fullPage: true });
    }
    const title = await page.title();
    const video = page.video();
    await context.close();
    context = null;
    let videoPath = '';
    if (video && spec.video) {
      fs.mkdirSync(path.dirname(spec.video), { recursive: true });
      await video.saveAs(spec.video);
      videoPath = spec.video;
    }
    await browser.close();
    browser = null;
    process.stdout.write(JSON.stringify({
      ok: true, url: spec.url, title,
      console_errors: errors, page_errors: pageErrors,
      request_failed: failed, http_errors: httpErrors,
      screenshot: spec.screenshot || '', video: videoPath,
    }) + '\n');
  } catch (error) {
    if (context) { try { await context.close(); } catch (e) {} }
    if (browser) { try { await browser.close(); } catch (e) {} }
    process.stdout.write(JSON.stringify({ ok: false, error: String(error && error.stack || error) }) + '\n');
    process.exitCode = 0;
  }
})();
