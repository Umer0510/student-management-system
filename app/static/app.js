const API='/api';
let token=localStorage.getItem('sb_token'),me=null,batches=[],students=[],captures={};
const $=id=>document.getElementById(id);
async function api(path,opts={}){const headers={'Content-Type':'application/json',...(opts.headers||{})};if(token)headers.Authorization='Bearer '+token;const r=await fetch(API+path,{...opts,headers});const d=await r.json().catch(()=>({detail:'Unexpected server response'}));if(!r.ok)throw Error(d.detail||'Request failed');return d}
function msg(id,s){const el=$(id);if(el)el.textContent=s}
function view(name){document.querySelectorAll('main section').forEach(x=>x.classList.add('hidden'));$('view-'+name).classList.remove('hidden');document.querySelectorAll('[data-view]').forEach(x=>x.classList.toggle('active',x.dataset.view===name));if(name==='dashboard')dashboard();if(name==='accounts')loadAccounts();if(name==='batches')loadBatches();if(name==='students'||name==='search')loadStudents();if(name==='add')buildFingers();if(name==='settings')loadLimits()}
async function boot(){try{me=await api('/auth/me');$('login').classList.add('hidden');$('app').classList.remove('hidden');$('who').textContent=me.name+' · '+me.role.toUpperCase();$('roleBadge').textContent=me.role.toUpperCase();$('metricRole').textContent=me.role.toUpperCase();$('brandTitle').textContent='STUDENT MANAGEMENT SYSTEM';$('loginBrand').textContent='STUDENT MANAGEMENT SYSTEM';$('accountRole').value=me.role==='super_admin'?'admin':'center';$('accountRole').disabled=me.role==='super_admin'||me.role==='admin';document.querySelector('[data-view="accounts"]').classList.toggle('hidden',!['super_admin','admin'].includes(me.role));document.querySelector('[data-view="batches"]').classList.toggle('hidden',me.role!=='center');document.querySelector('[data-view="add"]').classList.toggle('hidden',me.role!=='center');document.querySelector('[data-view="settings"]').classList.toggle('hidden',me.role==='super_admin');$('adminQuotaFields').classList.toggle('hidden',me.role!=='super_admin');$('adminLimitsPanel').classList.toggle('hidden',me.role!=='admin');await dashboard();view('dashboard')}catch(e){token=null;localStorage.removeItem('sb_token');$('login').classList.remove('hidden');$('app').classList.add('hidden')}}
$('loginForm').onsubmit=async e=>{e.preventDefault();msg('loginMsg','Signing in…');try{const d=await api('/auth/login',{method:'POST',body:JSON.stringify({username:$('username').value,password:$('password').value})});token=d.access_token;localStorage.setItem('sb_token',token);await boot()}catch(x){msg('loginMsg',x.message)}};
$('logout').onclick=e=>{e.preventDefault();token=null;localStorage.removeItem('sb_token');boot()};
document.querySelectorAll('[data-view]').forEach(a=>a.onclick=e=>{e.preventDefault();view(a.dataset.view)});
$('theme').onclick=()=>document.body.classList.toggle('light-theme');$('collapse').onclick=()=>$('sidebar').classList.toggle('collapsed');
async function dashboard(){try{const d=await api('/dashboard');$('metricStudents').textContent=d.students;$('metricBatches').textContent=d.batches;$('metricAccounts').textContent=d.accounts}catch(e){msg('notice',e.message)}}
$('passwordMode').onchange=()=> $('passwordWrap').classList.toggle('hidden',$('passwordMode').value==='generate');
$('accountForm').onsubmit=async e=>{e.preventDefault();try{const body={username:$('accountUsername').value,name:$('accountName').value,role:$('accountRole').value,password_mode:$('passwordMode').value,password:$('accountPassword').value||null,max_centers:me.role==='super_admin'?Number($('maxCenters').value):null};const d=await api('/accounts',{method:'POST',body:JSON.stringify(body)});msg('accountMsg',d.temporary_password?'Created. Temporary password (show once): '+d.temporary_password:'Account created.');e.target.reset();$('passwordWrap').classList.remove('hidden');$('accountRole').value=me.role==='super_admin'?'admin':'center';loadAccounts()}catch(x){msg('accountMsg',x.message)}};
async function loadAccounts(){try{const a=await api('/accounts');$('accountsRows').innerHTML=a.map(x=>`<tr><td>${esc(x.username)}</td><td>${esc(x.name)}</td><td>${x.role}</td><td>${x.role==='admin'?(x.max_centers??'—')+' Centers':''}</td><td>${x.active?'Active':'Disabled'}</td><td>${new Date(x.created_at).toLocaleDateString()}</td></tr>`).join('')}catch(e){msg('accountMsg',e.message)}}
async function loadBatches(){try{batches=await api('/batches');$('batchesRows').innerHTML=batches.map(b=>`<tr><td>${esc(b.name)}</td><td>${b.limit}</td><td>${b.enrolled}</td></tr>`).join('');$('studentBatch').innerHTML=batches.map(b=>`<option value="${b.id}">${esc(b.name)}</option>`).join('');const l=await api('/limits');msg('batchLimitInfo',`Admin assigned ${l.max_batches_per_center} batches per Center and ${l.max_candidates_per_batch} candidates per batch. You have created ${l.batches_created} batches.`)}catch(e){msg('batchLimitInfo',e.message)}}
$('batchForm').onsubmit=async e=>{e.preventDefault();try{await api('/batches',{method:'POST',body:JSON.stringify({name:$('batchName').value})});e.target.reset();loadBatches()}catch(x){msg('batchMsg',x.message)}};
async function loadLimits(){try{const l=await api('/limits');if(me.role==='admin'){$('maxBatchesPerCenter').value=l.max_batches_per_center||1;$('maxCandidatesPerBatch').value=l.max_candidates_per_batch||35;msg('currentLimits',`Centers created: ${l.centers_created} / ${l.max_centers}. Current batch limit: ${l.max_batches_per_center||'Not configured'} per Center; ${l.max_candidates_per_batch} candidates per batch.`)} }catch(e){msg('limitsMsg',e.message)}}
$('limitsForm').onsubmit=async e=>{e.preventDefault();try{const r=await api('/admin/limits',{method:'PATCH',body:JSON.stringify({max_batches_per_center:Number($('maxBatchesPerCenter').value),max_candidates_per_batch:Number($('maxCandidatesPerBatch').value)})});msg('limitsMsg',`Saved: ${r.max_batches_per_center} batches per Center, ${r.max_candidates_per_batch} candidates per batch.`)}catch(x){msg('limitsMsg',x.message)}};
async function loadStudents(){try{students=await api('/students');renderStudents();renderSearch();await Promise.all(students.map(async s=>{try{s.fingerprints=(await api('/students/'+s.id+'/fingerprints')).fingerprints||[];s.fingerprint_error=''}catch(e){s.fingerprints=[];s.fingerprint_error=e.message}}));renderStudents();renderSearch()}catch(e){console.error(e);msg('notice','Could not load students: '+e.message)}}
function renderStudents(){
 $('studentsRows').innerHTML=students.map(s=>{
  const thumbs=(s.fingerprints||[]).map(f=>'<button type="button" class="finger-thumb-button" title="View / download finger '+f.finger_index+'" onclick="openFingerprints(\''+s.id+'\')"><img class="finger-thumb" alt="Finger '+f.finger_index+'" src="data:'+f.media_type+';base64,'+f.image_base64+'"></button>').join('');
  const add=me&&me.role==='center'?'<button class="btn btn-warning btn-small" onclick="openAddMissing(\''+s.id+'\')">Add Missing Finger</button>':'';
  return '<tr><td><strong>'+esc(s.name)+'</strong></td><td>'+esc(s.student_code)+'</td><td><div class="finger-thumb-row">'+(thumbs||(s.fingerprint_error?'<span class="muted">Fingerprint loading failed: '+esc(s.fingerprint_error)+'</span>':'<span class="muted">No fingerprints captured</span>'))+'</div><span class="muted">'+(s.fingerprints||[]).length+'/5 loaded · '+(s.fingerprint_count||0)+' stored</span><br><button class="btn btn-primary btn-small" onclick="openFingerprints(\''+s.id+'\')">View / Download</button> '+add+'</td></tr>';
 }).join('')||'<tr><td colspan="3">No students found</td></tr>';
}
function renderSearch(){
 const q=$('searchBox').value.toLowerCase();
 $('searchRows').innerHTML=students.filter(s=>[s.name,s.student_code].join(' ').toLowerCase().includes(q)).map(s=>{
  const thumbs=(s.fingerprints||[]).map(f=>'<button type="button" class="finger-thumb-button" title="View / download finger '+f.finger_index+'" onclick="openFingerprints(\''+s.id+'\')"><img class="finger-thumb" alt="Finger '+f.finger_index+'" src="data:'+f.media_type+';base64,'+f.image_base64+'"></button>').join('');
  return '<tr><td>'+esc(s.name)+'</td><td>'+esc(s.student_code)+'</td><td><div class="finger-thumb-row">'+(thumbs||(s.fingerprint_error?'<span class="muted">Fingerprint loading failed: '+esc(s.fingerprint_error)+'</span>':'<span class="muted">No fingerprints captured</span>'))+'</div><span class="muted">'+(s.fingerprints||[]).length+'/5 loaded · '+(s.fingerprint_count||0)+' stored</span><br><button class="btn btn-primary btn-small" onclick="openFingerprints(\''+s.id+'\')">View / Download</button></td></tr>';
 }).join('')||'<tr><td colspan="3">No matching students</td></tr>';
}
$('searchBox').oninput=renderSearch;$('reloadStudents').onclick=loadStudents;
function buildFingers(){const names=['Right Thumb','Right Index','Right Middle','Right Ring','Right Little'];$('fingerGrid').innerHTML=names.map((n,i)=>`<div class="finger-box"><b>${n}</b><div class="finger-preview" id="preview${i}"><span class="placeholder-text">No capture</span></div><div id="quality${i}" class="muted">Not captured</div><button type="button" class="capture-btn" id="cap${i}" onclick="captureFinger(${i})">Capture Finger ${i+1}</button></div>`).join('')}
function unwrapMfs(response){if(!response)throw Error('No response from Mantra Client Service');if(response.httpStaus===false)throw Error(response.err||'Mantra service request failed');const data=response.data;if(!data||typeof data!=='object')throw Error('Mantra service returned an empty or invalid data object');return data}
async function scannerInfo(){try{const response=GetMFS100Info();return unwrapMfs(response)}catch(e){throw Error('Cannot reach Mantra Client Service at https://localhost:8003/mfs100/. Check service, driver and browser certificate. '+e.message)}}
async function checkScanner(){try{const d=await scannerInfo();const details=JSON.stringify(d);$('scannerStatus').textContent='Service reachable';$('scannerStatus2').textContent='Service reachable: '+details.slice(0,180);msg('notice','Mantra Client Service responded. Check scanner details before capture.')}catch(e){$('scannerStatus').textContent=e.message;$('scannerStatus2').textContent=e.message;msg('notice',e.message)}}
$('scannerCheck').onclick=checkScanner;$('scannerCheck2').onclick=checkScanner;
async function captureFinger(i){const b=$('cap'+i);b.disabled=true;b.textContent='Capturing…';try{const response=CaptureFinger(60,10000);const result=unwrapMfs(response);if(Number(result.ErrorCode)!==0)throw Error(result.ErrorDescription||('Mantra capture error '+result.ErrorCode));const image=result.BitmapData||result.IsoImage;if(!image)throw Error('Capture response has no BitmapData/IsoImage. Service fields: '+Object.keys(result).join(', '));const template=result.IsoTemplate||result.AnsiTemplate;if(!template)throw Error('Capture response has no ISO/ANSI template. Service fields: '+Object.keys(result).join(', '));captures[i]={image,template,quality:Number(result.Quality)||0,nfiq:result.Nfiq??null};$('preview'+i).innerHTML=`<img alt="Captured fingerprint" src="data:image/bmp;base64,${image}">`;$('quality'+i).textContent='Quality: '+captures[i].quality+(captures[i].nfiq!==null?' · NFIQ '+captures[i].nfiq:'');b.classList.add('captured');b.textContent='Captured ✓'}catch(e){alert('Fingerprint capture failed: '+e.message);b.textContent='Retry Capture'}finally{b.disabled=false}}
$('studentForm').onsubmit=async e=>{e.preventDefault();if(Object.keys(captures).length<1){msg('studentMsg','Capture at least one finger before saving.');return}try{msg('studentMsg','Saving student and biometric records…');const fingers=Object.entries(captures).map(([i,v])=>({finger_index:Number(i)+1,image_base64:v.image,iso_template:v.template,quality:v.quality,nfiq:v.nfiq}));await api('/students',{method:'POST',body:JSON.stringify({name:$('studentName').value,student_code:$('studentCode').value,mobile:$('studentMobile').value,batch_id:$('studentBatch').value,fingers})});msg('studentMsg','Student saved successfully. Missing fingers can be added later from the Student List.');e.target.reset();captures={};buildFingers();dashboard();loadStudents()}catch(x){msg('studentMsg',x.message)}};
function esc(v){return String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))}
boot();

