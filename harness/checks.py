"""
Generic smoke-test checks that run against ANY app URL sight-unseen (no prior
knowledge of the app's schema, auth provider, or routes). That constraint is
the whole point: Logen generates a different app every time, so the harness
can't hardcode selectors for one specific app - it has to find things
heuristically and clearly flag when it isn't sure.

Every check returns a list of Finding dicts:
    {category, severity, title, detail, screenshot}
severity is one of: "info", "low", "medium", "high".
"""
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urljoin, urlparse

from playwright.sync_api import sync_playwright

AUTH_PATH_CANDIDATES = ["/login", "/signin", "/sign-in", "/register", "/signup", "/sign-up", "/auth"]
MAX_LINKS_TO_CHECK = 25
VIEWPORTS = {
    "mobile": {"width": 375, "height": 812},
    "tablet": {"width": 768, "height": 1024},
    "desktop": {"width": 1440, "height": 900},
}


@dataclass
class Finding:
    category: str
    severity: str  # info | low | medium | high
    title: str
    detail: str
    screenshot: str | None = None


@dataclass
class RunResult:
    url: str
    findings: list[Finding] = field(default_factory=list)
    screenshots_dir: Path = None


def run_all_checks(url: str, screenshots_dir: Path) -> RunResult:
    screenshots_dir.mkdir(parents=True, exist_ok=True)
    result = RunResult(url=url, screenshots_dir=screenshots_dir)

    with sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            result.findings += _check_load_and_console(browser, url, screenshots_dir)
            result.findings += _check_auth_flow(browser, url, screenshots_dir)
            result.findings += _check_generic_form_crud(browser, url, screenshots_dir)
            result.findings += _check_broken_links(browser, url)
            result.findings += _check_responsive(browser, url, screenshots_dir)
        finally:
            browser.close()

    return result


def _check_load_and_console(browser, url, shots_dir) -> list[Finding]:
    findings = []
    page = browser.new_page()
    console_errors = []
    page_errors = []
    page.on("console", lambda msg: console_errors.append(msg.text) if msg.type == "error" else None)
    page.on("pageerror", lambda exc: page_errors.append(str(exc)))

    try:
        resp = page.goto(url, wait_until="networkidle", timeout=20000)
    except Exception as e:
        findings.append(Finding("Page Load", "high", "Homepage failed to load", str(e)))
        page.close()
        return findings

    if resp is None or resp.status >= 400:
        status = resp.status if resp else "no response"
        findings.append(Finding("Page Load", "high", "Homepage returned an error status", f"HTTP {status} for {url}"))

    if console_errors:
        shot = shots_dir / "console_errors_homepage.png"
        page.screenshot(path=str(shot))
        findings.append(Finding(
            "Console Errors", "medium",
            f"{len(console_errors)} console error(s) on homepage",
            "\n".join(console_errors[:10]),
            screenshot=str(shot),
        ))
    if page_errors:
        findings.append(Finding(
            "JS Exceptions", "high",
            f"{len(page_errors)} uncaught exception(s) on homepage",
            "\n".join(page_errors[:10]),
        ))
    if not console_errors and not page_errors and (resp and resp.status < 400):
        findings.append(Finding("Page Load", "info", "Homepage loaded cleanly", f"HTTP {resp.status}, no console errors"))

    page.close()
    return findings


def _find_auth_entrypoint(page, base_url) -> str | None:
    for path in AUTH_PATH_CANDIDATES:
        try:
            resp = page.goto(urljoin(base_url, path), timeout=8000)
            if resp and resp.status < 400 and page.locator("input[type=password]").count() > 0:
                return page.url
        except Exception:
            continue
    # fall back to scanning the homepage for a login/signup link
    try:
        page.goto(base_url, timeout=10000)
        for text in ["Log in", "Login", "Sign in", "Sign up", "Register"]:
            link = page.get_by_text(text, exact=False).first
            if link.count() > 0:
                link.click(timeout=3000)
                page.wait_for_timeout(1000)
                if page.locator("input[type=password]").count() > 0:
                    return page.url
    except Exception:
        pass
    return None


def _check_auth_flow(browser, url, shots_dir) -> list[Finding]:
    findings = []
    page = browser.new_page()
    auth_url = _find_auth_entrypoint(page, url)

    if not auth_url:
        findings.append(Finding(
            "Auth Flow", "info",
            "No login/signup form detected",
            "Either the app has no auth, or it's not reachable via common paths/link text. Not necessarily a bug.",
        ))
        page.close()
        return findings

    console_errors = []
    page.on("console", lambda msg: console_errors.append(msg.text) if msg.type == "error" else None)

    try:
        email_input = page.locator("input[type=email], input[name*=email i]").first
        password_input = page.locator("input[type=password]").first
        if email_input.count() and password_input.count():
            email_input.fill("qa-harness-test@example.com")
            password_input.fill("Test1234!")
            submit = page.locator("button[type=submit], button:has-text('Log in'), button:has-text('Sign in'), button:has-text('Sign up')").first
            if submit.count():
                console_errors.clear()  # only attribute errors that happen from here on to the submit action
                submit.click(timeout=5000)
                page.wait_for_timeout(1500)
                shot = shots_dir / "auth_after_submit.png"
                page.screenshot(path=str(shot))
                if console_errors:
                    findings.append(Finding(
                        "Auth Flow", "medium",
                        "Console errors after submitting auth form",
                        "\n".join(console_errors[:5]),
                        screenshot=str(shot),
                    ))
                else:
                    findings.append(Finding(
                        "Auth Flow", "info",
                        f"Auth form at {auth_url} accepted input and submitted without console errors",
                        "This checks the form doesn't crash, not that login succeeds (no real credentials used).",
                        screenshot=str(shot),
                    ))
            else:
                findings.append(Finding("Auth Flow", "low", "Auth form found but no obvious submit button", auth_url))
        else:
            findings.append(Finding("Auth Flow", "low", "Password field found but no email/username field detected", auth_url))
    except Exception as e:
        findings.append(Finding("Auth Flow", "medium", "Error while exercising auth form", f"{auth_url}: {e}"))

    page.close()
    return findings


