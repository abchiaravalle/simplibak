// SimpliSafe Auth0 PKCE login via HEADED Playwright — captures the redirect ?code=
// for the SimpliBak re-auth flow (exchange code+verifier at /api/auth/setup-tokens).
//
// Prereqs (on the Hermes Mac host):
//   cd /tmp/ss-auth && npm init -y && npm i -D playwright && npx playwright install chromium
//   # generate matched verifier + auth URL with the bachya helper FIRST, into:
//   #   /tmp/ss-auth/verifier.txt   and   /tmp/ss-auth/authurl.txt
// Run:
//   cd /tmp/ss-auth && SS_EMAIL='...' SS_PASSWORD='...' node simplisafe_playwright_login.js
// Hand-off for the SMS/email MFA code: when /tmp/ss-auth/stage.txt == 'MFA_READY',
//   get the 6-digit code (pull it straight from iMessage on the Mac — see PITFALL 8 —
//   or ask the human), then `printf '123456' > /tmp/ss-auth/code.txt` and it submits.
//   The loop CONSUMES code.txt each attempt; on a rejected code stage.txt flips to
//   'MFA_RETRY' and the script clicks Resend, so just drop a fresh code in again.
// On success the captured authorization code lands in /tmp/ss-auth/result.txt
//   and stage.txt == 'DONE'. Screenshots stream to /tmp/ss-auth/shots/.
//
// LOAD-BEARING PITFALLS (each cost a failed run 2026-06-20):
//  1. SimpliSafe Auth0 is a STRICT two-step flow: email page (/u/login/identifier)
//     -> Continue -> password page (/u/login/password) -> Continue -> MFA.
//     A hidden <input type=password> EXISTS in the DOM on the EMAIL page, so a naive
//     "fill any password selector" call HANGS forever on isVisible/fill retries.
//     -> Only fill fields that are actually VISIBLE (isVisible guard), one step at a time.
//  2. Clicking the "Continue" button by text/selector silently DOES NOT submit the
//     Auth0 form (button._button-login-id et al. didn't register). -> PRESS ENTER on
//     the focused input instead; it submits reliably. Keep a force-click fallback.
//  3. The redirect to com.simplisafe.mobile://...callback?code=XXXX usually ABORTS the
//     navigation (custom scheme), so listen on BOTH 'framenavigated' AND 'request'
//     to grab the ?code= before the page errors with "can't open page" (expected).
//  4. MFA branch: real accounts often land on /u/mfa-sms-challenge (SMS code) directly.
//     If instead it's /u/mfa-webauthn-* (passkey/TouchID), click "Try another method"
//     and pick email/SMS — TouchID won't work for a remote/headed automated login.
//  5. THE OTP INPUT IS id="code" WITH AN OVERLAPPING <label for="code">. A plain
//     loc.click() on it TIMES OUT ("<label ...> intercepts pointer events", 50 retries).
//     -> Use inp.focus() (no pointer event), NOT click(), to put the cursor in it.
//  6. THE OTP FIELD IS A REACT CONTROLLED INPUT. locator.fill(code) sets the DOM value
//     but React's state stays empty, so Continue submits an EMPTY field -> error
//     "Please enter a code". -> Type per-character with pressSequentially(code,{delay:70})
//     so React's onChange fires, THEN read inp.inputValue() and ONLY submit if it
//     equals the code. Never click Continue on an unverified field.
//  7. SimpliSafe REUSES the same SMS code within a short window and BURNS it after a few
//     submit attempts -> "The code you entered is invalid." Empty-field submits (pitfall 6)
//     count as failed attempts and kill the code. On rejection click "Resend" and use a
//     GENUINELY new code (a fresh login attempt triggers a fresh SMS; compare timestamps).
//  8. The MFA code arrives as an SMS/email from SimpliSafe. Drop it into the code file
//     (printf '123456' > $SS_DIR/code.txt) when stage.txt == 'MFA_READY'. On macOS you
//     can read the SMS straight from Messages.app instead of copying by hand, e.g. by
//     querying ~/Library/Messages/chat.db for the latest "SimpliSafe verification" text.
//     Take the NEWEST code whose timestamp is AFTER this login attempt started.

