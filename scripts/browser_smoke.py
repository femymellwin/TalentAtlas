#!/usr/bin/env python3
"""Normal-origin, read-only browser smoke for an installed Talent Atlas instance.

Requires requirements-dev.txt and `python -m playwright install chromium`.
Use a staging admin with password/MFA enrollment already completed. No business
records are created/edited, but login, logout and search telemetry are recorded.
This target-VM script was not executed in the build sandbox.
"""
import argparse
import getpass
import json
from pathlib import Path
from urllib.parse import urlparse
from playwright.sync_api import sync_playwright


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--url', required=True)
    parser.add_argument('--email', required=True)
    parser.add_argument('--mfa', action='store_true', help='Prompt for a current authenticator code')
    parser.add_argument('--headed', action='store_true')
    parser.add_argument('--output', type=Path, help='Optional JSON result file; screenshots and candidate contents are not saved')
    args = parser.parse_args()
    parsed = urlparse(args.url)
    if parsed.scheme not in {'https','http'} or not parsed.hostname or parsed.username or parsed.password:
        parser.error('Supply a valid application base URL without credentials.')
    base = args.url.rstrip('/')
    password = getpass.getpass('Staging administrator password: ')
    code = getpass.getpass('Current authenticator code: ') if args.mfa else ''
    results, errors = [], []
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=not args.headed)
        context = browser.new_context(viewport={'width':1440,'height':1000})
        page = context.new_page()
        page.on('pageerror', lambda e: errors.append(str(e)))
        try:
            page.goto(base+'/login',wait_until='networkidle')
            page.locator('[name=email]').fill(args.email)
            page.locator('[name=password]').fill(password)
            page.locator('[name=otp]').fill(code)
            with page.expect_response(lambda r:r.url.endswith('/api/auth/login')) as login:
                page.locator('#login-form button[type=submit]').click()
            if login.value.status!=200:
                raise RuntimeError('Sign-in failed; verify account, password and MFA. No credential values are logged.')
            page.wait_for_url(base+'/**')
            for path,selector in [('/', '.kpi-grid'),('/candidates','.candidate-grid'),('/candidates/new','#candidate-form'),('/intake','#import-form'),('/analytics','.kpi-grid'),('/jobs','#jobs-content'),('/pools','.three-col'),('/admin','#admin-content'),('/security','#password-form')]:
                response=page.goto(base+path,wait_until='networkidle')
                if response.status!=200 or page.url!=base+path:
                    raise RuntimeError(f'{path}: unexpected status or redirect; complete account setup first.')
                page.locator(selector).wait_for(state='visible',timeout=15000)
                results.append({'route':path,'passed':True})
            page.set_viewport_size({'width':390,'height':844})
            page.goto(base+'/candidates',wait_until='networkidle')
            overflow=page.evaluate('document.documentElement.scrollWidth > window.innerWidth')
            results.append({'mobile_horizontal_overflow':overflow})
            if overflow or errors:
                raise RuntimeError('Browser rendering errors; inspect the JSON result.')
            print('PASS: normal-origin sign-in, core read views and mobile overflow check. This is not full workflow E2E.')
        finally:
            try:
                if page.locator('#logout').count():
                    page.locator('#logout').click()
                    page.wait_for_url(base+'/login',timeout=5000)
            except Exception:
                errors.append('Logout could not be confirmed; revoke the test session from administration.')
            browser.close()
            report={'method':'normal-origin Playwright smoke','routes':results,'page_errors':errors}
            if args.output:
                args.output.write_text(json.dumps(report,indent=2))
            else:
                print(json.dumps(report,indent=2))

if __name__=='__main__':main()
