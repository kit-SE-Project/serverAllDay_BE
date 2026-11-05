// Register exactly one approved four-minute console-policy check through the UI.
const fs = require('node:fs'), path = require('node:path'), cp = require('node:child_process');
const { chromium } = require(process.env.PLAYWRIGHT_MODULE_PATH || 'C:/Users/user/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright');
const root = path.resolve(__dirname, '../..'), out = path.join(root, 'docs/evidence/console-lifecycle-2026-11-04');
const local = path.join(root, '.local/windows-main/console-lifecycle');
const read = file => JSON.parse(fs.readFileSync(file, 'utf8').replace(/^\uFEFF/, ''));
const planFile = path.join(out, 'reservation.json'), purpose = '[CONSOLE POLICY CHECK 2026-11-04] Shell open during automatic VM lifecycle';
const check = (condition, message) => { if (!condition) throw new Error(message); };
const save = value => { fs.mkdirSync(out, { recursive: true }); fs.writeFileSync(planFile, JSON.stringify(value, null, 2)); };
const seoul = millis => new Date(millis + 9 * 3600000).toISOString();
function shell() {
  const state = read(path.join(local, 'shell-status.json'));
  check(state.connected && Date.now() - Date.parse(state.lastCheckedAt) < 15000, 'The diagnostic PVE Shell is not connected');
  return state;
}
(async () => {
  check(process.argv.includes('--execute'), 'Use --execute for the approved test');
  if (fs.existsSync(planFile) && read(planFile).registered) { console.log(JSON.stringify(read(planFile))); return; }
  const guard = cp.execFileSync(path.join(root, '.local/windows-dev/python/Scripts/python.exe'), ['-B', '-X', 'utf8', '-c',
    "import sys,json;sys.path.insert(0,'tools/windows');import operator_monitor as m;s=m.collect();assert s['database']['ok'] and not s['database']['rentals'],'Existing rentals must not be touched';assert not any(o['status'] in ('PENDING','RUNNING') for o in s['local']['operations']);assert s['helper']['ownerRentalId'] is None and not s['helper']['accessEnabled'];print(json.dumps({'idle':True}))"], { cwd: root, encoding: 'utf8', windowsHide: true });
  check(JSON.parse(guard).idle, 'C is not idle');
  const held = shell(), account = read(path.join(root, '.local/windows-main/operator-accounts.json')).student2;
  const browser = await chromium.launch({ executablePath: 'C:/Program Files/Google/Chrome/Application/chrome.exe', headless: true });
  let pair;
  try {
    const page = await browser.newPage({ viewport: { width: 1440, height: 1100 } });
    await page.goto('http://127.0.0.1:3000/', { waitUntil: 'domcontentloaded' });
    await page.getByRole('textbox', { name: '아이디', exact: true }).fill(account.username);
    await page.getByLabel('비밀번호', { exact: true }).fill(account.password);
    const login = page.waitForResponse(r => r.url().endsWith('/formLogin') && r.request().method() === 'POST');
    await page.getByRole('button', { name: '로그인', exact: true }).click();
    const logged = await login; check(logged.ok(), 'Student login failed'); pair = await logged.json();
    const response = await fetch('http://127.0.0.1:18082/api/v1/rentals', { headers: { Authorization: 'Bearer ' + pair.accessToken } });
    check(response.ok, 'Cannot reconcile previous test');
    const data = await response.json(), rentals = Array.isArray(data) ? data : data.items;
    const previous = rentals.find(r => r.purpose === purpose);
    if (previous) {
      const priorResponse = await fetch(`http://127.0.0.1:18082/api/v1/rentals/${previous.id}`, { headers: { Authorization: 'Bearer ' + pair.accessToken } });
      check(priorResponse.ok, 'Cannot read the previous test');
      const prior = await priorResponse.json();
      save({ registered: true, rentalId: previous.id, memberId: account.memberId, account: 'student2', serverId: 57,
        requestedStart: prior.contractStart, requestedEnd: prior.contractEnd, reconciled: true, shellUpid: held.upid });
      console.log(JSON.stringify({ reconciledRentalId: previous.id })); return;
    }
    await page.getByRole('button', { name: '로그아웃', exact: true }).waitFor();
    await page.getByText('서버 대여', { exact: true }).first().click();
    await page.getByRole('button', { name: '대여하기', exact: true }).click();
    await page.getByRole('button', { name: '대여하기', exact: true }).click();
    await page.getByRole('radio', { name: '테스트용 시간 직접 지정', exact: true }).click();
    const start = Math.ceil(Date.now() / 60000) * 60000 + 120000, end = start + 240000;
    await page.getByLabel('대여 날짜', { exact: true }).fill(seoul(start).slice(0, 10));
    await page.getByLabel('대여 시간', { exact: true }).fill(seoul(start).slice(11, 16));
    await page.getByLabel('반납 날짜', { exact: true }).fill(seoul(end).slice(0, 10));
    await page.getByLabel('반납 시간', { exact: true }).fill(seoul(end).slice(11, 16));
    await page.getByLabel('사용 용도', { exact: true }).fill(purpose);
    check(shell().upid === held.upid, 'Diagnostic Shell changed before reservation');
    const plan = { account: 'student2', memberId: account.memberId, serverId: 57, purpose, registered: false,
      requestedStart: new Date(start).toISOString(), requestedEnd: new Date(end).toISOString(),
      shellUpid: held.upid, shellConnectedAt: held.connectedAt, viaFrontend: true };
    save(plan);
    const created = page.waitForResponse(r => new URL(r.url()).pathname === '/api/v1/rentals' && r.request().method() === 'POST');
    await page.getByTestId('confirm-reservation').click();
    const result = await created; check(result.status() === 201, 'Reservation was refused');
    const createdRental = await result.json(); check(Number.isSafeInteger(createdRental.id), 'Missing rental ID');
    Object.assign(plan, { registered: true, rentalId: createdRental.id, createdAt: new Date().toISOString() }); save(plan);
    const detailResponse = await fetch(`http://127.0.0.1:18082/api/v1/rentals/${createdRental.id}`, { headers: { Authorization: 'Bearer ' + pair.accessToken } });
    check(detailResponse.ok, 'Cannot verify the created rental');
    const rental = await detailResponse.json();
    check(rental.memberId === account.memberId && rental.serverId === 57, 'Unexpected rental owner');
    plan.ownerVerified = true; save(plan);
    console.log(JSON.stringify(plan));
  } finally {
    if (pair) await fetch('http://127.0.0.1:18082/logoutProc', { method: 'POST', headers: { Authorization: 'Bearer ' + pair.accessToken, 'Content-Type': 'application/json' }, body: JSON.stringify({ refreshToken: pair.refreshToken }) });
    await browser.close();
  }
})().catch(error => { console.error(error.message); process.exit(1); });