def _check_generic_form_crud(browser, url, shots_dir) -> list[Finding]:
    """Best-effort: find a non-auth form with a text input and submit button,
    fill it with dummy data, submit, and check nothing crashes. This can't
    verify the record was actually created (no schema knowledge), only that
    the create action doesn't error out."""
    findings = []
    page = browser.new_page()
    console_errors = []
    page.on("console", lambda msg: console_errors.append(msg.text) if msg.type == "error" else None)

    try:
        page.goto(url, wait_until="networkidle", timeout=15000)
    except Exception as e:
        findings.append(Finding("CRUD Smoke Test", "low", "Could not load homepage to look for a form", str(e)))
        page.close()
        return findings

    forms = page.locator("form")
    if forms.count() == 0:
        findings.append(Finding("CRUD Smoke Test", "info", "No <form> element found on homepage", "Nothing to smoke-test here; app may use modals or a different route."))
        page.close()
        return findings

    tested = False
    for i in range(min(forms.count(), 5)):
        form = forms.nth(i)
        if form.locator("input[type=password]").count() > 0:
            continue  # skip auth forms, already covered
        text_inputs = form.locator("input[type=text], input:not([type]), textarea")
        if text_inputs.count() == 0:
            continue
        try:
            for j in range(min(text_inputs.count(), 4)):
                text_inputs.nth(j).fill("QA harness test value")
            submit = form.locator("button[type=submit], input[type=submit]").first
            if submit.count() == 0:
                continue
            console_errors.clear()  # only attribute errors that happen from here on to the submit action
            submit.click(timeout=5000)
            page.wait_for_timeout(1200)
            tested = True
            shot = shots_dir / f"crud_form_{i}_after_submit.png"
            page.screenshot(path=str(shot))
            if console_errors:
                findings.append(Finding(
                    "CRUD Smoke Test", "medium",
                    f"Console errors after submitting form #{i}",
                    "\n".join(console_errors[:5]),
                    screenshot=str(shot),
                ))
            else:
                findings.append(Finding(
                    "CRUD Smoke Test", "info",
                    f"Form #{i} submitted without console errors",
                    "Heuristic only: confirms no crash, does not confirm the record was persisted.",
                    screenshot=str(shot),
                ))
            break
        except Exception as e:
            findings.append(Finding("CRUD Smoke Test", "low", f"Error exercising form #{i}", str(e)))

    if not tested:
        findings.append(Finding("CRUD Smoke Test", "info", "No fillable non-auth form found on homepage", "Create/edit UI may live behind navigation this harness didn't follow."))

    page.close()
    return findings


def _check_broken_links(browser, url) -> list[Finding]:
    findings = []
    page = browser.new_page()
    try:
        page.goto(url, wait_until="networkidle", timeout=15000)
    except Exception as e:
        findings.append(Finding("Broken Links", "low", "Could not load homepage to collect links", str(e)))
        page.close()
        return findings

    origin = urlparse(url).netloc
    hrefs = page.eval_on_selector_all("a[href]", "els => els.map(e => e.getAttribute('href'))")
    same_origin_links = []
    seen = set()
    for href in hrefs:
        if not href or href.startswith("#") or href.startswith("mailto:") or href.startswith("tel:"):
            continue
        full = urljoin(url, href)
        if urlparse(full).netloc != origin or full in seen:
            continue
        seen.add(full)
        same_origin_links.append(full)
        if len(same_origin_links) >= MAX_LINKS_TO_CHECK:
            break

    broken = []
    for link in same_origin_links:
        try:
            resp = page.request.get(link, timeout=8000)
            if resp.status >= 400:
                broken.append((link, resp.status))
        except Exception as e:
            broken.append((link, f"error: {e}"))

    if broken:
        findings.append(Finding(
            "Broken Links", "medium",
            f"{len(broken)} of {len(same_origin_links)} checked links are broken",
            "\n".join(f"{link} -> {status}" for link, status in broken),
        ))
    else:
        findings.append(Finding("Broken Links", "info", f"All {len(same_origin_links)} same-origin links checked returned OK", ""))

    page.close()
    return findings


def _check_responsive(browser, url, shots_dir) -> list[Finding]:
    findings = []
    for name, size in VIEWPORTS.items():
        page = browser.new_page(viewport=size)
        try:
            page.goto(url, wait_until="networkidle", timeout=15000)
            overflow = page.evaluate("document.documentElement.scrollWidth > window.innerWidth + 5")
            shot = shots_dir / f"responsive_{name}.png"
            page.screenshot(path=str(shot))
            if overflow:
                findings.append(Finding(
                    "Responsive", "low",
                    f"Horizontal overflow detected at {name} ({size['width']}x{size['height']})",
                    "document.documentElement.scrollWidth exceeds the viewport width, usually a sign of a non-responsive element.",
                    screenshot=str(shot),
                ))
            else:
                findings.append(Finding("Responsive", "info", f"No horizontal overflow at {name}", "", screenshot=str(shot)))
        except Exception as e:
            findings.append(Finding("Responsive", "low", f"Could not test {name} viewport", str(e)))
        finally:
            page.close()
    return findings
