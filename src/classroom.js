let UI_LANG={{LANG_JSON}}, T={{STRINGS_JSON}}, initialState={{STATE_JSON}}, HOME_URL={{HOME_JSON}};
const P={{PREFIX_JSON}}, FAILED='[翻译失败]';
const $=id=>document.getElementById(id);
function native(m){try{window.webkit.messageHandlers.lt.postMessage(m)}catch(e){}}
{{THEME_SCRIPT}}
setDisplayStyle({{DISPLAY_JSON}});
const S=$('stage'),box=$('lines'),root=document.documentElement;
const localHost=!P&&['127.0.0.1','localhost'].includes(location.hostname);
const zb=$('zhbtn'),pauseBtn=$('pausebtn'),endBtn=$('endbtn'),targetSelect=$('target'),uiSelect=$('ui-lang');
let translationOnly=false;
let currentState=initialState,summaryState=null,noticeState=null,receipt=null,shareUrl='';
let size=44,follow=true,lines=new Map(),friendUi=false,connection='',languageRequest=0,frame=0;
function t(k,v={}){let s=T[k]||k;for(const [a,b] of Object.entries(v))s=s.replaceAll('{'+a+'}',String(b));return s}
async function applyUi(lang){
  const ticket=++languageRequest;
  try{
    const r=await fetch(P+'/i18n?ui_lang='+encodeURIComponent(lang),{cache:'no-store'});
    if(!r.ok)throw Error(t('operation_failed'));
    const data=await r.json();
    if(ticket!==languageRequest)return;
    T=data.strings;UI_LANG=lang;renderUi();
  }catch(e){if(ticket===languageRequest){uiSelect.value=UI_LANG;renderNotice({text:e.message,error:true})}}
}
function renderUi(){
  native({type:'ui_lang',lang:UI_LANG});root.lang=UI_LANG;document.title=t('app_title');uiSelect.value=UI_LANG;
  document.querySelectorAll('[data-i18n]').forEach(e=>e.textContent=t(e.dataset.i18n));
  document.querySelectorAll('[data-aria]').forEach(e=>{e.title=t(e.dataset.aria);e.setAttribute('aria-label',e.title)});
  renderState(currentState,false);
  if(noticeState)renderNotice(noticeState);
  renderOverlayBtn();
  document.querySelectorAll('.translation[data-raw]').forEach(z=>plain(z,shownTranslation(z.dataset.raw)));
  renderTranslationButton();
}
function setSize(value){
  const next=Math.max(24,Math.min(96,value));if(size!==next)settleMotion();
  size=next;root.style.setProperty('--size',size+'px');$('sz').textContent=size;
  try{localStorage.setItem('lt-size',size)}catch(e){}
  syncNative()
}
try{size=+localStorage.getItem('lt-size')||44}catch(e){}setSize(size);
function toBottom(smooth=false){
  cancelAnimationFrame(frame);
  if(follow)frame=requestAnimationFrame(()=>{if(follow)S.scrollTo({top:S.scrollHeight,behavior:smooth?'smooth':'instant'})});
}
S.addEventListener('scroll',()=>{
  follow=S.scrollHeight-S.scrollTop-S.clientHeight<105;
  $('latest').hidden=follow;
});
function latest(){$('more').open=false;follow=true;toBottom()}
function resize(delta){
  setSize(size+delta);toBottom();
  if(localHost)control('set_font',{web_font:size});
}
function toggleTranslation(){
  const visible=zb.getAttribute('aria-pressed')!=='true';
  zb.setAttribute('aria-pressed',visible);document.body.classList.toggle('translations-off',!visible);toBottom();
}
function renderTranslationButton(){
  const label=t(localHost?'overlay_translation_only':'translation_toggle');
  zb.title=label;zb.setAttribute('aria-label',label);
  if(localHost)zb.setAttribute('aria-pressed',translationOnly);
}
// Each update appends or removes one row. Only the tail can change emphasis.
function lastRows(limit){
  const rows=[];
  for(let row=box.lastElementChild;row&&rows.length<limit;row=row.previousElementSibling)rows.push(row);
  return rows;
}
function mark(){
  lastRows(4).forEach((row,i)=>{
    row.classList.toggle('now',i===0);
    row.classList.toggle('recent',i===1||i===2);
  });
}
function translationLang(target){return {'en':'en','fr':'fr-FR','yue-HK':'yue-Hant-HK','yue-CN':'yue-Hans-CN','zh-Hant-TW':'zh-Hant-TW','zh-Hans':'zh-Hans','fr-FR':'fr-FR','fr-CA':'fr-CA','es':'es','es-419':'es-419','ko-KR':'ko-KR','ja-JP':'ja-JP'}[target]||'und'}
function shownTranslation(v){return v===FAILED?'['+t('translation_failed')+']':v}
// ---- v0.4.1 caption motion: words surface like streamed AI output.
// Only new words animate (blur-in); a recognition fix fades just the changed words; lines that move are
// slid with FLIP. Spans exist only while animating, then the text is flattened back to one text node.
const captionMotion={{CAPTION_MOTION_JSON}};
const reducedMotion=matchMedia('(prefers-reduced-motion: reduce)');
const NO_SPACE_SCRIPT=/[぀-ヿ㐀-鿿豈-﫿]/;
let instantUntil=performance.now()+1200, replaying=false;
const calm=()=>replaying||performance.now()<instantUntil||document.hidden;
// Spaces lead the next word ("Today", " we"), so a growing partial never changes the words already shown.
function chunks(text,size=2){
  if(!text)return [];
  if(!NO_SPACE_SCRIPT.test(text)){
    const out=text.match(/\s*\S+/g)||[text],tail=text.match(/\s+$/);
    if(tail&&out.length&&!/\s$/.test(out[out.length-1]))out[out.length-1]+=tail[0];
    return out;
  }
  // Chinese/Japanese: blocks of `size` characters (translations 2, live text 1); a Latin word or number stays whole.
  const out=[];let cur='',n=0;
  for(const u of text.match(/[\p{Script=Latin}\p{N}'’_-]+|[\s\S]/gu)){
    const latin=/^[\p{Script=Latin}\p{N}]/u.test(u),strong=latin||/[\p{L}\p{N}]/u.test(u);
    if(strong&&cur&&(n>=size||(n&&latin))){out.push(cur);cur='';n=0}
    cur+=u;if(strong)n+=latin?2:1;
  }
  if(cur)out.push(cur);
  return out;
}
function plain(el,text){el._tok=el._nodes=null;el.textContent=text}
function settleWords(el){for(const w of el.querySelectorAll('.w.in,.w.fix')){w.classList.remove('in','fix');w.style.animationDelay=''}}
function settleMotion(){
  for(const el of S.querySelectorAll('.w.in,.w.fix')) {
    const text=el.parentElement;
    if(text)plain(text,text.textContent);
  }
  for(const row of box.querySelectorAll('.ln.enter,.ln.flip')){
    row.classList.remove('enter','flip');row.style.transform='';delete row._anchor;
  }
}
document.addEventListener('visibilitychange',()=>{if(document.hidden)settleMotion()});
function morph(el,text,{stagger=0,cap=captionMotion.sentence_cap_ms,size=1}={}){
  if(el.textContent===text)return;
  if(calm()){plain(el,text);return}
  if(!el._tok){const tok=chunks(el.textContent,size);el.textContent='';el._tok=tok;el._nodes=tok.map(t=>el.appendChild(document.createTextNode(t)))}
  const prev=el._tok,nodes=el._nodes,next=chunks(text,size);
  const n=prev.length,m=next.length;
  let a=0;while(a<n&&a<m&&prev[a]===next[a])a++;
  let b=0;while(b<n-a&&b<m-a&&prev[n-1-b]===next[m-1-b])b++;
  const P=prev.slice(a,n-b),N=next.slice(a,m-b),pn=P.length,nn=N.length;
  let L=null; // LCS of the changed middle, so an unchanged word after a corrected one keeps its DOM
  if(pn&&nn&&pn*nn<=4096){
    L=[];for(let i=pn;i>=0;i--){L[i]=new Uint16Array(nn+1);if(i<pn)for(let j=nn-1;j>=0;j--)L[i][j]=P[i]===N[j]?L[i+1][j+1]+1:Math.max(L[i+1][j],L[i][j+1])}
  }
  const tok=prev.slice(0,a),out=nodes.slice(0,a);
  let i=0,j=0,replaced=0,fresh=0;
  while(i<pn||j<nn){
    if(L&&i<pn&&j<nn&&P[i]===N[j]){tok.push(N[j]);out.push(nodes[a+i]);i++;j++;replaced=0}
    else if(i<pn&&(j>=nn||!L||L[i+1][j]>=L[i][j+1])){nodes[a+i].remove();i++;replaced++}
    else{
      const fix=replaced>0,w=document.createElement('span');
      if(fix)replaced--;
      w.className='w '+(fix?'fix':'in');w.textContent=N[j];
      const delay=fix?0:Math.min(cap,fresh++*stagger);if(delay)w.style.animationDelay=delay+'ms';
      el.insertBefore(w,nodes[a+i]||null);tok.push(N[j]);out.push(w);j++;
    }
  }
  el._tok=tok.concat(next.slice(m-b));el._nodes=out.concat(nodes.slice(n-b));
}
S.addEventListener('animationend',e=>{
  const w=e.target;
  if(w.classList?.contains('t')){w.parentElement.classList.remove('enter');return}
  if(!w.classList?.contains('w'))return;
  w.classList.remove('in','fix');w.style.animationDelay='';
  const el=w.parentElement;
  if(el&&el.id!=='live'&&!el.querySelector('.w.in,.w.fix'))plain(el,el.textContent);
});
function revealDelay(text,size=1){const n=chunks(text,size).length;return n>1?Math.min(captionMotion.sentence_stagger_ms,captionMotion.sentence_cap_ms/(n-1)):0} // whole sentence <= ~600 ms
// FLIP: remember where the last lines are on screen, change the DOM, then slide them from there.
function flip(mutate){
  const animate=follow&&!reducedMotion.matches&&!calm(),live=$('live');
  if(!animate){mutate(null);toBottom();return}
  const tracked=lastRows(8);
  const first=new Map(tracked.map(el=>[el,el.getBoundingClientRect().top]));
  const liveTop=live.textContent?live.getBoundingClientRect().top:null;
  mutate(liveTop);
  if(follow){cancelAnimationFrame(frame);S.scrollTop=S.scrollHeight}
  const moves=[];
  for(const el of lastRows(8)){
    const anchor=el._anchor;delete el._anchor;
    let from=first.get(el),probe=el;
    if(from===undefined&&anchor){from=anchor.top;probe=anchor.node}
    if(from===undefined)continue;
    el.classList.remove('flip');el.style.transform='';
    const dy=from-probe.getBoundingClientRect().top;
    if(Math.abs(dy)>=.5)moves.push([el,dy]);
  }
  if(!moves.length)return;
  for(const [el,dy] of moves)el.style.transform='translateY('+dy+'px)';
  void box.offsetHeight;
  for(const [el] of moves){el.classList.add('flip');el.style.transform=''}
}
box.addEventListener('transitionend',e=>{if(e.propertyName==='transform'&&e.target.parentElement===box)e.target.classList.remove('flip')});
function setLive(text){
  const live=$('live');if(text)$('empty')?.remove();
  if(text===live.textContent)return;
  flip(()=>text?morph(live,text,{stagger:captionMotion.live_stagger_ms,cap:captionMotion.live_cap_ms}):plain(live,''));
}
function addEn(m){flip(liveTop=>upsertEn(m,liveTop))}
function upsertEn(m,liveTop){
  $('empty')?.remove();
  let d=lines.get(m.id);
  if(d){
    morph(d.querySelector('.en'),m.en);
    if(m.target)d.querySelector('.translation').lang=translationLang(m.target);
    return;
  }
  d=document.createElement('div');d.className='ln transcript-pair'+(calm()?'':' enter');
  d.innerHTML='<div class="t"></div><p class="en transcript-original"></p><p class="translation transcript-translation wait">…</p>';
  const en=d.querySelector('.en'),live=$('live');
  en.lang=currentState.source==='ja'?'ja-JP':'en';d.querySelector('.t').textContent=m.stamp;
  if(live.textContent&&!calm()){
    // The live line becomes this caption: keep the words already on screen, then apply the final text.
    settleWords(live);en._tok=live._tok;en._nodes=live._nodes;en.append(...live.childNodes);
    plain(live,'');morph(en,m.en);
    // Settled partial words have no remaining animationend event to flatten them.
    if(!en.querySelector('.w.in,.w.fix'))plain(en,en.textContent);
    if(liveTop!==null)d._anchor={node:en,top:liveTop};
  }else{
    plain(live,'');morph(en,m.en,{stagger:revealDelay(m.en)});
  }
  d.querySelector('.translation').lang=translationLang(m.target||currentState.target);
  box.appendChild(d);lines.set(m.id,d);mark();
}
function addTranslation(m){
  const d=lines.get(m.id);if(!d)return;
  const z=d.querySelector('.translation');z.dataset.raw=m.translation??m.zh??'';
  const text=shownTranslation(z.dataset.raw);
  flip(()=>{
    if(z.dataset.raw===FAILED)plain(z,text);
    else if(z.classList.contains('wait')){plain(z,'');morph(z,text,{stagger:revealDelay(text,2),size:2})}
    else morph(z,text,{size:2});
    if(m.target)z.lang=translationLang(m.target);z.classList.remove('wait');
  });
}

function syncNative(){
  if(!localHost||!window.LT)return;
  native({type:'classroom',ended:!!currentState.ended,ending:!!currentState.ending,paused:!!currentState.paused,
    overlay:overlayOn,translationOnly,size,target:currentState.target,lang:UI_LANG,sharing:!!shareUrl,
    targets:[...targetSelect.options].map(option=>[option.value,option.textContent]),
    recapAvailable:!!currentState.recap_available,summary:!$('summarybtn').hidden&&!$('summarybtn').disabled,summaryCost:$('summarycost').textContent});
}
function renderClock(){
  if(!localHost&&connection)return;  // Resume from the server clock only if the guest reconnects.
  const elapsed=Math.max(0,Math.floor((currentState.ended_at||Date.now()/1000)-(currentState.started_at||Date.now()/1000)));
  const hrs=Math.floor(elapsed/3600), mins=Math.floor(elapsed/60)%60, secs=elapsed%60;
  $('elapsed').textContent=(hrs?hrs+':'+String(mins).padStart(2,'0'):mins)+':'+String(secs).padStart(2,'0');
}
function renderStatus(){
  const state=currentState;
  $('st').textContent=connection?t(connection):state.ending?t('ending'):state.paused?t('paused'):'';
}
function renderReceipt(){
  $('receipt').hidden=!currentState.ended||!receipt;
  if(!receipt)return;
  const number=new Intl.NumberFormat(UI_LANG);
  const details={sentences:number.format(receipt.sentences),words:number.format(receipt.words),folder:receipt.folder||''};
  $('receipt').textContent=t(localHost&&details.folder?'class_saved_stats':'class_stats',details);
}
function liveControls(){return localHost&&!currentState.ended&&!currentState.ending}
function renderState(s,sync=true){
  // SSE and the response to a button click can arrive in either order.
  if(s.revision<currentState.revision)return;
  currentState=s;
  if(localHost&&s.web_font&&s.web_font!==size)setSize(s.web_font);
  document.body.classList.toggle('ended',!!s.ended);
  if(s.ending||s.ended){
    shareUrl='';$('share').hidden=true;
    $('shareurl').removeAttribute('href');$('shareurl').textContent='';
  }
  $('course-title').textContent=s.title||'';$('course-title').title=s.title||'';
  $('class-source').textContent=!s.ended&&s.audio_source?t('audio_'+s.audio_source):'';
  $('active-actions').hidden=!localHost||!!s.ended;$('target').hidden=!localHost||!!s.ended;
  $('target-divider').hidden=$('target-control').hidden=targetSelect.hidden;
  $('ended-actions').hidden=!localHost||!s.ended;
  zb.hidden=localHost&&!!s.ended;renderTranslationButton();
  // v0.4.1: home is reachable during class too; leaving the page never pauses or ends the class.
  $('homebtn').hidden=!(HOME_URL&&localHost);
  $('font-buttons').hidden=localHost&&!!s.ended;
  $('more').hidden=localHost&&!!s.ended;
  $('pause-icon').textContent=s.paused?'▶':'Ⅱ';
  $('pause-label').textContent=t(s.paused?'resume':'pause');
  pauseBtn.title=$('pause-label').textContent+' (P)';
  pauseBtn.disabled=endBtn.disabled=targetSelect.disabled=!!s.ended||!!s.ending;
  updateRecapAvailability(s);
  targetSelect.value=s.target;renderTargetCaption();
  renderClock();renderStatus();renderReceipt();
  if(summaryState)renderSummary(summaryState);
  if((s.ending||s.ended)&&overlayOn){overlayOn=false;renderOverlayBtn()}
  else syncNative();
  if(sync&&s.ui_lang&&s.ui_lang!==UI_LANG&&!friendUi)applyUi(s.ui_lang);
}
function renderSummary(m){
  summaryState=m;
  if(!localHost||!currentState.ended)return;
  const b=$('summarybtn');b.hidden=false;b.disabled=!m.available||!!m.busy||!!m.done;
  const v={...(m.values||{})};if(v.cost!==undefined)v.cost=usd(v.cost);
  $('summarycost').textContent=m.estimate?t('class_estimated_cost',{cost:usd(m.estimate.cost)}):'';
  $('summaryreason').textContent=m.key?t(m.key,v):'';syncNative();
}
function renderNotice(m){
  noticeState=m;
  const notice=document.getElementById('notice');
  const errors=['audio_capture_failed','audio_permission_guide','audio_permission_unavailable','audio_overrun','operation_failed'];
  notice.classList.toggle('error',!!m.error||errors.includes(m.key));
  notice.textContent=m.key?t(m.key,m.values||{}):(m.text||'');
}

function handle(m){
  if(m.type==='appearance')return applyAppearance(m.appearance);
  if(m.type==='display')return setDisplayStyle(m.display);
  if(m.type==='state')return renderState(m);
  if(m.type==='summary')return renderSummary(m);
  if(m.type==='notice')return renderNotice(m);
  if(m.type==='partial')setLive(m.text||'');
  else if(m.type==='final'||m.type==='en')addEn(m);
  else if(m.type==='merge'){
    flip(liveTop=>{
      lines.get(m.removed)?.remove();lines.delete(m.removed);
      upsertEn(m,liveTop);
      const z=lines.get(m.id).querySelector('.translation');
      delete z.dataset.raw;plain(z,'…');z.classList.add('wait');mark();
    });
  }else if(['translation','zh'].includes(m.type))addTranslation(m);
  else if(m.type==='discard'){
    flip(()=>{lines.get(m.id)?.remove();lines.delete(m.id);mark()});
  }else if(m.type==='share'&&liveControls()){
    shareUrl=m.url;const a=$('shareurl');a.href=a.textContent=shareUrl;$('share').hidden=false;syncNative();
  }else if(m.type==='end'){
    plain($('live'),'');$('empty')?.remove();receipt=m;renderReceipt();toBottom();
  }
}
async function post(path,values={}){
  const r=await fetch(path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(values)});
  const j=await r.json();if(!r.ok)throw Error(t(j.error_key||'operation_failed'));return j;
}
async function control(action,values={}){
  try{const j=await post('/control',{action,...values});renderState(j.state);return true}
  catch(e){renderNotice({text:e.message,error:true});return false}
}
async function setUi(lang){
  if(localHost){if(await control('set_ui_lang',{ui_lang:lang}))await applyUi(lang)}
  else{friendUi=true;await applyUi(lang)}
}
let overlayOn=false;const overlayBtn=document.getElementById('overlaybtn');
function renderOverlayBtn(){const label=t(overlayOn?'overlay_close_btn':'overlay_open_btn');overlayBtn.title=label;overlayBtn.setAttribute('aria-label',label);overlayBtn.setAttribute('aria-pressed',overlayOn);syncNative()}
async function refreshOverlay(){if(!localHost)return;try{const r=await fetch('/overlay',{cache:'no-store'});if(r.ok){overlayOn=!!(await r.json()).running&&liveControls();renderOverlayBtn()}}catch(e){}}
async function toggleOverlay(){if(!liveControls())return;overlayBtn.disabled=true;try{const r=await fetch('/overlay',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({action:overlayOn?'close':'open'})});const j=await r.json();renderNotice({key:r.ok?j.message_key:j.error_key||'operation_failed',error:!r.ok});if(r.ok){overlayOn=!!j.running&&liveControls();renderOverlayBtn()}}catch(e){renderNotice({key:'operation_failed'})}finally{overlayBtn.disabled=false}};