const { chromium } = require('playwright');
const fs = require('fs');

const BASE = process.env.SS_DIR || '/tmp/ss-auth';
const AUTH_URL = fs.readFileSync(`${BASE}/authurl.txt`, 'utf8').trim();
const EMAIL = process.env.SS_EMAIL;
const PASSWORD = process.env.SS_PASSWORD;
const SHOTS = `${BASE}/shots`;
fs.mkdirSync(SHOTS, { recursive: true });

const log = (m) => { const s = `[${new Date().toISOString()}] ${m}`; console.log(s); fs.appendFileSync(`${BASE}/flow.log`, s + '\n'); };

async function fillVisible(page, selectors, value, label) {
  for (const sel of selectors) {
    const loc = page.locator(sel).first();
    try {
      if (await loc.isVisible({ timeout: 1500 })) { await loc.click(); await loc.fill(value); log(`filled ${label} via ${sel}`); return loc; }
    } catch (e) {}
  }
  log(`could NOT fill ${label}`);
  return null;
}
async function clickAny(page, selectors, label) {
  for (const sel of selectors) {
    const loc = page.locator(sel).first();
    try { if (await loc.isVisible({ timeout: 1200 })) { await loc.click({ force: true }); log(`clicked ${label} via ${sel}`); return true; } } catch (e) {}
  }
  return false;
}

