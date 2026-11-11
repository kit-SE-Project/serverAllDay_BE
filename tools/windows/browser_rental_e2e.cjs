// REAL VM mutations. Every reservation/control/return action uses the UI.
// API reads and a separately pinned SSH check establish the actual outcomes.
const {chromium}=require(process.env.PLAYWRIGHT_MODULE_PATH || 'playwright');
const fs=require('node:fs');const path=require('node:path');const {spawnSync}=require('node:child_process');
const ROOT=path.resolve(__dirname,'../..');const LOCAL=path.join(ROOT,'.local/windows-main');
const OUT=path.join(ROOT,'docs/evidence/reservation-e2e-2026-11-03');
const accountFile=path.join(LOCAL,'operator-accounts.json');
const accounts=JSON.parse(fs.readFileSync(accountFile,'utf8'));
const base='http://127.0.0.1:18082';
const pause=ms=>new Promise(r=>setTimeout(r,ms));
function requireValue(condition,message){if(!condition)throw new Error(message);}
function save(name,value){fs.mkdirSync(OUT,{recursive:true});fs.writeFileSync(path.join(OUT,name),JSON.stringify(value,null,2)+'\n');}
function parts(date){return new Date(date.getTime()+9*3600000).toISOString();}
function day(date){return parts(date).slice(0,10);}
function clock(date){return parts(date).slice(11,16);}

async function login(browser,key){
  const context=await browser.newContext({viewport:{width:1440,height:1100}});const page=await context.newPage();
  const errors=[];const writes=[];page.on('pageerror',e=>errors.push(e.message));
  page.on('request',r=>{const url=new URL(r.url());if(url.origin===base&&['POST','PATCH','DELETE'].includes(r.method())&&!['/formLogin','/refresh','/logoutProc'].includes(url.pathname)){
    writes.push({at:new Date().toISOString(),path:url.pathname,method:r.method()});
  }});
  await page.goto('http://127.0.0.1:3000',{waitUntil:'domcontentloaded',timeout:90000});
  await page.getByRole('textbox',{name:'아이디',exact:true}).fill(accounts[key].username);
  await page.getByLabel('비밀번호',{exact:true}).fill(accounts[key].password);
  const response=page.waitForResponse(r=>r.url().endsWith('/formLogin')&&r.request().method()==='POST');
  await page.getByRole('button',{name:'로그인',exact:true}).click();
  const r=await response;requireValue(r.ok(),'Login failed for '+key);const tokens=await r.json();
  await page.getByRole('button',{name:'로그아웃',exact:true}).waitFor({timeout:30000});
  const get=async endpoint=>{const response=await fetch(base+endpoint,{headers:{Authorization:'Bearer '+tokens.accessToken}});
    requireValue(response.ok,'GET '+endpoint+' HTTP '+response.status);return response.json();};
  const actor=await get('/api/v1/me');requireValue(actor.memberId===accounts[key].memberId,'Wrong actor');
  return {context,page,get,actor,errors,writes,token:tokens.accessToken};
}

async function reserve(session,kind,key){
  const {page}=session;await page.getByText('서버 대여',{exact:true}).first().click();
  await page.getByRole('button',{name:'대여하기',exact:true}).click();
  await page.getByRole('button',{name:'대여하기',exact:true}).click();
  await page.getByRole('radio',{name:/^(직접 지정|테스트용 시간 직접 지정)$/}).click();
  const offset=kind==='scheduled'?180000:2*3600000;
  const start=new Date(Math.ceil((Date.now()+offset)/60000)*60000);const end=new Date(start.getTime()+10*60000);
  if(await page.getByLabel('대여 날짜',{exact:true}).count()){
    await page.getByLabel('대여 날짜',{exact:true}).fill(day(start));
    await page.getByLabel('반납 날짜',{exact:true}).fill(day(end));
    await page.getByLabel('대여 시간',{exact:true}).fill(clock(start));
    await page.getByLabel('반납 시간',{exact:true}).fill(clock(end));
  }else{
    await page.getByLabel('예약 시작 시간',{exact:true}).fill(clock(start));
    await page.getByLabel('예약 종료 시간',{exact:true}).fill(clock(end));
    await page.getByRole('button',{name:day(start),exact:true}).first().click();
    await page.getByRole('button',{name:day(end),exact:true}).first().click();
  }
  await page.getByLabel('사용 용도',{exact:true}).fill(`[E2E ${kind} ${key}] real UI / real clock / real Proxmox`);
  const response=page.waitForResponse(r=>new URL(r.url()).pathname==='/api/v1/rentals'&&r.request().method()==='POST');
  await page.getByTestId('confirm-reservation').click();const r=await response;
  requireValue(r.status()===201,'Reservation failed: HTTP '+r.status());const result=await r.json();
  const submitted=r.request().postDataJSON();requireValue(Date.parse(submitted.slots[0].startAt)===start.getTime(),'UI changed selected time');
  await page.getByRole('button',{name:'내 대여 현황 확인',exact:true}).click();
  return {rentalId:result.id,requestedStart:start.toISOString(),requestedEnd:end.toISOString(),submitted,
          memberId:session.actor.memberId,createdAt:new Date().toISOString()};
}