function usd(v){return 'US$'+(v<0.01?Number(v).toFixed(3):Number(v).toFixed(2))}
async function requestSummary(){
  if(!localHost||!currentState.ended||!summaryState?.available||summaryState.busy||summaryState.done)return;
  const estimate=summaryState.estimate;
  if(estimate&&!confirm(t('summary_confirm',{cost:usd(estimate.cost),max:usd(estimate.max_cost)})))return;
  try{await post('/summarize')}catch(e){renderNotice({text:e.message,error:true})}
}
async function exportSubtitle(mode){
  if(!localHost||!currentState.ended)return;
  if(!mode){
    $('srtformat').value='bilingual';$('srterr').textContent='';$('srtdlg').showModal();return;
  }
  const result=await post('/export-srt',{mode});
  renderNotice({key:'srt_saved',values:{path:result.path}});
}
async function revealRecord(){
  if(!localHost||!currentState.ended)return;
  try{await post('/reveal')}catch(e){renderNotice({text:e.message,error:true})}
}
async function copyShare(){
  if(!localHost||!shareUrl)return;
  try{
    await post('/copy-share');
    renderNotice({key:'copied'});
  }catch(e){renderNotice({text:e.message,error:true})}
}

async function studyStream(path, body, signal, receive) {
  const response=await fetch(path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body),signal});
  if(!response.ok) throw Error(t((await response.json()).error_key||'operation_failed'));
  const reader=response.body.getReader(), decoder=new TextDecoder();
  let pending='';
  while(true){
    const {value,done}=await reader.read(); if(done)break;
    pending+=decoder.decode(value,{stream:true});
    let newline;
    while((newline=pending.indexOf('\n'))>=0){
      if(newline)receive(JSON.parse(pending.slice(0,newline)));
      pending=pending.slice(newline+1);
    }
  }
}
function jumpCaption(id){
  const line=lines.get(id);
  if(line){follow=false;line.scrollIntoView({block:'center'});}
  post('/jump',{id}).catch(()=>{});
}
function studyText(tag,text,parent){
  const node=document.createElement(tag);node.textContent=text;parent.append(node);return node;
}
const lookupDialog=$('lookup-dialog'), lookupInput=$('lookup-input');
let lookupTimer, lookupRequest, lookupSpoken='', lookupSlow=false, lookupFields={};
function lookup(){
  if(!localHost)return;
  if(window.webkit?.messageHandlers?.lt){native({type:'lookup'});return;}
  lookupInput.placeholder=t('lookup_placeholder');
  lookupDialog.showModal();lookupInput.focus();lookupInput.select();
}
function lookupAnswer(text) {
  lookupSpoken=text;lookupSlow=false;$('lookup-speak').disabled=!text;
  $('lookup-term').textContent=text;
}
function showLookupRow(row){
  if(row.error_key)$('lookup-status').textContent=t(row.error_key);
  if(row.layer==='local'){
    for(const item of row.items){
      if(item.term&&!lookupSpoken)lookupAnswer(item.term);
      if(item.id){
        const title=[item.term,t('lookup_ago',{minutes:item.minutes})].filter(Boolean).join(' · ');
        const button=studyText('button',title,$('lookup-local'));
        button.type='button';button.onclick=()=>{jumpCaption(item.id);lookupDialog.close();};
        studyText('div',item.excerpt,$('lookup-local'));
      }else studyText('div',t('lookup_glossary')+' · '+item.term,$('lookup-local'));
    }
  }else if(row.layer==='apple'||row.layer==='google'){
    if(row.text){
      if(!lookupSpoken)lookupAnswer(row.text);
      studyText('div',t('lookup_'+row.layer)+' · '+row.text,$('lookup-layers'));
    }
    if(row.hint)$('lookup-hint').textContent=t(row.hint);
  }else if(row.layer==='claude'){
    lookupFields[row.field]=row.text;
    if(row.field==='term')lookupAnswer(row.text);
    if(lookupFields.term&&lookupFields.abbreviation)$('lookup-term').textContent=lookupFields.term+' ('+lookupFields.abbreviation+')';
    $('lookup-pronunciation').textContent=[lookupFields.syllables,lookupFields.ipa].filter(Boolean).join(' · ');
    $('lookup-example').textContent=lookupFields.example||'';
  }
}
async function runLookup(){
  clearTimeout(lookupTimer);lookupRequest?.abort();
  lookupAnswer('');lookupFields={};
  for(const key of ['status','hint','local','layers','pronunciation','example'])$('lookup-'+key).replaceChildren();
  const query=lookupInput.value.trim();if(!query)return;
  const request=new AbortController();lookupRequest=request;
  $('lookup-status').textContent=t('lookup_searching');
  try{
    await studyStream('/lookup',{query},request.signal,row=>{if(!request.signal.aborted)showLookupRow(row);});
    if(!request.signal.aborted&&$('lookup-status').textContent===t('lookup_searching'))$('lookup-status').textContent='';
  }catch(error){if(!request.signal.aborted)$('lookup-status').textContent=error.message;}
}
lookupInput.addEventListener('input',()=>{lookupRequest?.abort();clearTimeout(lookupTimer);lookupTimer=setTimeout(runLookup,300);});
$('lookup-form').onsubmit=event=>{event.preventDefault();runLookup();};
$('lookup-close').onclick=()=>lookupDialog.close();
lookupDialog.onclose=()=>{clearTimeout(lookupTimer);lookupRequest?.abort();};
$('lookup-speak').onclick=()=>{
  if(!lookupSpoken)return;
  post('/speak',{text:lookupSpoken,slow:lookupSlow}).catch(error=>$('lookup-status').textContent=error.message);
  lookupSlow=!lookupSlow;
  $('lookup-speak').title=t(lookupSlow?'lookup_speak_slow':'lookup_speak');
};


