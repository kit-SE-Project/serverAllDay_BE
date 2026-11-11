// Observe the approved test VM through PVE's real noVNC client, view-only.
// Private tickets stay in memory. No guest keystrokes or power commands are sent.
const fs = require('node:fs'), path = require('node:path'), https = require('node:https'), crypto = require('node:crypto');
const { chromium } = require('C:/Users/user/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright');
const root = path.resolve(__dirname, '../..');
const read = file => JSON.parse(fs.readFileSync(file, 'utf8').replace(/^\uFEFF/, ''));
const arg = name => process.argv.find(v => v.startsWith(`--${name}=`))?.slice(name.length + 3);
const local = path.join(root, '.local/windows-main/followup-check-2026-11-05');
const out = path.join(root, 'docs/evidence/followup-check-2026-11-05');
const plan = read(path.join(out, 'reservation.json')), vmid = Number(arg('vmid'));
const session = arg('session') || 'initial';
if (!['initial', 'active'].includes(session)) throw new Error('Unknown observation session');
const evidenceFile = path.join(out, session === 'initial' ? 'vnc-session.json' : 'vnc-session-active.json');
if (fs.existsSync(evidenceFile)) throw new Error('Preserve existing console session evidence');
const until = Date.parse(plan.requestedEnd) + 90000;
if (!process.argv.includes('--execute') || !plan.registered || !Number.isSafeInteger(vmid) || vmid < 10001 || vmid > 10019 || Date.now() >= until) throw new Error('Expected the registered finite test VM');
fs.mkdirSync(local, { recursive: true });
const cfg = read(path.join(root, '.local/windows-main/manager/config.json'));
const credential = read(path.join(root, '.local/windows-main/pve-root.private.json'));
const base = new URL(cfg.proxmox.url), ca = fs.readFileSync(cfg.proxmox.ca_file);
if (base.hostname !== credential.host || credential.username !== 'root') throw new Error('Expected pinned C identity');
const state = { pid: process.pid, rentalId: plan.rentalId, vmid, openedAt: new Date().toISOString(), connected: false, viewOnly: true, guestInputSent: false, samples: [] };
const save = () => { state.lastCheckedAt = new Date().toISOString(); fs.writeFileSync(path.join(local, 'vnc-status.json.tmp'), JSON.stringify(state, null, 2)); fs.renameSync(path.join(local, 'vnc-status.json.tmp'), path.join(local, 'vnc-status.json')); };
function api(route, body, headers = {}) {
  return new Promise((resolve, reject) => {
    const data = new URLSearchParams(body).toString();
    const req = https.request(new URL('/api2/json' + route, base), { method: 'POST', ca, timeout: 10000, headers: { 'Content-Type': 'application/x-www-form-urlencoded', 'Content-Length': Buffer.byteLength(data), ...headers } }, response => {
      // Chromium trusts only this specific leaf public key, obtained through CA-verified HTTPS.
      const cert = new crypto.X509Certificate(response.socket.getPeerCertificate().raw);
      state.tlsVerified = true;
      const spki = crypto.createHash('sha256').update(cert.publicKey.export({ type: 'spki', format: 'der' })).digest('base64');
      let content = ''; response.setEncoding('utf8'); response.on('data', p => content += p);
      response.on('end', () => { try { if (response.statusCode !== 200) throw new Error(); resolve({ data: JSON.parse(content).data, spki }); } catch { reject(new Error('PVE authenticated API request failed')); } });
    });
    req.on('error', () => reject(new Error('PVE pinned HTTPS failed'))); req.on('timeout', () => req.destroy()); req.end(data);
  });
}
(async () => {
  save();
  const auth = await api('/access/ticket', { username: 'root@pam', password: credential.password });
  const browser = await chromium.launch({ executablePath: 'C:/Program Files/Google/Chrome/Application/chrome.exe', headless: true, args: [`--ignore-certificate-errors-spki-list=${auth.spki}`] });
  try {
    const context = await browser.newContext({ viewport: { width: 1200, height: 850 } });
    await context.addCookies([{ name: 'PVEAuthCookie', value: encodeURIComponent(auth.data.ticket), domain: base.hostname, path: '/', secure: true, httpOnly: true, sameSite: 'Lax' }]);
    const page = await context.newPage();
    page.on('response', async response => {
      if (new URL(response.url()).pathname === `/api2/json/nodes/pve01/qemu/${vmid}/vncproxy` && response.ok()) {
        try { state.upid = (await response.json()).data.upid; save(); } catch { state.proxyResponseReadFailed = true; }
      }
    });
    const url = new URL('/', base);
    for (const [key, value] of Object.entries({ console: 'kvm', novnc: 1, vmid, node: 'pve01', resize: 'off', view_only: 1, reconnect: 0 })) url.searchParams.set(key, value);
    await page.goto(url.href, { waitUntil: 'domcontentloaded', timeout: 20000 });
    const ui = async () => page.evaluate(async () => {
      const { default: UI } = await import('/novnc/app.js?ver=1.7.0-1');
      return { connected: UI.connected === true, viewOnly: UI.rfb?.viewOnly === true, canvasCount: document.querySelectorAll('canvas').length };
    });
    while (Date.now() < until && !fs.existsSync(path.join(local, 'stop-vnc'))) {
      const point = { at: new Date().toISOString(), ...await ui() };
      state.connected = point.connected; state.viewOnly = point.viewOnly;
      if (point.connected && !state.connectedAt) {
        if (!point.viewOnly) throw new Error('noVNC must be view-only');
        state.connectedAt = point.at;
        await page.screenshot({ path: path.join(out, session === 'initial' ? 'guest-vnc.png' : 'guest-vnc-active.png') });
      }
      state.samples.push(point); save();
      if (!state.connectedAt && Date.now() - Date.parse(state.openedAt) > 30000) throw new Error('Guest VNC did not authenticate within 30 seconds');
      if (state.connectedAt && !point.connected) { state.disconnectedAt = point.at; break; }
      await new Promise(resolve => setTimeout(resolve, 3000));
    }
  } finally {
    await browser.close();
    state.connected = false; state.closedAt = new Date().toISOString(); save();
    fs.writeFileSync(evidenceFile, JSON.stringify(state, null, 2));
  }
})().catch(error => { state.error = error.message.includes('VNC') ? error.message : 'GUEST_CONSOLE_OBSERVER_FAILED'; save(); process.exitCode = 1; });