async function waitState(session,id,wanted,proof,deadlineMs=420000){
  const deadline=Date.now()+deadlineMs;let previous='';
  while(Date.now()<deadline){const value=await session.get('/api/v1/rentals/'+id);
    const state=value.status+':'+value.jobs.map(j=>j.type+'/'+j.status).join(',');
    if(state!==previous){const event={at:new Date().toISOString(),status:value.status,jobs:value.jobs};proof.timeline.push(event);
      console.log(proof.case+' '+value.status+' '+value.jobs.map(j=>j.type+'/'+j.status).join(','));previous=state;save(proof.case+'.json',proof);}
    requireValue(!value.jobs.some(j=>j.status==='FAILED'),'Physical job failed for rental '+id);
    if(wanted==='ACTIVE'&&proof.kind==='scheduled'&&Date.now()<Date.parse(proof.requestedStart)){
      const access=await session.get('/api/v1/rentals/'+id+'/connection');requireValue(!access.available,'Access opened before the booked time');
      if(value.status==='READY')proof.preparedBeforeStart=true;proof.accessBlockedBeforeStart=true;
      requireValue(value.status!=='ACTIVE','Rental activated before the booked time');
    }
    if(value.status===wanted)return value;await pause(2500);
  }throw new Error('Timed out waiting for '+wanted+' rental '+id);
}

async function returnViaUi(session,id,proof){
  const {page}=session;
  await page.getByText('내 대여 현황',{exact:true}).first().click();
  await page.getByRole('button',{name:'반납',exact:true}).click();
  const accepted=page.waitForResponse(r=>new URL(r.url()).pathname===`/api/v1/rentals/${id}/return`&&r.request().method()==='POST');
  await page.getByRole('button',{name:'확인',exact:true}).click();requireValue((await accepted).ok(),'Return request rejected');
  await waitState(session,id,'RETURNED',proof,180000);
  const verification=(await session.get(`/api/v1/rentals/${id}/return-verifications`))[0];
  requireValue(verification.result==='PASS'&&verification.items.length===5&&verification.items.every(i=>i.passed),'Physical cleanup incomplete');
  requireValue(!(await session.get(`/api/v1/rentals/${id}/connection`)).available,'Access remained available after return');
  proof.returnVerified=true;proof.returnVerification=verification;
  await page.screenshot({path:path.join(OUT,proof.case+'-returned.png'),fullPage:true});
}