async function openFingerprints(studentId){
 try{
  const data=await api('/students/'+studentId+'/fingerprints');
  const student=students.find(x=>x.id===studentId);
  $('fingerprintModalTitle').textContent=(student?student.name+' · '+student.student_code:'Student')+' — Fingerprints';
  const grid=$('fingerprintModalGrid');grid.innerHTML='';
  const names=['Right Thumb','Right Index','Right Middle','Right Ring','Right Little'];
  for(let i=1;i<=5;i++){
   const f=data.fingerprints.find(x=>x.finger_index===i),card=document.createElement('div');card.className='finger-box';
   const h=document.createElement('b');h.textContent=names[i-1];card.appendChild(h);
   if(f){
    const src='data:'+f.media_type+';base64,'+f.image_base64;
    const img=document.createElement('img');img.src=src;img.alt=names[i-1];img.className='finger-modal-image';card.appendChild(img);
    const q=document.createElement('p');q.className='muted';q.textContent='Quality: '+f.quality;card.appendChild(q);
    const dl=document.createElement('button');dl.className='btn btn-primary btn-small';dl.textContent='Download image';
    dl.onclick=()=>{const a=document.createElement('a');a.href=src;a.download=(student?student.student_code:'student')+'_finger_'+i+'.'+(f.extension||'bin');a.click()};card.appendChild(dl);
   }else{const p=document.createElement('p');p.className='muted';p.textContent='Not captured';card.appendChild(p)}
   grid.appendChild(card);
  }
  $('fingerprintModal').classList.remove('hidden');
 }catch(e){alert(e.message)}
}
function closeFingerprintModal(){$('fingerprintModal').classList.add('hidden')}
function openAddMissing(studentId){
 const student=students.find(x=>x.id===studentId);if(!student)return;
 const existing=(student.fingerprints||[]).map(x=>x.finger_index);
 const names=['Right Thumb','Right Index','Right Middle','Right Ring','Right Little'];
 $('missingStudentLabel').textContent=student.name+' · '+student.student_code+' ('+existing.length+'/5 captured)';
 $('missingFingerSelect').innerHTML=[1,2,3,4,5].filter(i=>!existing.includes(i)).map(i=>'<option value="'+i+'">'+names[i-1]+'</option>').join('');
 $('missingCapturePreview').innerHTML='<span class="placeholder-text">No capture</span>';
 $('missingCaptureStatus').textContent='';$('missingCaptureBtn').disabled=false;$('missingCaptureBtn').textContent='Capture selected missing finger';
 $('missingCaptureBtn').onclick=async()=>{
  const i=Number($('missingFingerSelect').value),btn=$('missingCaptureBtn');if(!i)return;
  btn.disabled=true;btn.textContent='Capturing…';
  try{
   const r=unwrapMfs(CaptureFinger(60,10000));if(Number(r.ErrorCode)!==0)throw Error(r.ErrorDescription||'Fingerprint capture failed');
   const image=r.BitmapData||r.IsoImage,template=r.IsoTemplate||r.AnsiTemplate;if(!image||!template)throw Error('Capture response is missing image or template');
   $('missingCapturePreview').innerHTML='<img class="finger-modal-image" alt="Captured fingerprint" src="data:image/bmp;base64,'+image+'">';
   $('missingCaptureStatus').textContent='Saving fingerprint securely…';
   const result=await api('/students/'+studentId+'/fingers',{method:'POST',body:JSON.stringify({finger_index:i,image_base64:image,iso_template:template,quality:Number(r.Quality)||0,nfiq:r.Nfiq??null})});
   $('missingCaptureStatus').textContent=result.message+' ('+result.fingerprint_count+'/5)';btn.textContent='Saved ✓';await loadStudents();
   const remaining=[1,2,3,4,5].filter(n=>!((students.find(x=>x.id===studentId)||{}).fingerprints||[]).some(f=>f.finger_index===n));
   $('missingFingerSelect').innerHTML=remaining.map(n=>'<option value="'+n+'">'+names[n-1]+'</option>').join('');
   if(!remaining.length){btn.disabled=true;$('missingCaptureStatus').textContent='All five fingerprints have been captured.'}
  }catch(e){$('missingCaptureStatus').textContent=e.message;btn.disabled=false;btn.textContent='Retry capture'}
 };
 $('missingFingerModal').classList.remove('hidden');
}
function closeMissingModal(){$('missingFingerModal').classList.add('hidden')}