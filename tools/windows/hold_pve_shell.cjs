// Hold an authenticated PVE Shell for the approved lifecycle check. No terminal
// keystrokes or shell commands are sent; only login and protocol keepalives.
const fs = require('node:fs'), path = require('node:path'), https = require('node:https');
const root = path.resolve(__dirname, '../..');
const read = file => JSON.parse(fs.readFileSync(file, 'utf8').replace(/^\uFEFF/, ''));
const option = name => process.argv.find(value => value.startsWith(`--${name}=`))?.slice(name.length + 3);
if (!process.argv.includes('--execute')) throw new Error('Use --execute for the approved real-console check');
const until = Date.parse(option('until'));
if (!(until > Date.now() && until < Date.now() + 20 * 60000)) throw new Error('Expected a deadline within 20 minutes');
const local = path.join(root, '.local/windows-main/console-lifecycle'); fs.mkdirSync(local, { recursive: true });
const statusFile = path.join(local, 'shell-status.json'), stopFile = path.join(local, 'stop-shell');
if (fs.existsSync(stopFile)) fs.unlinkSync(stopFile);
const cfg = read(path.join(root, '.local/windows-main/manager/config.json'));
const credential = read(path.join(root, '.local/windows-main/pve-root.private.json'));
const base = new URL(cfg.proxmox.url), ca = fs.readFileSync(cfg.proxmox.ca_file);
if (base.hostname !== credential.host || credential.username !== 'root' || !credential.password) throw new Error('Expected private C root password configuration');
const WebSocket = require(require.resolve('ws', { paths: [path.join(root, '../serverAllDay_FE')] }));
const state = { pid: process.pid, openedAt: new Date().toISOString(), connected: false, terminalCommandsSent: false };
function save() { state.lastCheckedAt = new Date().toISOString(); fs.writeFileSync(statusFile + '.tmp', JSON.stringify(state, null, 2)); fs.renameSync(statusFile + '.tmp', statusFile); }
function api(route, body, headers = {}) {
  return new Promise((resolve, reject) => {
    const data = new URLSearchParams(body).toString();
    const req = https.request(new URL('/api2/json' + route, base), { method: 'POST', ca, timeout: 10000,
      headers: { 'Content-Type': 'application/x-www-form-urlencoded', 'Content-Length': Buffer.byteLength(data), ...headers } }, response => {
      let result = ''; response.setEncoding('utf8'); response.on('data', part => { result += part; });
      response.on('end', () => { try { if (response.statusCode !== 200) throw new Error(`PVE request failed: ${response.statusCode}`); resolve(JSON.parse(result).data); } catch { reject(new Error('PVE session request failed')); } });
    });
    req.on('error', () => reject(new Error('PVE HTTPS connection failed'))); req.on('timeout', () => req.destroy()); req.end(data);
  });
}
(async () => {
  save();
  const auth = await api('/access/ticket', { username: 'root@pam', password: credential.password });
  const headers = { Cookie: `PVEAuthCookie=${encodeURIComponent(auth.ticket)}`, CSRFPreventionToken: auth.CSRFPreventionToken };
  const terminal = await api('/nodes/pve01/termproxy', {}, headers);
  state.upid = terminal.upid; save();
  const url = new URL('/api2/json/nodes/pve01/vncwebsocket', base); url.protocol = 'wss:';
  url.searchParams.set('port', terminal.port); url.searchParams.set('vncticket', terminal.ticket);
  const socket = new WebSocket(url, 'binary', { ca, headers });
  let timer;
  socket.on('open', () => socket.send(`${terminal.user}:${terminal.ticket}\n`));
  socket.on('message', data => {
    if (!state.connected && Buffer.from(data).subarray(0, 2).toString() === 'OK') {
      state.connected = true; state.connectedAt = new Date().toISOString(); save();
    }
  });
  socket.on('error', () => { state.error = 'PVE_WEBSOCKET_ERROR'; save(); socket.close(); });
  socket.on('close', () => { clearInterval(timer); state.connected = false; state.closedAt = new Date().toISOString(); save(); process.exit(state.error ? 1 : 0); });
  const close = () => { socket.close(); setTimeout(() => socket.terminate(), 1500); };
  process.on('SIGTERM', close); process.on('SIGINT', close);
  timer = setInterval(() => {
    if (Date.now() >= until || fs.existsSync(stopFile)) return close();
    if (!state.connected && Date.now() - Date.parse(state.openedAt) > 20000) { state.error = 'PVE_CONSOLE_AUTH_TIMEOUT'; save(); return close(); }
    if (state.connected && socket.readyState === WebSocket.OPEN) socket.send('2');
    save();
  }, 5000);
})().catch(() => { state.error = 'PVE_SHELL_SESSION_FAILED'; save(); process.exit(1); });