(async () => {
  const browser = await chromium.launch({ headless: false });
  const page = await (await browser.newContext()).newPage();
  let captured = null;
  const grab = (u, src) => {
    if (u && u.includes('com.simplisafe.mobile') && u.includes('code=')) {
      const m = u.match(/code=([^&]+)/);
      if (m && !captured) { captured = m[1]; fs.writeFileSync(`${BASE}/result.txt`, captured); log('CAPTURED CODE (' + src + '): ' + captured); }
    }
  };
  page.on('framenavigated', (f) => grab(f.url(), 'nav'));
  page.on('request', (req) => grab(req.url(), 'req'));

  await page.goto(AUTH_URL, { waitUntil: 'domcontentloaded' }).catch(e => log('goto warn: ' + e.message));
  await page.waitForTimeout(2500);
  await page.screenshot({ path: `${SHOTS}/01-landing.png` });

  // STEP 1 email -> Enter
  const emailEl = await fillVisible(page, ['input#username', 'input[name=username]', 'input[type=email]'], EMAIL, 'email');
  if (emailEl) { await emailEl.press('Enter'); log('pressed Enter on email'); }
  await page.waitForTimeout(2000);
  if (page.url().includes('identifier')) await clickAny(page, ['button[type=submit]', 'button:has-text("Continue")', 'button[value="default"]'], 'continue-email');
  await page.waitForLoadState('networkidle').catch(()=>{});
  await page.waitForTimeout(3000);
  await page.screenshot({ path: `${SHOTS}/03-after-email.png` });
  log('URL after email: ' + page.url());

  // STEP 2 password -> Enter
  let pwEl = await fillVisible(page, ['input#password', 'input[name=password]', 'input[type=password]'], PASSWORD, 'password');
  if (!pwEl) { await page.waitForTimeout(2500); pwEl = await fillVisible(page, ['input#password', 'input[name=password]', 'input[type=password]'], PASSWORD, 'password-retry'); }
  if (pwEl) { await pwEl.press('Enter'); log('pressed Enter on password'); }
  await page.waitForTimeout(2000);
  if (page.url().includes('password')) await clickAny(page, ['button[type=submit]', 'button:has-text("Continue")', 'button[value="default"]'], 'continue-password');
  await page.waitForLoadState('networkidle').catch(()=>{});
  await page.waitForTimeout(4000);
  await page.screenshot({ path: `${SHOTS}/05-after-password.png` });
  log('URL after password: ' + page.url());

  // STEP 3 MFA — handle webauthn by switching method
  if (page.url().includes('webauthn') || page.url().includes('passkey')) {
    await clickAny(page, ['a:has-text("Try another method")', 'button:has-text("Try another method")', 'text=Try another method'], 'try-another');
    await page.waitForTimeout(3000);
    await clickAny(page, ['text=/one-time code/i', 'text=/email/i', 'text=/SMS/i', 'text=/text/i'], 'pick-otp');
    await page.waitForTimeout(1500);
    await clickAny(page, ['button:has-text("Continue")', 'button[type=submit]'], 'otp-continue');
    await page.waitForTimeout(3000);
  }

  fs.writeFileSync(`${BASE}/stage.txt`, 'MFA_READY');
  log('STAGE: MFA_READY — waiting for code.txt (up to 15 min)');

  const deadline = Date.now() + 15 * 60 * 1000;
  while (Date.now() < deadline) {
    if (captured) break;
    await page.screenshot({ path: `${SHOTS}/mfa-current.png` }).catch(()=>{});
    if (fs.existsSync(`${BASE}/code.txt`)) {
      const code = fs.readFileSync(`${BASE}/code.txt`, 'utf8').trim();
      fs.unlinkSync(`${BASE}/code.txt`); // CONSUME so a fresh code can be dropped on retry
      if (code && /^\d{4,8}$/.test(code)) {
        log('got code: ' + code);
        // locate the OTP input (id="code"); use count()>0, do NOT gate on isVisible+click
        let inp = null;
        for (const sel of ['#code', 'input#code', 'input[name=code]', 'input[placeholder*="code" i]', 'input[type=text]:not([readonly])']) {
          const loc = page.locator(sel).first();
          try { if (await loc.count() > 0) { inp = loc; log('otp input via ' + sel); break; } } catch (e) {}
        }
        if (inp) {
          await inp.focus().catch(()=>{});            // focus() avoids <label for=code> pointer interception (pitfall 5)
          await inp.fill('').catch(()=>{});
          await inp.pressSequentially(code, { delay: 70 }); // per-char so React onChange fires (pitfall 6)
          const val = await inp.inputValue().catch(()=> '');
          log('otp field value now: "' + val + '"');
          await page.screenshot({ path: `${SHOTS}/06-otp.png` });
          if (val.replace(/\s/g,'') === code) {         // ONLY submit when the field truly holds the code
            try { await page.getByRole('button', { name: /continue/i }).first().click(); log('clicked Continue'); }
            catch (e) { await clickAny(page, ['button[type=submit]', 'button:has-text("Continue")', 'button:has-text("Verify")'], 'submit-otp'); }
            await page.waitForTimeout(6000);
            await page.screenshot({ path: `${SHOTS}/07-after-otp.png` });
            log('URL after OTP: ' + page.url());
            try { await page.getByRole('button', { name: /accept|allow|continue/i }).first().click({ timeout: 2500 }); log('clicked consent'); } catch (e) {}
            await page.waitForTimeout(3000);
            if (!page.url().includes('mfa') && !captured) {
              log('left MFA page — URL: ' + page.url());
            } else if (page.url().includes('mfa')) {
              log('STILL on MFA — code rejected; clicking Resend for a fresh code (pitfall 7)');
              try { await page.getByText(/resend/i).first().click({ timeout: 3000 }); log('clicked Resend'); }
              catch (e) { log('resend click failed: ' + e.message); }
              await page.waitForTimeout(2000);
              fs.writeFileSync(`${BASE}/stage.txt`, 'MFA_RETRY');
            }
          } else {
            log('field value mismatch — NOT submitting; waiting for fresh code');
            fs.writeFileSync(`${BASE}/stage.txt`, 'MFA_RETRY');
          }
        } else {
          log('OTP input not found this pass');
        }
      }
    }
    await page.waitForTimeout(2500);
  }

  fs.writeFileSync(`${BASE}/stage.txt`, captured ? 'DONE' : 'TIMEOUT');
  await page.screenshot({ path: `${SHOTS}/99-final.png` });
  await page.waitForTimeout(1500);
  await browser.close();
})();