const recapCard=$('recap-card'), recapButton=$('recapbtn');
const recapChoices=[...recapCard.querySelectorAll('button[data-minutes]')];
let recapRequest, recapTimer, recapMinutes, recapHover=false;
function updateRecapAvailability(state){
  recapButton.disabled=!state.recap_available||!liveControls();
  recapButton.title=t(state.recap_available?'recap':'recap_no_key');
  for(const button of recapChoices)button.textContent=t('recap_minutes',{minutes:button.dataset.minutes});
  if(state.ended||state.ending)closeRecap();
}
function resetRecapTimer(){
  clearTimeout(recapTimer);
  if(!recapHover)recapTimer=setTimeout(closeRecap,60000);
}
function closeRecap(){
  recapCard.hidden=true;recapHover=false;clearTimeout(recapTimer);recapRequest?.abort();
}
function openRecap(minutes){
  if(recapButton.disabled)return;
  recapCard.hidden=false;resetRecapTimer();
  if([1,3,5].includes(minutes))loadRecap(minutes);
}
function recapError(key){
  $('recap-status').textContent=t(key);
  $('recap-retry').hidden=key==='recap_no_key';
}
function showRecapRow(row){
  if(row.error_key){recapError(row.error_key);return;}
  if(row.layer==='window'){
    const formatter=new Intl.DateTimeFormat(UI_LANG,{hour:'numeric',minute:'2-digit'});
    const period=t(row.seconds<row.minutes*60?'recap_actual':'recap_period',
      {minutes:Math.floor(row.seconds/60),seconds:row.seconds%60});
    $('recap-time').textContent=period+' · '+formatter.format(row.start*1000)+'–'+formatter.format(row.end*1000);
  }else if(row.layer==='item'){
    const section=$(row.kind==='important'?'recap-important':'recap-points');
    section.hidden=false;
    const listItem=studyText('li','',section.querySelector('ul'));
    const button=studyText('button',row.text,listItem);
    button.type='button';button.className='recap-line';button.onclick=()=>jumpCaption(row.jump);
  }
}
async function loadRecap(minutes){
  recapRequest?.abort();recapMinutes=minutes;
  const request=new AbortController();recapRequest=request;
  for(const section of ['recap-important','recap-points']){
    $(section).hidden=true;$(section).querySelector('ul').replaceChildren();
  }
  for(const button of recapChoices)button.setAttribute('aria-pressed',String(Number(button.dataset.minutes)===minutes));
  $('recap-time').textContent='';$('recap-status').textContent=t('recap_loading');$('recap-retry').hidden=true;
  try{
    await studyStream('/recap',{minutes},request.signal,row=>{if(!request.signal.aborted)showRecapRow(row);});
    if(!request.signal.aborted&&$('recap-status').textContent===t('recap_loading'))$('recap-status').textContent='';
  }catch{
    if(!request.signal.aborted)recapError('recap_failed');
  }
}
for(const button of recapChoices)button.onclick=()=>loadRecap(Number(button.dataset.minutes));
recapButton.onclick=()=>openRecap();
$('recap-close').onclick=closeRecap;
$('recap-retry').onclick=()=>loadRecap(recapMinutes);
recapCard.addEventListener('mouseenter',()=>{recapHover=true;clearTimeout(recapTimer);});
recapCard.addEventListener('mouseleave',()=>{recapHover=false;resetRecapTimer();});

