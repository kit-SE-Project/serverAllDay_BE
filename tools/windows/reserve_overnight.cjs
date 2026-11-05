// Register the requested overnight test using the actual frontend, without time overrides.
const {chromium}=require(process.env.PLAYWRIGHT_MODULE_PATH||'playwright');
const fs=require('node:fs');const path=require('node:path');
const ROOT=path.resolve(__dirname,'../..');
const OUT=path.join(ROOT,'docs/evidence/overnight-reservations-2026-11-04');
const accounts=JSON.parse(fs.readFileSync(path.join(ROOT,'.local/windows-main/operator-accounts.json'),'utf8'));
const BASE='http://127.0.0.1:18082';
const arg=name=>process.argv.find(s=>s.startsWith('--'+name+'='))?.slice(name.length+3);
const check=(ok,message)=>{if(!ok)throw new Error(message);};
const save=(file,value)=>{fs.mkdirSync(OUT,{recursive:true});fs.writeFileSync(path.join(OUT,file),JSON.stringify(value,null,2)+'\n');};
const kst=value=>new Date(Date.parse(value)+9*3600000).toISOString();

(async()=>{
  check(process.argv.includes('--execute'),'Use --execute to register a real reservation');
  const key=arg('account'),start=arg('start'),end=arg('end');
  check(['student','student2'].includes(key),'Only the requested student accounts may be used');
  check(Number.isFinite(Date.parse(start))&&Number.isFinite(Date.parse(end))&&Date.parse(start)<Date.parse(end),'Invalid interval');
  check(kst(start).slice(0,10)==='2026-11-04'&&kst(end).slice(0,10)==='2026-11-04','Expected November 4 KST');
  check(Date.parse(start)>Date.now(),'Requested start has already passed');
  const file=key+'-reservation.json';const previous=path.join(OUT,file);
  const proof=fs.existsSync(previous)?JSON.parse(fs.readFileSync(previous,'utf8')):{account:key,requestedStart:start,requestedEnd:end,viaFrontend:true};
  check(proof.requestedStart===start&&proof.requestedEnd===end,'Existing plan differs; inspect before changing it');
  const browser=await chromium.launch({executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true});
  let token,refreshToken;const writes=[];const errors=[];
  try{
    const page=await browser.newPage({viewport:{width:1440,height:1100}});
    page.on('pageerror',e=>errors.push(e.message));
    page.on('request',r=>{const u=new URL(r.url());if(u.origin===BASE&&r.method()==='POST'&&u.pathname.startsWith('/api/'))writes.push({at:new Date().toISOString(),path:u.pathname});});
    await page.goto('http://127.0.0.1:3000',{waitUntil:'domcontentloaded',timeout:90000});
    await page.getByRole('textbox',{name:'아이디',exact:true}).fill(accounts[key].username);
    await page.getByLabel('비밀번호',{exact:true}).fill(accounts[key].password);
    const login=page.waitForResponse(r=>r.url().endsWith('/formLogin')&&r.request().method()==='POST');
    await page.getByRole('button',{name:'로그인',exact:true}).click();const response=await login;
    check(response.ok(),'Login failed');({accessToken:token,refreshToken}=await response.json());
    await page.getByRole('button',{name:'로그아웃',exact:true}).waitFor({timeout:30000});
    const get=async route=>{const r=await fetch(BASE+route,{headers:{Authorization:'Bearer '+token}});check(r.ok,'Read failed '+route+' '+r.status);return r.json();};
    const actor=await get('/api/v1/me');check(actor.memberId===accounts[key].memberId&&actor.role==='STUDENT','Unexpected actor');
    if(!proof.rentalId){
      const previewResponse=await fetch(BASE+'/api/v1/rental-previews',{method:'POST',headers:{Authorization:'Bearer '+token,'Content-Type':'application/json'},body:JSON.stringify({serverId:57,purpose:'Read-only preflight for scheduled verification',slots:[{startAt:start,endAt:end}]})});
      check(previewResponse.ok,'Preview failed '+previewResponse.status);proof.preview=await previewResponse.json();
      check(proof.preview.canReserve,'Reservation rejected by policy: '+proof.preview.conflicts.map(c=>c.code).join(','));
      const mine=await get('/api/v1/rentals');const list=Array.isArray(mine)?mine:mine.items;
      check(Array.isArray(list),'Unknown rental list response');
      const duplicate=list.find(r=>!['CANCELLED','RETURNED'].includes(r.status)&&r.purpose===`[OVERNIGHT 2026-11-04 ${key}] Scheduled start and automatic expiry return verification`);
      check(!duplicate,'Matching reservation already exists; reconcile its ID before creating another');
      await page.getByText('서버 대여',{exact:true}).first().click();
      await page.getByRole('button',{name:'대여하기',exact:true}).click();
      await page.getByRole('button',{name:'대여하기',exact:true}).click();
      await page.getByRole('radio',{name:/^(직접 지정|테스트용 시간 직접 지정)$/}).click();
      if(await page.getByLabel('대여 날짜',{exact:true}).count()){
        await page.getByLabel('대여 날짜',{exact:true}).fill(kst(start).slice(0,10));
        await page.getByLabel('반납 날짜',{exact:true}).fill(kst(end).slice(0,10));
        await page.getByLabel('대여 시간',{exact:true}).fill(kst(start).slice(11,16));
        await page.getByLabel('반납 시간',{exact:true}).fill(kst(end).slice(11,16));
      }else{
        await page.getByLabel('예약 시작 시간',{exact:true}).fill(kst(start).slice(11,16));
        await page.getByLabel('예약 종료 시간',{exact:true}).fill(kst(end).slice(11,16));
        await page.getByRole('button',{name:kst(start).slice(0,10),exact:true}).first().click();
        await page.getByRole('button',{name:kst(end).slice(0,10),exact:true}).first().click();
      }
      await page.getByLabel('사용 용도',{exact:true}).fill(`[OVERNIGHT 2026-11-04 ${key}] Scheduled start and automatic expiry return verification`);
      const [result]=await Promise.all([
        page.waitForResponse(r=>new URL(r.url()).pathname==='/api/v1/rentals'&&r.request().method()==='POST'),
        page.getByTestId('confirm-reservation').click(),
      ]);
      check(result.status()===201,'Reservation HTTP '+result.status());proof.rentalId=(await result.json()).id;
      proof.createdAt=new Date().toISOString();proof.memberId=actor.memberId;proof.writes=writes;save(file,proof);
      await page.getByRole('button',{name:'내 대여 현황 확인',exact:true}).click();
    }else await page.getByText('내 대여 현황',{exact:true}).first().click();
    const detail=await get('/api/v1/rentals/'+proof.rentalId);
    check(detail.memberId===actor.memberId&&detail.serverId===57,'Reservation ownership mismatch');
    check(Date.parse(detail.contractStart)===Date.parse(start)&&Date.parse(detail.contractEnd)===Date.parse(end),'Reservation times differ');
    check(!['RETURNED','CANCELLED'].includes(detail.status),'Reservation no longer scheduled');
    proof.status=detail.status;proof.jobs=detail.jobs;proof.registered=true;proof.checkedAt=new Date().toISOString();proof.browserErrors=errors;delete proof.error;
    check(!errors.length,'Frontend runtime error');
    await page.screenshot({path:path.join(OUT,key+'-reserved.png'),fullPage:true});save(file,proof);
    console.log(JSON.stringify({account:key,rentalId:proof.rentalId,status:detail.status,start:detail.contractStart,end:detail.contractEnd,jobs:detail.jobs},null,2));
  }catch(error){proof.error=error.message;proof.writes=[...(proof.writes||[]),...writes];save(file,proof);throw error;}
  finally{
    if(token&&refreshToken)await fetch(BASE+'/logoutProc',{method:'POST',headers:{'Content-Type':'application/json',Authorization:'Bearer '+token},body:JSON.stringify({refreshToken})}).catch(()=>{});
    await browser.close();
  }
})().catch(error=>{console.error(error.message);process.exitCode=1;});
