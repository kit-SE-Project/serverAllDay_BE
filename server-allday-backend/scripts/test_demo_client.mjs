import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
const source = await readFile(new URL('../docs/clients/demo-api.js', import.meta.url), 'utf8');
const { createDemoApi } = await import('data:text/javascript;base64,' + Buffer.from(source).toString('base64'));
const json = (body, status = 200) => new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });
let refreshCalls = 0, finishRefresh;
globalThis.fetch = async (url, options) => {
  const path = new URL(url).pathname;
  if (path === '/formLogin') return json({ accessToken: 'old', refreshToken: 'refresh-old' });
  if (path === '/mypage') return json({ nickname: 'test' });
  if (path === '/logoutProc') return json({ loggedOut: true });
  if (path === '/refresh') {
    refreshCalls++;
    return new Promise(resolve => { finishRefresh = () => resolve(json({ accessToken: 'new', refreshToken: 'refresh-new' })); });
  }
  return options.headers.Authorization === 'Bearer old' ? json({ message: 'expired' }, 401) : json({ ok: true });
};
const api = createDemoApi('http://test.invalid');
await api.login('test', 'test');
const first = api.request('/a'), second = api.request('/b');
for (let i = 0; i < 100 && !finishRefresh; i++) await Promise.resolve();
assert.equal(refreshCalls, 1);
finishRefresh();
assert.deepEqual(await Promise.all([first, second]), [{ ok: true }, { ok: true }]);
await api.login('test', 'test');
finishRefresh = null;
const late = api.request('/c');
const rejected = assert.rejects(late, /로그인 상태가 변경/);
for (let i = 0; i < 100 && !finishRefresh; i++) await Promise.resolve();
await api.logout();
finishRefresh();
await rejected;
await assert.rejects(api.request('/a'), /로그인이 필요/);
console.log('프론트 연결 helper 검증: 동시 갱신 1회, 로그아웃 후 늦은 갱신 차단 통과');

let deletes=0;
globalThis.fetch=async (url,options)=>{
 const path=new URL(url).pathname;
 if(path==='/formLogin')return json({accessToken:'admin-access',refreshToken:'admin-refresh'});
 if(path==='/mypage')return json({roles:['ROLE_ADMIN']});
 assert.equal(path,'/api/v1/admin/servers/1');assert.equal(options.method,'DELETE');
 assert.equal(options.headers['Idempotency-Key'],'delete-original-key');
 assert.deepEqual(JSON.parse(options.body),{expectedVersion:3,reason:'운영 종료'});deletes++;
 return new Response(null,{status:204});
};
const adminApi=createDemoApi('http://test.invalid');await adminApi.login('admin','test');
assert.equal(await adminApi.deleteServer(1,3,'운영 종료','delete-original-key'),null);
assert.equal(await adminApi.deleteServer(1,3,'운영 종료','delete-original-key'),null);assert.equal(deletes,2);
console.log('프론트 삭제 helper 검증: 204 빈 본문 처리와 동일 멱등 키 재전송 통과');