window.LT={
  pause:()=>liveControls()&&control('pause'),
  resume:()=>liveControls()&&control('resume'),
  togglePause:()=>currentState.paused?window.LT.resume():window.LT.pause(),
  end:()=>liveControls()&&control('end'),
  toggleOverlay,toggleTranslation,resize,
  toggleOnly(){translationOnly=!translationOnly;document.body.classList.toggle('native-translation-only',translationOnly);renderTranslationButton();toBottom();syncNative()},
  useNativeToolbar(enabled){document.body.classList.toggle('native-toolbar',enabled);toBottom()},
  setTarget:target=>liveControls()&&control('set_target',{target}),
  lookup, openRecap, setUi,latest,copyShare,requestSummary,exportSubtitle,revealRecord,
  home:()=>{if(localHost&&HOME_URL)location.href=HOME_URL+'#start'},
};
for(const [id,action] of Object.entries({pausebtn:'togglePause',endbtn:'end',overlaybtn:'toggleOverlay',lookupbtn:'lookup',
  zhbtn:localHost?'toggleOnly':'toggleTranslation',latest:'latest','menu-latest':'latest',copy:'copyShare',summarybtn:'requestSummary',
  exportbtn:'exportSubtitle',revealbtn:'revealRecord',homebtn:'home'})){
  $(id).onclick=()=>window.LT[action]();
}
$('up').onclick=()=>window.LT.resize(4);$('dn').onclick=()=>window.LT.resize(-4);
function renderTargetCaption(){$('target-caption').textContent=targetSelect.selectedOptions[0]?.textContent||''}
targetSelect.onchange=async()=>{
  renderTargetCaption();
  if(!await window.LT.setTarget(targetSelect.value)){targetSelect.value=currentState.target;renderTargetCaption()}
};
uiSelect.onchange=()=>window.LT.setUi(uiSelect.value);
$('srtcancel').onclick=()=>$('srtdlg').close();
$('srtform').onsubmit=async event=>{
  event.preventDefault();
  const submit=event.submitter||$('srtform').querySelector('[type=submit]');
  submit.disabled=true;$('srterr').textContent='';
  try{await window.LT.exportSubtitle($('srtformat').value);$('srtdlg').close()}
  catch(e){$('srterr').textContent=e.message}
  finally{submit.disabled=false}
};
let since=0,pollFailedAt=null,pollDelay=700;
function guestStatus(key){
  connection=key;$('dot').classList.remove('on');renderStatus();
}
async function poll(){
  const request=new AbortController(),timeout=setTimeout(()=>request.abort(),10000);
  try{
    const r=await fetch(P+'/poll?since='+since,{cache:'no-store',signal:request.signal});
    if(r.status===404||r.status===410)return guestStatus('share_link_unavailable');
    if(!r.ok)throw Error();
    const j=await r.json();
    connection='';renderStatus();$('dot').classList.add('on');
    if(since===0||j.msgs.length>20)instantUntil=performance.now()+300;
    j.msgs.forEach(handle);applyAppearance(j.appearance);setDisplayStyle(j.display);since=j.next;
    if(j.partial!==$('live').textContent)handle({type:'partial',text:j.partial});
    if(currentState.ended||receipt)return guestStatus('ended');
    pollFailedAt=null;pollDelay=700;
  }catch{
    // A closed tunnel and a network outage can look identical. Never infer class end from either.
    pollFailedAt??=Date.now();
    if(Date.now()-pollFailedAt>=60000)return guestStatus('share_link_unavailable');
    guestStatus('reconnecting');
    setTimeout(poll,pollDelay);pollDelay=Math.min(10000,pollDelay*2);return;
  }finally{clearTimeout(timeout)}
  setTimeout(poll,700);
}
function connect(){
  if(!localHost){if(P)poll();return}
  const events=new EventSource('/events');
  events.onopen=()=>{replaying=true;settleMotion();connection='';$('dot').classList.add('on');renderStatus()};
  events.addEventListener('replay-complete',()=>{replaying=false});
  events.onmessage=e=>handle(JSON.parse(e.data));
  events.onerror=()=>{if(!currentState.ended){connection='disconnected';$('dot').classList.remove('on');renderStatus()}};
}
if(localHost){
  refreshOverlay();setInterval(()=>{if(!currentState.ended)refreshOverlay()},2000);
  setInterval(()=>fetch('/heartbeat',{method:'POST'}).catch(()=>{}),5000);
  addEventListener('pagehide',()=>navigator.sendBeacon('/close',''));
}
addEventListener('keydown',e=>{
  if(e.repeat||e.ctrlKey||e.metaKey||e.altKey||['INPUT','SELECT','TEXTAREA'].includes(e.target.tagName)||$('srtdlg').open)return;
  if(e.key.toLowerCase()==='p'&&liveControls()){e.preventDefault();window.LT.togglePause()}
  if(e.key==='+'||e.key==='=')window.LT.resize(4);
  if(e.key==='-')window.LT.resize(-4);
  if(e.key==='End'){e.preventDefault();window.LT.latest()}
});
setInterval(renderClock,1000);renderUi();sendNativeAppearance();connect();
