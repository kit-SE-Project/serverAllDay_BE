#!/usr/bin/env node
// 로컬 시험 환경(compose.yaml)에서 SE 로그인 → AllDay SSO 왕복을 확인한다. Node 20 이상.
//   node check-sso.mjs seed    시험 계정 3개 생성(이미 있으면 건너뜀)
//   node check-sso.mjs seed-data  화면 확인용 시험 데이터(대여 카테고리·서버, 게시글) 채우기
//   node check-sso.mjs check   경로·로그인 왕복·권한·로그아웃 확인
// 토큰·쿠키·인증 코드 원문은 출력하지 않는다.

import { spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';

const BASE = (process.env.E2E_BASE ?? 'http://127.0.0.1:3100').replace(/\/$/, '');
const SYSTEM_PASSWORD = process.env.E2E_SYSTEM_ACCOUNT_PASSWORD ?? 'local-e2e-system-account';
const ACCOUNT_PASSWORD = process.env.E2E_ACCOUNT_PASSWORD ?? 'local-e2e-account-password';

const ACCOUNTS = [
  { id: 'e2e-kumoh', nickname: 'e2e금오인', roles: ['ROLE_USER', 'ROLE_KUMOH'], role: 'STUDENT', eligible: true, admin: false },
  { id: 'e2e-admin', nickname: 'e2e관리자', roles: ['ROLE_USER', 'ROLE_KUMOH', 'ROLE_ADMIN'], role: 'ADMIN', eligible: true, admin: true },
  { id: 'e2e-guest', nickname: 'e2e준회원', roles: ['ROLE_USER'], role: 'STUDENT', eligible: false, admin: false },
];

let failures = 0;
function report(ok, label, detail = '') {
  console.log(`${ok ? 'PASS' : 'FAIL'}  ${label}${detail ? `  (${detail})` : ''}`);
  if (!ok) failures++;
  return ok;
}

async function seLogin(id, password) {
  const res = await fetch(`${BASE}/v1/formLogin`, {
    method: 'POST', redirect: 'manual',
    headers: { 'Content-Type': 'application/x-www-form-urlencoded', Origin: BASE },
    body: new URLSearchParams({ username: id, password }),
  });
  if (res.status !== 200) return null;
  const body = await res.json().catch(() => null);
  return body?.accessToken ?? null;
}

function cookie(res, name) {
  const header = res.headers.getSetCookie().find(value => value.startsWith(`${name}=`));
  return header ? header.split(';', 1)[0] : null;
}

// 로컬 compose의 Postgres에서 SQL 한 줄을 실행한다(셸 없이 실행해 Windows에서도 같게 동작).
function seboardSql(statement) {
  const result = spawnSync('docker', ['compose', 'exec', '-T', 'postgres', 'psql', '-U', 'postgres', '-d', 'seboard',
    '-Atq', '-v', 'ON_ERROR_STOP=1', '-c', statement], { cwd: fileURLToPath(new URL('.', import.meta.url)), encoding: 'utf8' });
  if (result.status !== 0) throw new Error(`psql 실패: ${(result.stderr || result.error?.message || '').trim()}`);
  return result.stdout.trim();
}

async function seed() {
  // SE 관리자 API는 허용 IP(ip 표)에서만 열린다. 계정을 만드는 동안만 전체 허용(0.0.0.0)을 넣고 끝나면 지운다.
  const opened = seboardSql("INSERT INTO ip(id, ip_address, ip_type) VALUES (nextval('hibernate_sequence'), '0.0.0.0', 'ADMIN') "
    + 'ON CONFLICT (ip_address) DO NOTHING RETURNING id').match(/^\d+$/m)?.[0];
  try {
    await createAccounts();
  } finally {
    if (opened) seboardSql(`DELETE FROM ip WHERE id = ${Number(opened)}`);
    report(true, `관리자 IP 임시 허용 ${opened ? '해제' : '(이미 있던 값이라 그대로 둠)'}`);
  }
}

async function createAccounts() {
  const token = await seLogin('system', SYSTEM_PASSWORD);
  if (!report(Boolean(token), 'SE 시스템 계정 로그인')) return;
  const auth = { Authorization: `Bearer ${token}`, Origin: BASE };
  const rolesRes = await fetch(`${BASE}/v1/admin/roles`, { headers: auth });
  const roles = rolesRes.ok ? await rolesRes.json() : [];
  const roleId = Object.fromEntries(roles.map(role => [role.name, role.roleId]));
  if (!report(['ROLE_USER', 'ROLE_KUMOH', 'ROLE_ADMIN'].every(name => roleId[name]), 'SE 역할 목록 조회', `HTTP ${rolesRes.status}`)) return;
  for (const account of ACCOUNTS) {
    if (await seLogin(account.id, ACCOUNT_PASSWORD)) {
      report(true, `${account.id} 이미 있음`);
      continue;
    }
    const res = await fetch(`${BASE}/v1/admin/accounts`, {
      method: 'POST',
      headers: { ...auth, 'Content-Type': 'application/json' },
      body: JSON.stringify({ id: account.id, password: ACCOUNT_PASSWORD, name: account.id, nickname: account.nickname,
        roles: account.roles.map(name => roleId[name]) }),
    });
    report(res.ok && Boolean(await seLogin(account.id, ACCOUNT_PASSWORD)),
      `${account.id} 생성 (${account.roles.join(', ')})`, `HTTP ${res.status}`);
  }
}

async function checkRoutes() {
  for (const [path, expected] of [['/', 200], ['/allday/', 200], ['/allday/sso', 200], ['/api/v1/me', 401],
      ['/api/internal/inventory', 401], ['/v1/internal/allday/sso/identity', 404]]) {
    const res = await fetch(BASE + path, { redirect: 'manual' });
    report(res.status === expected, `GET ${path} → ${expected}`, `실제 ${res.status}`);
  }
  const redirect = await fetch(`${BASE}/allday?view=mine`, { redirect: 'manual' });
  report(redirect.status === 308 && redirect.headers.get('location') === '/allday/?view=mine',
    'GET /allday?view=mine → 308 /allday/?view=mine', `${redirect.status} ${redirect.headers.get('location')}`);
}

async function checkAccount(account) {
  const tag = `[${account.id}]`;
  // 1) 대여 웹 로그인 버튼: AllDay가 SSO를 시작하고 SE 중계 화면으로 보낸다.
  const start = await fetch(`${BASE}/api/v1/sso/start`, { redirect: 'manual' });
  const portal = new URL(start.headers.get('location') ?? '/', BASE);
  const flow = cookie(start, 'allday_flow');
  const args = new URLSearchParams(portal.hash.slice(1));
  if (!report(start.status === 303 && portal.pathname === '/allday/sso' && flow && args.get('state') && args.get('code_challenge'),
    `${tag} SSO 시작 → /allday/sso`, `HTTP ${start.status}`)) return;
  // 2) SE 로그인(브라우저의 SE 로그인 상태에 해당)
  const token = await seLogin(account.id, ACCOUNT_PASSWORD);
  if (!report(Boolean(token), `${tag} SE 로그인`)) return;
  // 3) /allday/sso 화면이 하는 일: SE에 일회용 코드와 콜백 주소를 받는다.
  const authorize = await fetch(`${BASE}/v1/allday/sso/authorize`, {
    method: 'POST',
    headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json', Origin: BASE },
    body: JSON.stringify({ state: args.get('state'), codeChallenge: args.get('code_challenge') }),
  });
  const callbackUrl = authorize.ok ? (await authorize.json()).callbackUrl : null;
  if (!report(typeof callbackUrl === 'string' && callbackUrl.startsWith(`${BASE}/api/v1/sso/callback?`),
    `${tag} SE 코드 발급`, `HTTP ${authorize.status}`)) return;
  // 4) 콜백: AllDay가 클러스터 내부 주소로 SE와 코드를 교환하고 세션을 만든다.
  const callback = await fetch(callbackUrl, { redirect: 'manual', headers: { Cookie: flow } });
  const session = cookie(callback, 'allday_session');
  const location = callback.headers.get('location');
  if (!report(callback.status === 303 && location === `${BASE}/allday/` && session,
    `${tag} 콜백 → /allday/`, `HTTP ${callback.status}, ${location}`)) return;
  // 5) 세션·역할·권한
  const meRes = await fetch(`${BASE}/api/v1/me`, { headers: { Cookie: session } });
  const me = meRes.ok ? await meRes.json() : {};
  report(meRes.status === 200 && me.memberId > 0 && me.role === account.role && me.rentalEligible === account.eligible,
    `${tag} /api/v1/me`, `HTTP ${meRes.status}, role=${me.role}, rentalEligible=${me.rentalEligible}`);
  const profile = await fetch(`${BASE}/api/v1/sso/profile`, { headers: { Cookie: session } });
  report(profile.status === 200, `${tag} /api/v1/sso/profile`, `HTTP ${profile.status}`);
  const admin = await fetch(`${BASE}/api/v1/admin/categories`, { headers: { Cookie: session } });
  report(admin.status === (account.admin ? 200 : 403), `${tag} 관리자 API ${account.admin ? '허용' : '거부'}`, `HTTP ${admin.status}`);
  // 6) 로그아웃
  const logout = await fetch(`${BASE}/api/v1/sso/logout`, { method: 'POST', headers: { Cookie: session, Origin: BASE } });
  const after = await fetch(`${BASE}/api/v1/me`, { headers: { Cookie: session } });
  report(logout.status === 204 && after.status === 401, `${tag} 로그아웃 후 /api/v1/me → 401`,
    `logout ${logout.status}, me ${after.status}`);
}

// 브라우저 로그인과 같은 SSO 흐름으로 AllDay 세션 쿠키와 SE 토큰을 얻는다(seed-data용).
async function allDaySession(account) {
  const start = await fetch(`${BASE}/api/v1/sso/start`, { redirect: 'manual' });
  const args = new URLSearchParams(new URL(start.headers.get('location') ?? '/', BASE).hash.slice(1));
  const token = await seLogin(account.id, ACCOUNT_PASSWORD);
  if (!token) throw new Error(`${account.id} SE 로그인 실패 — 먼저 seed를 실행하세요.`);
  const authorize = await fetch(`${BASE}/v1/allday/sso/authorize`, {
    method: 'POST', headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json', Origin: BASE },
    body: JSON.stringify({ state: args.get('state'), codeChallenge: args.get('code_challenge') }),
  });
  const callback = await fetch((await authorize.json()).callbackUrl, { redirect: 'manual', headers: { Cookie: cookie(start, 'allday_flow') } });
  const session = cookie(callback, 'allday_session');
  if (!session) throw new Error(`${account.id} AllDay 세션 생성 실패 (HTTP ${callback.status})`);
  return { session, token };
}

// 이름에 "(로컬 시험)"을 붙여 실제 장비와 헷갈리지 않게 한다. IP·접속 주소는 가짜 값이다.
const CATEGORIES = [
  { key: 'gpu', name: 'GPU 서버 (로컬 시험)', description: '로컬 시험용 예시 데이터입니다. 실제 장비가 아닙니다.' },
  { key: 'main', name: '실제 대여 서버 (로컬 시험)', description: '팀 main 환경의 C 대여 서버와 같은 사양으로 만든 시험 데이터입니다.' },
];
const SERVERS = [
  { n: 1, category: 'gpu', displayName: 'GPU 서버 1 (로컬 시험)', nodeName: 'e2e-gpu-01', cpuModel: 'Intel Xeon (시험 예시)', memoryGb: 128, gpuModel: 'NVIDIA RTX 3090 (시험 예시)', gpuEnabled: true },
  { n: 2, category: 'gpu', displayName: 'GPU 서버 2 (로컬 시험)', nodeName: 'e2e-gpu-02', cpuModel: 'Intel Xeon (시험 예시)', memoryGb: 128, gpuModel: 'NVIDIA RTX 3090 (시험 예시)', gpuEnabled: true },
  { n: 3, category: 'main', displayName: 'C 대여 서버 (로컬 시험)', nodeName: 'e2e-pve01', cpuModel: '1 vCPU (Intel i5-11500)', memoryGb: 2, gpuModel: 'GPU 미사용', gpuEnabled: false },
];
const POSTS = [
  { board: 'notice', author: 'e2e-admin', title: '[로컬 시험] 서버 대여 시험 안내', contents: '로컬 SSO 통합 시험용 공지입니다. 상단 메뉴의 서버 대여에서 로그인 흐름을 확인하세요.' },
  { board: 'freeboard', author: 'e2e-kumoh', title: '[로컬 시험] 자유게시판 예시 글 1', contents: '게시판 목록이 DB에서 불러와지는지 확인하는 글입니다.' },
  { board: 'freeboard', author: 'e2e-kumoh', title: '[로컬 시험] 자유게시판 예시 글 2', contents: '두 번째 예시 글입니다.' },
];

async function seedData() {
  const admin = ACCOUNTS.find(account => account.admin);
  const { session } = await allDaySession(admin);
  const headers = { Cookie: session, Origin: BASE, 'Content-Type': 'application/json' };
  const call = async (method, path, body, idempotent = false) => {
    const res = await fetch(BASE + path, { method, body: body && JSON.stringify(body),
      headers: idempotent ? { ...headers, 'Idempotency-Key': crypto.randomUUID() } : headers });
    const text = await res.text();
    if (!res.ok) throw new Error(`${method} ${path} → HTTP ${res.status} ${text.slice(0, 200)}`);
    return text ? JSON.parse(text) : null;
  };
  const servers = async () => call('GET', '/api/v1/admin/servers');

  const categoryId = {};
  const existingCategories = await call('GET', '/api/v1/admin/categories');
  for (const category of CATEGORIES) {
    const found = existingCategories.find(row => row.name === category.name);
    categoryId[category.key] = found?.id ?? (await call('POST', '/api/v1/admin/categories',
      { name: category.name, description: category.description }, true)).id;
    report(Boolean(categoryId[category.key]), `대여 카테고리 ${found ? '이미 있음' : '생성'}: ${category.name}`);
  }

  for (const server of SERVERS) {
    let row = (await servers()).find(item => item.nodeName === server.nodeName);
    const existed = Boolean(row);
    if (!row) {
      await call('POST', '/api/v1/admin/servers', { categoryId: categoryId[server.category], displayName: server.displayName,
        nodeName: server.nodeName, cpuModel: server.cpuModel, memoryGb: server.memoryGb, gpuModel: server.gpuModel, gpuEnabled: server.gpuEnabled }, true);
      row = (await servers()).find(item => item.nodeName === server.nodeName);
    }
    if (row.vmidStart == null) {
      await call('PATCH', `/api/v1/admin/servers/${row.id}/configuration`, { expectedVersion: row.version,
        vmSubnet: `10.77.${server.n}.0/24`, ipPoolStart: `10.77.${server.n}.10`, ipPoolEnd: `10.77.${server.n}.100`,
        vmidStart: 20000 + server.n * 100, vmidEnd: 20099 + server.n * 100, gpuEnabled: server.gpuEnabled,
        gpuMappingRef: server.gpuEnabled ? `E2E-GPU-${server.n}` : null, publicSshHost: 'local-e2e.invalid',
        publicSshPort: 2200 + server.n, reason: '로컬 시험 데이터' });
      row = (await servers()).find(item => item.nodeName === server.nodeName);
    }
    if (row.activeTemplateVersionId == null) {
      await call('POST', `/api/v1/admin/servers/${row.id}/templates`, { templateVmid: 10000 + server.n,
        imageHash: 'LOCAL-E2E-IMAGE', driverVersion: 'LOCAL-E2E-DRIVER', expectedVersion: row.version, reason: '로컬 시험 데이터' }, true);
      row = (await servers()).find(item => item.nodeName === server.nodeName);
    }
    if (row.status !== 'AVAILABLE') {
      await call('PATCH', `/api/v1/admin/servers/${row.id}/status`, { expectedVersion: row.version, status: 'AVAILABLE', reason: '로컬 시험 데이터' });
    }
    report(true, `대여 서버 ${existed ? '이미 있음' : '등록'}: ${server.displayName}`);
  }

  if (Number(seboardSql('SELECT count(*) FROM posts')) > 0) {
    report(true, '게시글이 이미 있어 건너뜀');
  } else {
    const menus = await (await fetch(`${BASE}/v1/menu`)).json();
    for (const post of POSTS) {
      const categoryIdOfBoard = menus.find(menu => menu.urlId === post.board)?.subMenu?.[0]?.menuId;
      const token = await seLogin(post.author, ACCOUNT_PASSWORD);
      const res = await fetch(`${BASE}/v1/posts`, {
        method: 'POST', headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json', Origin: BASE },
        body: JSON.stringify({ title: post.title, contents: post.contents, attachmentIds: [], categoryId: categoryIdOfBoard,
          pined: false, exposeOption: { name: 'PUBLIC', password: '' }, isAnonymous: false, anonymous: false }),
      });
      report(res.ok, `게시글 작성(${post.board}, ${post.author}): ${post.title}`, `HTTP ${res.status}`);
    }
  }

  // 학생 화면에서 실제로 불러와지는지 확인
  const student = await allDaySession(ACCOUNTS[0]);
  for (const path of ['/api/v1/categories', '/api/v1/servers']) {
    const res = await fetch(BASE + path, { headers: { Cookie: student.session } });
    const rows = res.ok ? await res.json() : [];
    report(res.ok && rows.length > 0, `${ACCOUNTS[0].id}로 ${path} 조회`, `HTTP ${res.status}, ${rows.length}건`);
  }
}

const command = process.argv[2];
if (command === 'seed') {
  await seed();
} else if (command === 'seed-data') {
  await seedData();
} else if (command === 'check') {
  await checkRoutes();
  for (const account of ACCOUNTS) await checkAccount(account);
} else {
  console.log('사용법: node check-sso.mjs seed | seed-data | check');
  process.exit(2);
}
console.log(failures ? `\n실패 ${failures}건` : '\n모두 통과');
process.exit(failures ? 1 : 0);
