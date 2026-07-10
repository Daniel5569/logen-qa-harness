# Logen QA Harness

Takes any app URL and runs an automated smoke test against it: does it load
clean, does auth work without crashing, does a basic form submit without
errors, are there broken links, does it hold together on mobile. Outputs a
single scored HTML report with screenshots of anything that failed.

Built for Logen specifically because their job post names "making AI-built
apps reliable, debuggable, and maintainable" as a growth area — this is one
concrete slice of that problem, running against apps Logen's AI generates.

## Why this design

Logen generates a different app every time someone uses it — different
routes, different auth setup, different forms, unknown schema. A harness that
only works on one known app is useless here, so every check in
`harness/checks.py` is written to find things heuristically (common auth
paths, link text like "Sign up", any `<form>` with text inputs) rather than
assuming a fixed structure. The tradeoff is real: it can't verify a CRUD
action actually persisted data (no schema knowledge), only that it didn't
crash. The report says so explicitly wherever a check is best-effort, rather
than overclaiming.

## What it checks

1. **Page load & console** — HTTP status, JS console errors, uncaught exceptions.
2. **Auth flow** — finds a login/signup form (common paths, then link text on
   the homepage as fallback), fills dummy credentials, submits, checks for
   crashes. Doesn't verify login succeeds (no real account) — verifies the
   form doesn't break.
3. **CRUD smoke test** — finds the first non-auth form with fillable text
   inputs, submits dummy data, checks for console errors. Best-effort: can't
   confirm the record was actually created.
4. **Broken links** — crawls same-origin links from the homepage (capped at
   25) and checks each resolves without a 4xx/5xx.
5. **Responsive** — loads the page at mobile/tablet/desktop viewports and
   flags horizontal overflow (`scrollWidth > innerWidth`), a common tell for
   a non-responsive element.

Each finding is scored by severity (high/medium/low/info); the report starts
at 100 and subtracts points per finding.

## Verifying it actually works

There's no Logen account yet (that's a manual step — see below), so this was
verified against `sample_target/index.html`, a tiny local page with 4
deliberate, known bugs: a console error on load, a broken link (plus one
working link, to check the harness doesn't just flag everything), a fixed-
width element that overflows on mobile/tablet, and forms to exercise the auth
+ CRUD checks. The harness caught all of them on the first real run, and
running it caught a real bug in the harness itself: the CRUD check was
attributing the page-load console error to the form submission because the
error list wasn't cleared before clicking submit. Fixed in `checks.py` (see
the `console_errors.clear()` calls before each submit action).

```bash
pip install -r requirements.txt
playwright install chromium

cd sample_target && python -m http.server 8899 &
cd .. && python harness/run.py --url http://127.0.0.1:8899/ --out reports/sample_report.html
```

Score on the sample target: 80/100, 7 findings, matching the 4 injected bugs
plus 3 clean checks.

## Using it for real

```bash
python harness/run.py --url https://your-logen-app-url.example.com --out reports/report.html
```

Open `reports/report.html` in a browser — it's self-contained (screenshots
are base64-embedded), so it can be attached to an email as-is.

## What's not done yet

- Hasn't been run against a real Logen-generated app — needs a Logen account
  (free tier, 50 credits) to generate the 2 sample apps the pitch calls for,
  and to run the bonus pass against Logen's public community showcase apps.
  That's a manual step: sign up, generate an app, copy its URL, run the
  command above.
- No JS framework awareness — a React/Vue SPA that renders forms after a
  client-side route change might not be caught by the homepage-only crawl in
  the broken-links and CRUD checks.
- CRUD check only tries the *first* matching form on the homepage; multi-step
  or modal-triggered forms aren't reached.