async function testCase(browser,kind,key){
  const name=kind+'-'+key+(process.argv.includes('--after-fix')?'-after-fix':'');const prior=path.join(OUT,name+'.json');
  let resume=null;
  if(fs.existsSync(prior)){const p=JSON.parse(fs.readFileSync(prior,'utf8'));if(p.passed){console.log(name+' already passed; no duplicate VM');return p;}
    if(p.rentalId&&process.argv.includes('--resume-return')&&p.sshVerified===true)resume=p;
    else requireValue(!p.rentalId,'Existing unfinished case; inspect it before retrying '+name);}
  const session=await login(browser,key);let admin=null;const proof=resume||{case:name,kind,account:key,timeline:[],passed:false};
  try{
    if(resume){
      requireValue((await session.get('/api/v1/rentals/'+proof.rentalId)).status==='ACTIVE','Resume requires the same ACTIVE rental');
      proof.harnessRetries=[...(proof.harnessRetries||[]),{at:new Date().toISOString(),error:proof.error}];delete proof.error;
      await returnViaUi(session,proof.rentalId,proof);
      requireValue(!session.errors.length,'Browser runtime errors');proof.browserErrors=session.errors;
      proof.writes=[...(proof.writes||[]),...session.writes];proof.passed=true;proof.finishedAt=new Date().toISOString();save(name+'.json',proof);
      console.log(name+' PASS: existing verified VM returned through corrected UI selector');return proof;
    }
    if(session.actor.role==='STUDENT'){
      requireValue(await session.page.getByText('관리자',{exact:true}).count()===0,'Student can see admin controls');
      const response=await fetch(base+'/api/v1/admin/rentals',{headers:{Authorization:'Bearer '+session.token}});
      requireValue(response.status===403,'Student admin API was not denied');proof.studentAdminAccessDenied=true;
    }
    Object.assign(proof,await reserve(session,kind,key));save(name+'.json',proof);
    console.log(name+' reserved '+proof.rentalId+' for '+proof.requestedStart);
    if(kind==='immediate'){
      admin=key==='root'?session:await login(browser,'root');
      await admin.page.getByText('관리자',{exact:true}).last().click();
      await admin.page.getByRole('button',{name:'즉시 대여',exact:true}).click();
      await admin.page.getByRole('radio',{name:new RegExp('대여 '+proof.rentalId+',')}).click();
      await admin.page.getByLabel('즉시 대여 사유',{exact:true}).fill('User-authorized real frontend immediate rental verification');
      await admin.page.getByRole('button',{name:'즉시 대여 실행',exact:true}).click();
      proof.adminImmediateButtonUsed=true;
    }
    const active=await waitState(session,proof.rentalId,'ACTIVE',proof);
    proof.activeObservedAt=new Date().toISOString();proof.actualStart=active.contractStart;proof.vm=active.vm;
    if(kind==='scheduled'){
      requireValue(proof.preparedBeforeStart&&proof.accessBlockedBeforeStart,'No real pre-start READY/closed-access proof');
      requireValue(Date.parse(active.contractStart)===Date.parse(proof.requestedStart),'Scheduled start was manually changed');
      requireValue(!session.writes.some(w=>/\/(start-now|prepare-now)$/.test(w.path)),'Scheduled test used an immediate API');
      proof.startDelaySeconds=(Date.now()-Date.parse(proof.requestedStart))/1000;proof.automaticStartVerified=true;
    }else{
      requireValue(Date.parse(active.contractStart)<Date.parse(proof.requestedStart),'Immediate start did not advance the booking');
      await admin.page.getByText('즉시 대여가 완료되었습니다. 대여자가 접속 정보를 확인할 수 있습니다.',{exact:true}).waitFor({timeout:20000});
      await admin.page.getByRole('button',{name:'완료',exact:true}).click();proof.immediateStartVerified=true;
      if(admin===session)await session.page.getByText('내 대여 현황',{exact:true}).first().click();
    }
    await session.page.getByText(`ssh -o HostKeyAlias=allday-r${proof.rentalId} -p 2201 student@192.168.64.20`,{exact:true}).waitFor({timeout:30000});
    await session.page.screenshot({path:path.join(OUT,name+'-active.png'),fullPage:true});
    const ssh=spawnSync(path.join(ROOT,'.local/windows-dev/python/Scripts/python.exe'),['-B',path.join(ROOT,'tools/windows/check_rental_ssh.py'),'--rental-id',String(proof.rentalId),'--account-key',key],{cwd:ROOT,encoding:'utf8',timeout:45000,windowsHide:true});
    requireValue(ssh.status===0,'Actual SSH verification failed: '+ssh.stderr);proof.sshVerified=true;
    await returnViaUi(session,proof.rentalId,proof);
    proof.browserErrors=[...session.errors,...(admin&&admin!==session?admin.errors:[])];requireValue(!proof.browserErrors.length,'Browser runtime errors');
    proof.writes=session.writes;proof.adminWrites=admin?admin.writes:[];proof.passed=true;proof.finishedAt=new Date().toISOString();save(name+'.json',proof);
    console.log(name+' PASS: actual UI, VM, SSH and five cleanup checks');return proof;
  }catch(error){proof.error=error.message;proof.writes=session.writes;proof.adminWrites=admin?admin.writes:[];save(name+'.json',proof);await session.page.screenshot({path:path.join(OUT,name+'-error.png'),fullPage:true}).catch(()=>{});throw error;}
  finally{if(admin&&admin!==session)await admin.context.close();await session.context.close();}
}

(async()=>{
  requireValue(process.argv.includes('--execute'),'Pass --execute for real hardware verification');
  const config=JSON.parse(fs.readFileSync(path.join(LOCAL,'manager/config.json'),'utf8'));
  requireValue(config.mode==='PROXMOX'&&config.backend_url===base,'Real MAIN config required');
  fs.mkdirSync(OUT,{recursive:true});
  const browser=await chromium.launch({executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true});
  try{
    const selected=process.argv.find(a=>a.startsWith('--case='))?.slice(7);const results=[];
    for(const [kind,key] of [['scheduled','root'],['scheduled','student'],['immediate','root'],['immediate','student']]){
      if(!selected||selected===kind+'-'+key)results.push(await testCase(browser,kind,key));
    }
    save('summary.json',{checkedAt:new Date().toISOString(),cases:results.map(p=>({case:p.case,rentalId:p.rentalId,passed:p.passed,automaticStartVerified:!!p.automaticStartVerified,immediateStartVerified:!!p.immediateStartVerified,sshVerified:p.sshVerified,returnVerified:p.returnVerified})),allPassed:results.length>0&&results.every(p=>p.passed)});
  }finally{await browser.close();}
})().catch(error=>{console.error(error.message);process.exitCode=1;});
