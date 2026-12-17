let UI_LANG={{LANG_JSON}}, T={{STRINGS_JSON}}, B={{BOOT_JSON}};
const TARGET_NAMES={{TARGET_NAMES_JSON}}, SOURCE_NAMES={{SOURCE_NAMES_JSON}}, SOURCE_TARGETS={{SOURCE_TARGETS_JSON}};
const $=id=>document.getElementById(id);
const FEATURES=[['◉','live'],['⇄','langs'],['▭','overlay'],['⌕','lookup'],['⏪','recap'],['❚❚','pause'],['↺','resume'],['✦','summary'],['⇪','share'],['( )','terms'],['≡','glossary']];
let view='start',records=[],jobs={},previousTimer=0,recordsTimer=0,recordsTicket=0;
const hasNative=!!window.webkit?.messageHandlers?.lt;
const settingsNav=$('settings-nav'),settingsTab=document.querySelector('[data-view=settings]');
const settingsPages=[...settingsNav.querySelectorAll('[data-view]')].map(b=>b.dataset.view);
let lastSettings='settings-general';
function t(k,v={}){let s=T[k]||k;for(const [a,b] of Object.entries(v))s=s.replaceAll('{'+a+'}',String(b));return s}
function native(m){try{window.webkit.messageHandlers.lt.postMessage(m)}catch(e){}}
{{THEME_SCRIPT}}
const themeButtons=[...document.querySelectorAll('[data-theme-choice]')];
let savedTheme=B.appearance, displayedTheme=B.appearance, pendingThemes=0;
let appearanceWrites=Promise.resolve(), appearanceVersion=0;
const customFields={accent:'accent_custom',text_color:'text_color_custom',translation_color:'translation_color_custom'};
function currentAppearance(){return {...displayedTheme}}
function renderAppearance(theme){
  displayedTheme=theme;
  applyAppearance(theme);
  for(const b of themeButtons){
    const {themeChoice:key,label,value}=b.dataset;
    const lightName=label+'_light';
    const name=t(theme.mode==='light'&&key==='text_color'&&T[lightName]?lightName:label);
    const selected=theme[key]===value;
    b.setAttribute('aria-pressed',selected);
    b.setAttribute('aria-label',name);b.title=name;
    if(b.classList.contains('swatch')){
      const color=theme[customFields[key]]||B.config[customFields[key]];
      if(value==='custom')b.style.setProperty('--chosen-color',color);
      if(selected)$('swatch-'+key).textContent=name+(value==='custom'?' · '+color.toUpperCase():'');
    }
  }
  updateContrast();
}
function sameAppearance(a,b){
  return Object.keys({...a,...b}).every(key=>a[key]===b[key]);
}
async function syncAppearance(){
  if(pendingThemes||colorRole)return;
  const version=++appearanceVersion;
  try{
    const j=await api('/api/appearance');
    if(j.appearance&&!pendingThemes&&!colorRole&&version===appearanceVersion&&!sameAppearance(savedTheme,j.appearance)){
      savedTheme=j.appearance;renderAppearance(savedTheme);
    }
  }catch(e){}
}
function queueAppearance(patch){
  const next={...currentAppearance(),...patch};
  if(patch.appearance&&patch.appearance!=='system')next.mode=patch.appearance;
  const version=++appearanceVersion;
  pendingThemes++;
  renderAppearance(next);
  appearanceWrites=appearanceWrites.then(async()=>{
    try{
      const j=await api('/api/config',patch);
      savedTheme=j.appearance;
      for(const field of Object.values(customFields))if(j.config?.[field])B.config[field]=j.config[field];
    }catch(e){toast(e.message)}
    finally{pendingThemes--;if(version===appearanceVersion&&!colorRole)renderAppearance(savedTheme)}
  });
}
for(const b of themeButtons)b.onclick=()=>{
  const {themeChoice:key,value}=b.dataset;
  if(value==='custom'){openColor(b);return}
  if(b.getAttribute('aria-pressed')==='true')return;
  queueAppearance({[key]:value});
};
async function watchAppearance(){await syncAppearance();setTimeout(watchAppearance,700)}
setTimeout(watchAppearance,700);

function closePopovers(){
  for(const panel of document.querySelectorAll('dialog.popover[open]'))panel.close();
}
for(const panel of document.querySelectorAll('dialog.popover')){
  panel.querySelector('.close-popover').onclick=()=>panel.close();
  panel.addEventListener('click',e=>{
    if(e.target!==panel)return;
    const {left,right,top,bottom}=panel.getBoundingClientRect();
    if(e.clientX<left||e.clientX>right||e.clientY<top||e.clientY>bottom)panel.close();
  });
}
addEventListener('resize',closePopovers);
$('main').addEventListener('scroll',closePopovers);

const colorPanel=$('color-popover'),colorSquare=$('color-square'),hexBox=$('color-hex'),hueBox=$('color-hue');
let colorRole='',colorStart='',colorAnchor=null,hsv=[0,0,1],colorPointer=null,colorTimer=0;
const clamp01=x=>Math.max(0,Math.min(1,x));
function hexToHsv(hex){
  const [r,g,b]=hex.slice(1).match(/../g).map(c=>parseInt(c,16)/255);
  const max=Math.max(r,g,b),min=Math.min(r,g,b),delta=max-min;
  let hue=0;
  if(delta)hue=(max===r?(g-b)/delta:max===g?2+(b-r)/delta:4+(r-g)/delta)*60;
  return [(hue+360)%360,max?delta/max:0,max];
}
function hsvToHex([h,s,v]){
  const channel=n=>{
    const k=(n+h/60)%6;
    return Math.round(255*(v-v*s*Math.max(0,Math.min(k,4-k,1)))).toString(16).padStart(2,'0');
  };
  return '#'+channel(5)+channel(3)+channel(1);
}
function updateContrast(){
  const translation=getComputedStyle($('preview-translation')).color;
  const background=getComputedStyle($('appearance-preview')).backgroundColor;
  const ratio=contrastRatio(translation,background);
  const formatted=new Intl.NumberFormat(UI_LANG,{minimumFractionDigits:1,maximumFractionDigits:1}).format(ratio);
  $('color-contrast').textContent=t('color_contrast',{ratio:formatted});
  $('color-contrast').classList.toggle('warn',ratio<4.5);
}
function drawColor(hex,writeInput=true){
  colorPanel.style.setProperty('--hue',hsv[0]);
  colorPanel.style.setProperty('--saturation',hsv[1]*100+'%');
  colorPanel.style.setProperty('--darkness',(1-hsv[2])*100+'%');
  colorPanel.style.setProperty('--picked',hex);
  hueBox.value=Math.floor(hsv[0]);
  if(writeInput)hexBox.value=hex.toUpperCase();
  hexBox.removeAttribute('aria-invalid');
  renderAppearance({...currentAppearance(),[colorRole]:'custom',[customFields[colorRole]]:hex});
}
function commitColor(){
  clearTimeout(colorTimer);
  if(!colorRole)return;
  const field=customFields[colorRole],hex=currentAppearance()[field];
  if(colorStart===hex&&savedTheme[colorRole]==='custom')return;
  colorStart=hex;
  queueAppearance({[colorRole]:'custom',[field]:hex});
}
function editColor(hex,writeInput=true){
  drawColor(hex,writeInput);
  clearTimeout(colorTimer);colorTimer=setTimeout(commitColor,180);
}
function openColor(button){
  if(colorPanel.open)return;
  if(colorRole)commitColor();
  colorRole=button.dataset.themeChoice;colorAnchor=button;
  const field=customFields[colorRole];
  const hex=currentAppearance()[field]||B.config[field];
  colorStart=hex;hsv=hexToHsv(hex);
  drawColor(hex);
  colorPanel.showModal();
  const anchor=button.getBoundingClientRect(), panel=colorPanel.getBoundingClientRect();
  const left=anchor.left-panel.width-12;
  const top=left>=12?anchor.top:anchor.bottom+8;
  colorPanel.style.left=Math.max(12,Math.min(left,innerWidth-panel.width-12))+'px';
  colorPanel.style.top=Math.max(12,Math.min(top,innerHeight-panel.height-12))+'px';
  commitColor();
}
colorPanel.addEventListener('close',()=>{
  if(colorPanel.open||!colorRole)return;
  commitColor();
  const anchor=colorAnchor;
  colorRole='';colorAnchor=null;
  if(anchor?.getClientRects().length)anchor.focus({preventScroll:true});
});
function moveSquare(event){
  const rect=colorSquare.getBoundingClientRect();
  hsv[1]=clamp01((event.clientX-rect.left)/rect.width);
  hsv[2]=1-clamp01((event.clientY-rect.top)/rect.height);
  drawColor(hsvToHex(hsv));
}
colorSquare.addEventListener('pointerdown',e=>{
  if(e.button!==0)return;
  e.preventDefault();colorSquare.focus();colorPointer=e.pointerId;colorSquare.setPointerCapture(e.pointerId);moveSquare(e);
});
colorSquare.addEventListener('pointermove',e=>{if(colorPointer===e.pointerId)moveSquare(e)});
colorSquare.addEventListener('lostpointercapture',()=>{colorPointer=null;commitColor()});
colorSquare.onkeydown=e=>{
  const offsets={ArrowLeft:[-.025,0],ArrowRight:[.025,0],ArrowUp:[0,.025],ArrowDown:[0,-.025]}[e.key];
  if(!offsets)return;
  e.preventDefault();hsv[1]=clamp01(hsv[1]+offsets[0]);hsv[2]=clamp01(hsv[2]+offsets[1]);editColor(hsvToHex(hsv));
};
hueBox.oninput=()=>{hsv[0]=+hueBox.value;editColor(hsvToHex(hsv))};
hueBox.onchange=commitColor;
hexBox.oninput=()=>{
  const hex='#'+hexBox.value.trim().replace(/^#/,'');
  if(!/^#[a-f0-9]{6}$/i.test(hex)){hexBox.setAttribute('aria-invalid','true');return}
  hsv=hexToHsv(hex);editColor(hex.toLowerCase(),false);
};
hexBox.onchange=()=>{commitColor();if(colorRole)drawColor(currentAppearance()[customFields[colorRole]])};

let storageTicket=0;
function storageSize(bytes){
  const units=['B','KB','MB','GB','TB'];
  let unit=0;
  while(bytes>=1000&&unit<units.length-1){bytes/=1000;unit++;}
  return new Intl.NumberFormat(UI_LANG,{maximumFractionDigits:unit?1:0}).format(bytes)+' '+units[unit];
}
async function loadStorage(){
  const ticket=++storageTicket;
  $('storage-status').textContent=t('storage_calculating');
  try{
    const result=await api('/api/storage');
    if(ticket!==storageTicket)return;
    for(const label of document.querySelectorAll('[data-storage-size]'))label.textContent=storageSize(result.sizes[label.dataset.storageSize]);
    for(const button of document.querySelectorAll('[data-storage-action]')){
      const {storageAction,storageKind}=button.dataset;
      button.disabled=storageAction==='reveal'?!result.available[storageKind]:!result.sizes[storageKind];
    }
    $('storage-status').textContent='';
  }catch(error){if(ticket===storageTicket)$('storage-status').textContent=error.message;}
}
for(const button of document.querySelectorAll('[data-storage-action]')){
  button.onclick=async()=>{
    const {storageAction:action,storageKind:kind}=button.dataset;
    button.disabled=true;
    try{
      await api('/api/storage',{kind,action});
      if(action==='clean')await loadStorage();
      else button.disabled=false;
    }catch(error){button.disabled=false;$('storage-status').textContent=error.message;}
  };
}

async function api(path,body){
  const r=await fetch(path,{method:body===undefined?'GET':'POST',headers:body===undefined?{}:{'Content-Type':'application/json'},body:body===undefined?undefined:JSON.stringify(body),cache:'no-store'});
  const j=await r.json().catch(()=>({}));
  if(!r.ok){const e=new Error(t(j.error_key||'operation_failed'));e.key=j.error_key;e.detail=j.detail||'';throw e}
  return j}
function toast(text){const e=$('toast');e.textContent=text;e.classList.add('on');clearTimeout(toast.h);toast.h=setTimeout(()=>e.classList.remove('on'),2200)}
function show(name,fromHash){
  if(name==='settings')name=lastSettings;
  if(name==='settings-archive')name='settings-storage';
  if(!['start','records','features','about',...settingsPages].includes(name))name='start';
  view=name;
  const settingsOpen=settingsPages.includes(name);
  if(settingsOpen)lastSettings=name;
  settingsNav.hidden=!settingsOpen;settingsTab.setAttribute('aria-expanded',settingsOpen);
  for(const section of document.querySelectorAll('.view'))section.hidden=section.id!=='view-'+name;
  for(const b of document.querySelectorAll('.tab')){
    if(b.dataset.view===name)b.setAttribute('aria-current','page');else b.removeAttribute('aria-current');
  }
  if(!fromHash&&location.hash!=='#'+name)history.replaceState(null,'','#'+name);
  clearTimeout(recordsTimer);
  $('records-sortmenu').open=false;closePopovers();
  if(name==='records')loadRecords();
  if(name==='start'){checkSession();checkGlossary()}
  if(settingsOpen){renderSettings();syncLive()}
  if(name==='settings-translation')refreshKey();
  if(name==='settings-storage')loadStorage();
  if(name==='about')renderAbout();
  $('main').scrollTo(0,0);
}
// Move one background per group. Only selection and geometry changes schedule layout work.
function trackSelection(group, selector){
  const marker=document.createElement('span');
  marker.className='selection-marker';marker.hidden=true;marker.setAttribute('aria-hidden','true');
  group.prepend(marker);
  let previous=null;
  const update=()=>{
    const button=group.querySelector(selector);
    if(!button?.offsetWidth){
      marker.hidden=true;
      group.classList.remove('selection-tracked','selection-moving');
      previous=null;
      return;
    }
    const parent=group.getBoundingClientRect(),box=button.getBoundingClientRect();
    const width=button.offsetWidth,height=button.offsetHeight;
    if(previous&&previous!==button)group.classList.add('selection-moving');
    previous=button;
    const coords={
      x:box.left+(box.width-width)/2-parent.left-group.clientLeft+group.scrollLeft,
      y:box.top+(box.height-height)/2-parent.top-group.clientTop+group.scrollTop,
      width,height,
    };
    for(const [axis,value] of Object.entries(coords))marker.style.setProperty('--choice-'+axis,value+'px');
    marker.hidden=false;
    group.classList.add('selection-tracked');
  };
  const attrs=new MutationObserver(changes=>{
    if(changes.some(change=>change.target!==marker))update();
  });
  attrs.observe(group,{subtree:true,attributes:true,attributeFilter:['aria-current','aria-pressed','hidden']});
  const box=new ResizeObserver(update);
  box.observe(group);
  for(const button of group.querySelectorAll('button'))box.observe(button);
  update();
}
trackSelection($('side'),'.tab[aria-current=page]');
document.querySelectorAll('.segments').forEach(group=>trackSelection(group,'button[aria-pressed=true]'));

function renderUi(){
  document.documentElement.lang=UI_LANG;document.title=t('app_title');
  document.querySelectorAll('[data-i18n]').forEach(e=>e.textContent=t(e.dataset.i18n));
  document.querySelectorAll('[data-aria]').forEach(e=>{e.setAttribute('aria-label',t(e.dataset.aria));e.title=t(e.dataset.aria)});
  document.querySelectorAll('[data-placeholder]').forEach(e=>e.placeholder=t(e.dataset.placeholder));
  $('set-ui').value=UI_LANG;
  renderFeatures();renderRecords();renderSettings();renderFontChoices();renderAbout();renderPrevious();renderRunning();renderAudio();
  renderKeySettings();
  renderAppearance(pendingThemes||colorRole?currentAppearance():savedTheme);
  native({type:'ui_lang',lang:UI_LANG});
}
let languageVersion=0, languageWrites=Promise.resolve();
async function setUi(lang){
  const version=++languageVersion;
  try{
    const j=await api('/i18n?ui_lang='+encodeURIComponent(lang));
    const write=languageWrites.then(async()=>{
      if(version!==languageVersion)return;
      await api('/api/config',{ui_lang:lang});
      T=j.strings;UI_LANG=lang;renderUi();toast(t('saved'));
    });
    languageWrites=write.catch(()=>{});
    await write;
  }catch(e){
    if(version===languageVersion){toast(e.message);$('set-ui').value=UI_LANG}
  }
}
function renderFeatures(){
  $('featgrid').replaceChildren(...FEATURES.map(([g,k])=>{const d=document.createElement('div');d.className='card feat';
    d.innerHTML='<div class="ico"></div><div><h3></h3><p></p></div>';d.querySelector('.ico').textContent=g;
    d.querySelector('h3').textContent=t(['lookup','recap'].includes(k)?k:'feat_'+k+'_title');d.querySelector('p').textContent=t('feat_'+k+'_body');return d}))}
const root=document.documentElement;
const fontGroups={original_font:'original',translation_font:'translation',translation_font_ko:'translation_ko'};
const availableFonts={original_font:[],translation_font:[],translation_font_ko:[]};
const fontDownloads=new Map();
const fontDetection=Promise.all(Object.entries(fontGroups).map(async([key,section])=>{
  const results=await Promise.all(B.fonts[section].map(async font=>{
    if(font.css.trim().startsWith('system-ui'))return font;
    try{
      const localName=name=>'local("'+name.replaceAll('"','\\"')+'")';
      await new FontFace('lt-probe-'+font.id,[font.postscript,font.family].filter(Boolean).map(localName).join(', ')).load();
      return font;
    }catch(e){return font.downloadable&&hasNative?{...font,needsDownload:true}:null}
  }));
  availableFonts[key]=results.filter(Boolean);
}));
const rangeBindings={
  'line-height':()=> $('line-kind').value,
  'translation-gap':()=> 'translation_gap',
  'sentence-gap':()=> 'sentence_gap',
  'of':()=> 'overlay_font',
  'oo':()=> 'overlay_opacity',
  'wf':()=> 'web_font',
};
const shortcutKeys=['lookup','recap_1','recap_3','recap_5'];
let occupiedShortcuts=new Set();
function renderShortcutStatus(){
  for(const key of shortcutKeys){
    const preference='hotkey_'+key;
    const status=document.querySelector('[data-hotkey-status="'+preference+'"]');
    status.textContent=B.config[preference]&&occupiedShortcuts.has(preference)?t('hotkey_occupied'):'';
  }
}
const switchBindings={
  ...Object.fromEntries(shortcutKeys.map(key=>['hotkey-'+key,'hotkey_'+key])),
  'overlay-caption-motion':'overlay_caption_motion','overlay-translation-only':'overlay_translation_only','menu-bar-icon':'menu_bar_icon',
  'menu-bar-timer':'menu_bar_timer','menu-bar-keep-running':'menu_bar_keep_running',
};
const glassBlur={clear:4,standard:14,frosted:28};
function applySettingsPreview(){
  const c=B.config;
  const korean=c.target==='ko-KR';
  document.querySelectorAll('.preview-translation').forEach(e=>{
    e.lang=korean?'ko-KR':t('appearance_sample_language');
    e.textContent=korean?B.korean_preview[e.dataset.i18n]:t(e.dataset.i18n);
  });
  const style={...B.display};
  for(const [key,section] of Object.entries(fontGroups)){
    const font=B.fonts[section].find(entry=>entry.id===c[key]);
    style[key.replaceAll('_','-')]=font.css;
  }
  style['original-weight']=c.original_weight;
  style['original-line-height']=c.original_line_height;
  style['translation-line-height']=c.translation_line_height;
  style['translation-gap']=c.translation_gap+'px';
  style['sentence-gap']=c.sentence_gap+'px';
  style['glass-blur']=glassBlur[c.toolbar_blur]+'px';
  style['glass-level']=c.toolbar_blur;
  style.material=c.toolbar_material;
  setDisplayStyle(style);
  root.style.setProperty('--type-size',Math.max(19,c.web_font*.58)+'px');
  root.style.setProperty('--record-size',Math.max(16,Math.round(c.web_font*.55))+'px');
  root.style.setProperty('--overlay-opacity',c.overlay_opacity+'%');
  root.style.setProperty('--overlay-blur',Math.min(c.overlay_glass,50)*.28+'px');
  root.style.setProperty('--preview-glass-alpha',(23+Math.min(c.overlay_glass,50)*.62+Math.max(0,c.overlay_glass-50)*.38)+'%');
  const overlay=$('view-settings-overlay');
  overlay.classList.toggle('translation-only',c.overlay_translation_only);
  root.style.setProperty('--overlay-preview-size',c.overlay_font+'px');
  $('frost-row').hidden=c.overlay_style!=='glass';$('opacity-row').hidden=c.overlay_style!=='flat';
  for(const button of $('toolbar-blur-row').querySelectorAll('button'))button.disabled=c.toolbar_material==='solid';
}
function renderFontChoices(){
  const translationKey=B.config.target==='ko-KR'?'translation_font_ko':'translation_font';
  for(const key of ['original_font',translationKey]){
    const fonts=availableFonts[key];
    const container=$(key==='original_font'?'original-font':'translation-font');
    const focused=container.contains(document.activeElement)?document.activeElement.closest('[data-font-row]'):null;
    const focusedId=focused?.dataset.fontRow;
    const focusedCancel=document.activeElement?.classList.contains('font-cancel');
    container.replaceChildren(...fonts.map(font=>{
      const button=document.createElement('button'),name=document.createElement('span');
      button.type='button';button.className='font-choice';button.dataset.value=font.id;button.dataset.fontKey=key;
      button.setAttribute('aria-pressed',font.id===B.config[key]);
      name.style.fontFamily=font.css;name.textContent=font.names?.[UI_LANG]||font.name;
      button.append(name);
      if(font.default){const note=document.createElement('small');note.textContent=t('font_system_default');button.append(note)}
      const row=document.createElement('div');row.className='font-row';row.dataset.fontRow=font.id;row.append(button);
      if(font.needsDownload){
        const state=fontDownloads.get(font.id),note=document.createElement('small');
        if(state?.status==='progress'){
          const progress=document.createElement('progress');
          progress.max=100;progress.value=state.percent;
          note.className='font-progress';
          note.textContent=t('font_downloading',{percent:state.percent});
          progress.setAttribute('aria-label',note.textContent);
          note.prepend(progress);
          button.setAttribute('aria-disabled','true');
          const cancel=document.createElement('button');
          cancel.type='button';cancel.className='font-cancel';cancel.textContent='×';
          cancel.title=t('cancel');cancel.setAttribute('aria-label',t('cancel'));
          cancel.onclick=()=>native({type:'font_cancel',id:font.id});
          row.append(cancel);
        }else{
          note.className='font-download';
          note.textContent=t(state?.status==='failed'?'font_download_failed':'font_download');
          note.insertAdjacentHTML('afterbegin','<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="8" cy="8" r="6.25"/><path d="M8 4.9v6.2m-2.3-2.4L8 11.1l2.3-2.4"/></svg>');
        }
        button.append(note);
      }
      button.onclick=()=>{
        if(!font.needsDownload)return changePreference(key,font.id);
        if(fontDownloads.get(font.id)?.status==='progress')return;
        fontDownloads.set(font.id,{status:'progress',percent:0});renderFontChoices();
        native({type:'font_download',id:font.id});
      };
      return row;
    }));
    if(focusedId){
      const row=Array.from(container.children).find(entry=>entry.dataset.fontRow===focusedId);
      const selector=focusedCancel?'.font-cancel':'.font-choice';
      (row?.querySelector(selector)||row?.querySelector('.font-choice'))?.focus({preventScroll:true});
    }
  }
}
function updateRange(id){
  const key=id==='og'?'overlay_glass':rangeBindings[id](),desc=B.fonts.spacing[key],input=$(id),value=B.config[key];
  if(desc){input.min=desc.min;input.max=desc.max;input.step=desc.step}
  input.value=value;
  const position=100*(Number(input.value)-Number(input.min))/(Number(input.max)-Number(input.min));
  input.style.setProperty('--range-fill',position+'%');
  const unit=key.endsWith('_gap')||key==='web_font'?' px':key==='overlay_font'?' pt':key==='overlay_opacity'?'%':'';
  $(id+'-v').textContent=new Intl.NumberFormat(UI_LANG,{maximumFractionDigits:2}).format(value)+unit;
  if(id==='og'){
    const tier=({0:'glass_clear',50:'glass_standard',100:'glass_frosted'})[value];
    input.setAttribute('aria-valuetext',tier?value+' · '+t(tier):String(value));
  }
}
function renderSettings(){
  const c=B.config;
  for(const id of Object.keys(rangeBindings))updateRange(id);
  updateRange('og');
  for(const [id,key] of Object.entries(switchBindings))$(id).checked=!!c[key];
  renderShortcutStatus();
  for(const b of document.querySelectorAll('[data-pref]'))b.setAttribute('aria-pressed',String(c[b.dataset.pref])===b.dataset.value);
  for(const b of document.querySelectorAll('[data-font-key]'))b.setAttribute('aria-pressed',c[b.dataset.fontKey]===b.dataset.value);
  $('set-ui').value=UI_LANG;$('set-target').value=c.target;$('set-audio').value=c.audio_source;
  if(document.activeElement!==$('set-dir'))$('set-dir').value=c.archive_dir||'';
  const engine=t(B.engine?'engine_claude':'engine_google'),chip=$('engine-chip');
  chip.className='chip '+(B.engine?'ok':'warn');chip.textContent=engine;$('side-engine').textContent=engine;
  $('choose').hidden=!hasNative;
  applySettingsPreview();
  native({type:'native_preferences',preferences:Object.fromEntries(
    ['menu_bar_icon','menu_bar_timer','menu_bar_keep_running','toolbar_material','toolbar_blur','overlay_style',...shortcutKeys.map(key=>'hotkey_'+key)].map(key=>[key,c[key]]))});
}
fontDetection.then(()=>{if(hasNative)native({type:'font_catalog'});else renderFontChoices()});
function renderAbout(){$('about-ver').textContent=t('about_version',{version:B.version})+' · '+B.copyright}
// v0.4.1: a class keeps recording while the window shows home. Only one class at a time, so the start
// button becomes "Back to class" and the banner shows the live timer.
const classLive=()=>!!(B.session&&B.session.running&&!B.session.ended);
function renderRunning(){
  const s=B.session,live=classLive();$('running').hidden=!live;
  const end=$('running-end');end.disabled=!!s?.ending||end.dataset.busy==='1';
  end.textContent=t(s?.ending?'ending':'end');
  $('running-ov').textContent=t(s&&s.overlay?'overlay_close_btn':'overlay_open_btn');$('running-ov').setAttribute('aria-pressed',!!(s&&s.overlay));
  if(s&&s.running)$('running-text').textContent=t('session_running',{title:s.title||''});
  renderRunningClock();
  const btn=$('startbtn');btn.classList.toggle('return',live);
  if(!btn.disabled)$('startlabel').textContent=t(live?'session_return':'start_class')}
function renderRunningClock(){
  const s=B.session,clock=$('running-clock');
  if(!classLive()||!s.started_at){clock.textContent='';return}
  const e=Math.max(0,Math.floor(Date.now()/1000-s.started_at)),h=Math.floor(e/3600),m=Math.floor(e/60)%60,sec=e%60;
  clock.textContent=(h?h+':'+String(m).padStart(2,'0'):m)+':'+String(sec).padStart(2,'0');
  clock.classList.toggle('paused',!!s.paused)}
setInterval(()=>{if(view==='start'&&!document.hidden)renderRunningClock()},1000);
async function checkSession(){try{B.session=await api('/api/session');renderRunning()}catch(e){}}
function renderPrevious(){
  $('resume-row').hidden=!B.previous}
let glossaryTicket=0,previousTicket=0,promptTicket=0;
const promptPanel=$('prompt-popover'),promptButton=$('gloss-prompt');
const currentTitle=()=> $('title').value.trim()||t('course_default');
const glossaryInputs=()=>({title:currentTitle(),source:$('source').value,target:$('target').value,ui_lang:UI_LANG});
async function checkGlossary(){
  const ticket=++glossaryTicket,title=currentTitle();
  try{
    const j=await api('/api/glossary?title='+encodeURIComponent(title));
    if(ticket!==glossaryTicket||title!==currentTitle())return;
    B.glossary=j;$('gloss-note').textContent=t('glossary_terms',{count:j.count});
  }catch(e){}
}
async function checkPrevious(){
  checkGlossary();
  const title=$('title').value.trim(),source=$('source').value,ticket=++previousTicket;
  try{
    const j=await api('/api/previous?title='+encodeURIComponent(title)+'&source='+encodeURIComponent(source));
    if(ticket!==previousTicket||title!==$('title').value.trim()||source!==$('source').value)return;
    B.previous=j.found;renderPrevious();
  }catch(e){}
}
async function openPrompt(){
  if(promptPanel.open)return;
  const ticket=++promptTicket;
  try{
    const j=await api('/api/glossary/prompt?'+new URLSearchParams(glossaryInputs()));
    if(view!=='start'||ticket!==promptTicket)return;
    const path=document.createElement('code'), tail=document.createElement('span');
    path.textContent=j.path;path.tabIndex=0;tail.textContent=j.after;tail.className='prompt-continuation';
    $('prompt-text').replaceChildren(j.before,path,tail);
    promptPanel.showModal();promptButton.setAttribute('aria-expanded','true');
  }catch(e){if(ticket===promptTicket)toast(e.message)}
}
promptPanel.addEventListener('close',()=>{
  promptButton.setAttribute('aria-expanded',String(promptPanel.open));
  if(!promptPanel.open&&view==='start')promptButton.focus({preventScroll:true});
});
promptButton.onclick=openPrompt;
$('prompt-copy').onclick=async()=>{
  try{await api('/api/glossary/copy',glossaryInputs());toast(t('copied'));promptPanel.close()}
  catch(e){toast(e.message)}
};
function refreshOnFocus(){
  syncAppearance();if(hasNative)native({type:'permissions'});
  if(view==='start')checkGlossary();
  if(view==='records')loadRecords();
}
addEventListener('focus',refreshOnFocus);
document.addEventListener('visibilitychange',()=>{if(!document.hidden)refreshOnFocus()});
function renderAudio(){
  const a=B.audio||{supported:false,apps:[]}, mode=$('audio-source').value;
  for(const button of document.querySelectorAll('[data-audio]')){
    button.disabled=button.dataset.audio!=='microphone'&&!a.supported;
    button.setAttribute('aria-pressed',button.dataset.audio===mode);
  }
  for(const option of $('set-audio').options)option.disabled=option.value!=='microphone'&&!a.supported;
  $('audio-compat').textContent=a.supported?'':t('audio_requires_macos');
  $('audio-app-row').hidden=mode!=='app';$('audio-access').hidden=mode==='microphone'||!a.supported||a.permission==='granted';
  const wanted=$('audio-app').value||B.config.audio_app||'';
  const apps=[...(a.apps||[])];if(wanted&&!apps.some(x=>x.id===wanted))apps.push({id:wanted,name:wanted,running:false});
  const placeholder=document.createElement('option');placeholder.value='';placeholder.textContent=t('audio_select_app');
  $('audio-app').replaceChildren(placeholder,...apps.map(x=>{const o=document.createElement('option');o.value=x.id;o.textContent=x.name+(x.playing?' · '+t('audio_playing'):!x.running?' · '+t('audio_not_running'):'');return o}));
  $('audio-app').value=wanted;
  const denied=a.permission==='denied';
  $('audio-guide').textContent=denied?t('audio_permission_denied'):a.error_key?t(a.error_key):a.permission==='granted'?'':t(a.permission==='unavailable'?'audio_permission_unavailable':'audio_permission_guide');
  $('audio-request').hidden=denied||a.permission==='granted';
  $('audio-settings').hidden=!denied||!hasNative;
  renderPermissions();
}
async function refreshAudio(){try{B.audio=await api('/api/audio');renderAudio()}catch(e){toast(e.message)}}
for(const b of document.querySelectorAll('[data-audio]'))b.onclick=()=>{
  $('audio-source').value=b.dataset.audio;$('audio-source').dispatchEvent(new Event('change'));
};
$('audio-source').onchange=()=>{renderAudio();if($('audio-source').value!=='microphone')refreshAudio()};
$('audio-settings').onclick=()=>native({type:'open_privacy',pane:'Privacy_AudioCapture'});
$('audio-refresh').onclick=refreshAudio;
$('audio-request').onclick=async()=>{try{const j=await api('/api/audio/request',{});toast(t(j.message_key));setTimeout(refreshAudio,2000)}catch(e){toast(e.message)}};
setInterval(()=>{if(view==='start'&&!document.hidden&&$('audio-source').value!=='microphone')refreshAudio()},10000);
// Lecture language decides which targets exist (a target never equals the spoken language); each language remembers its own.
function fillTargets(){
  const src=$('source').value,list=SOURCE_TARGETS[src]||SOURCE_TARGETS.en,want=(B.config.targets||{})[src];
  $('target').replaceChildren(...list.map(k=>{const o=document.createElement('option');o.value=k;o.textContent=TARGET_NAMES[k];return o}));
  $('target').value=list.includes(want)?want:list[0]}
function invalidatePrompt(){++promptTicket;if(promptPanel.open)promptPanel.close()}
$('source').onchange=()=>{invalidatePrompt();fillTargets();B.previous=false;renderPrevious();checkPrevious()};
$('target').onchange=invalidatePrompt;
$('title').addEventListener('input',()=>{invalidatePrompt();B.previous=false;renderPrevious();clearTimeout(previousTimer);previousTimer=setTimeout(checkPrevious,250)});
$('startform').addEventListener('submit',async ev=>{
  ev.preventDefault();const btn=$('startbtn'),err=$('starterr');err.textContent='';
  if(btn.disabled)return;
  if(classLive()){location.href=B.session.url;return}
  btn.disabled=true;$('startlabel').textContent=t('starting');
  try{
    const j=await api('/api/start',{title:$('title').value.trim()||t('course_default'),source:$('source').value,audio_source:$('audio-source').value,audio_app:$('audio-app').value,target:$('target').value,resume:B.previous&&$('resume').checked,overlay:$('overlay').checked,share:$('share').checked});
    location.href=j.url}
  catch(e){
    btn.disabled=false;await checkSession();
    if(classLive()){renderRunning();return}
    err.textContent=e.message+(e.detail?'\n'+e.detail:'');$('startlabel').textContent=t('start_class')}});
$('running-ov').onclick=async()=>{const b=$('running-ov');b.disabled=true;
  try{const j=await api('/api/overlay',{action:B.session&&B.session.overlay?'close':'open'});toast(t(j.message_key));await checkSession()}
  catch(e){toast(e.message)}finally{b.disabled=false}};
$('running-end').onclick=async()=>{
  const b=$('running-end');b.dataset.busy='1';b.disabled=true;
  try{await api('/api/session/end',{url:B.session?.url});await checkSession()}
  catch(e){toast(e.message)}finally{delete b.dataset.busy;renderRunning()}
};
setInterval(()=>{if(!document.hidden&&view==='start')checkSession()},2500);
$('running-go').onclick=()=>{if(B.session&&B.session.url)location.href=B.session.url};
let configWrites=Promise.resolve(),pendingConfig=0,configVersion=0;
const previewValues=new Map();
async function saveConfig(values,{quiet=false}={}){
  const version=++configVersion;
  pendingConfig++;
  const write=configWrites.then(async()=>{
    try{
      const j=await api('/api/config',values);
      // Only adopt the keys from this request so older replies cannot clobber later input.
      if(version===configVersion){
        if(j.config)Object.assign(B.config,j.config,Object.fromEntries(previewValues));
        renderSettings();
      }
      if(!quiet)toast(t('saved'));
      return true;
    }catch(e){
      toast(e.message);
      if(version===configVersion){
        try{
          const j=await api('/api/config');
          if(version===configVersion&&j.config){Object.assign(B.config,j.config,Object.fromEntries(previewValues));renderSettings();renderRecords()}
        }catch(_){}
      }
      return false;
    }finally{pendingConfig--}
  });
  configWrites=write.catch(()=>{});
  return write;
}
function changePreference(key,value){
  B.config[key]=value;renderSettings();
  return saveConfig({[key]:value},{quiet:true});
}
$('set-ui').onchange=()=>setUi($('set-ui').value);
$('set-audio').onchange=async()=>{
  const value=$('set-audio').value;
  if(await changePreference('audio_source',value)){
    $('audio-source').value=value;$('audio-source').dispatchEvent(new Event('change'));
  }
};
$('set-target').onchange=async()=>{if(await saveConfig({target:$('set-target').value})){B.config.targets.en=B.config.target;if($('source').value==='en')$('target').value=B.config.target;renderFontChoices()}};
$('set-dir').onchange=async()=>{if(await saveConfig({archive_dir:$('set-dir').value})){checkPrevious();loadStorage()}};
$('choose').onclick=()=>native({type:'choose_folder',current:$('set-dir').value});
$('gloss-import').hidden=!hasNative;
$('gloss-import').onclick=()=>native({type:'choose_slides'});
$('gloss-open').onclick=()=>api('/api/open',{mode:'glossary',title:currentTitle()}).then(checkGlossary).catch(e=>toast(e.message));
async function resumeLast(){
  show('start');
  $('title').value=B.config.title;
  $('source').value=B.config.source;
  fillTargets();await checkPrevious();
  if(B.previous){$('resume').checked=true;$('startform').requestSubmit()}
}
// v0.4.1: the App reports microphone/speech consent; guidance appears only when it was turned off.
function renderPermissions(){
  const p=B.permissions||{},mic=$('audio-source').value==='microphone';
  const blocked=k=>['denied','restricted'].includes(p[k]);
  const key=mic&&blocked('microphone')?'mic_permission_denied':blocked('speech')?'speech_permission_denied':'';
  $('mic-access').hidden=!key;$('mic-guide').textContent=key?t(key):'';
  $('mic-settings').dataset.pane=key==='speech_permission_denied'?'Privacy_SpeechRecognition':'Privacy_Microphone';
}
$('mic-settings').onclick=()=>native({type:'open_privacy',pane:$('mic-settings').dataset.pane});
window.LT={resumeLast,
  shortcutStatus(keys){occupiedShortcuts=new Set(keys);renderShortcutStatus();},
  permissions(values){B.permissions=values;renderPermissions()},
  fontState(available,progress={}){
    for(const [id,percent] of Object.entries(progress))fontDownloads.set(id,{status:'progress',percent});
    for(const [key,section] of Object.entries(fontGroups)){
      availableFonts[key]=B.fonts[section].filter(font=>available.includes(font.id)||font.downloadable)
        .map(font=>({...font,needsDownload:!available.includes(font.id)}));
    }
    renderFontChoices();
  },
  fontProgress(id,status,percent){
    const font=Object.values(availableFonts).flat().find(font=>font.id===id);
    if(!font)return;
    if(status==='cancelled'||status==='ready')fontDownloads.delete(id);
    else fontDownloads.set(id,{status,percent});
    if(status==='ready'){
      font.needsDownload=false;
      const key=Object.keys(fontGroups).find(key=>B.fonts[fontGroups[key]].some(entry=>entry.id===id));
      if(key)changePreference(key,id);
    }
    renderFontChoices();
  },
  folderChosen(path){$('set-dir').value=path;$('set-dir').dispatchEvent(new Event('change'))},
  async slidesChosen(paths){if(!paths?.length)return;const b=$('gloss-import');b.disabled=true;$('gloss-note').textContent=t('glossary_importing');
    try{const j=await api('/api/glossary/import',{title:currentTitle(),paths});toast(t('glossary_imported',{added:j.added,total:j.total}))}
    catch(e){toast(e.message)}finally{b.disabled=false;checkGlossary()}}};
for(const [id,key] of Object.entries(switchBindings))$(id).onchange=()=>changePreference(key,$(id).checked);
for(const b of document.querySelectorAll('[data-pref]'))b.onclick=()=>changePreference(b.dataset.pref,
  typeof B.config[b.dataset.pref]==='number'?Number(b.dataset.value):b.dataset.value);
$('line-kind').onchange=()=>updateRange('line-height');
for(const [id,getKey] of Object.entries(rangeBindings)){
  $(id).oninput=()=>{
    const key=getKey(),value=Number($(id).value);
    previewValues.set(key,value);B.config[key]=value;updateRange(id);applySettingsPreview();
  };
  $(id).onchange=()=>{
    const key=getKey();previewValues.delete(key);
    changePreference(key,Number($(id).value));
  };
}
const glassInput=$('og');
let glassDragging=false,glassTick=null,glassRequest=null,glassPending=null,glassNeedsCommit=false;
function sendGlass(value,preview){
  glassPending={value,preview};
  if(glassRequest)return;
  const send=async()=>{
    while(glassPending){
      const request=glassPending;
      glassPending=null;
      try{
        const result=await api('/api/overlay-glass',request);
        if(!request.preview&&!glassPending&&!glassDragging){
          previewValues.delete('overlay_glass');
          if(result.config)B.config.overlay_glass=result.config.overlay_glass;
          updateRange('og');
        }
      }catch(error){
        if(!request.preview&&!glassPending&&!glassDragging){previewValues.delete('overlay_glass');toast(error.message);syncLive();}
      }
    }
  };
  glassRequest=send().finally(()=>{glassRequest=null;});
}
function changeGlass(value,preview){
  glassNeedsCommit=preview;
  previewValues.set('overlay_glass',value);
  B.config.overlay_glass=value;
  updateRange('og');
  applySettingsPreview();
  sendGlass(value,preview);
}
glassInput.addEventListener('pointerdown',event=>{
  if(event.button!==0)return;
  glassDragging=true;
  const value=Number(glassInput.value);
  glassTick=[0,50,100].includes(value)?value:null;
});
glassInput.addEventListener('input',()=>{
  const raw=Number(glassInput.value);
  let value=raw;
  if(glassDragging){
    const nearest=Math.round(raw/50)*50;
    const tick=glassTick!==null&&Math.abs(raw-glassTick)<=5?glassTick:Math.abs(raw-nearest)<=2?nearest:null;
    if(tick!==null){
      if(tick!==glassTick)native({type:'haptic_alignment'});
      value=tick;
    }
    glassTick=tick;
  }
  changeGlass(value,true);
});
function finishGlass(){
  if(glassNeedsCommit)changeGlass(Number(glassInput.value),false);
}
glassInput.addEventListener('change',finishGlass);
window.addEventListener('pointerup',()=>{
  if(!glassDragging)return;
  glassDragging=false;
  finishGlass();
});
glassInput.addEventListener('pointercancel',()=>{
  glassDragging=false;
  finishGlass();
});
const separator=$('sidebar-separator');
let sidebarDrag=null;
function setSidebarWidth(width){
  const w=Math.max(Number(separator.getAttribute('aria-valuemin')),Math.min(Number(separator.getAttribute('aria-valuemax')),Math.round(width)));
  root.style.setProperty('--sidebar-width',w+'px');separator.setAttribute('aria-valuenow',w);
  return w;
}
const sidebarDefault=Number(separator.getAttribute('aria-valuenow'));
setSidebarWidth(B.config.sidebar_width);
function persistSidebar(width){changePreference('sidebar_width',setSidebarWidth(width))}
separator.addEventListener('pointerdown',e=>{
  if(e.button!==0)return;
  separator.setPointerCapture(e.pointerId);
  sidebarDrag={start:e.clientX,width:Number(separator.getAttribute('aria-valuenow'))};
  separator.classList.add('dragging');document.body.classList.add('resizing-sidebar');
});
separator.addEventListener('pointermove',e=>{if(sidebarDrag)setSidebarWidth(sidebarDrag.width+e.clientX-sidebarDrag.start)});
separator.addEventListener('lostpointercapture',()=>{
  if(!sidebarDrag)return;
  const width=Number(separator.getAttribute('aria-valuenow'));sidebarDrag=null;
  separator.classList.remove('dragging');document.body.classList.remove('resizing-sidebar');
  if(width!==B.config.sidebar_width)persistSidebar(width);
});
separator.ondblclick=()=>persistSidebar(sidebarDefault);
separator.onkeydown=e=>{
  const width=Number(separator.getAttribute('aria-valuenow'));
  const widths={ArrowLeft:width-8,ArrowRight:width+8,Home:180,End:320,Enter:sidebarDefault};
  if(!(e.key in widths))return;
  e.preventDefault();persistSidebar(widths[e.key]);
};
// The password field is cleared before the request. A save confirmation uses a one-time token.
let keyState=null,keyBusy=false,keyMessage='',keyPrompt='',keyError='';
function renderKeySettings(){
  const state=keyState||{};
  $('key-state').className='chip '+(state.mask?'ok':'');
  $('key-state').textContent=state.mask?t('key_configured',{mask:state.mask}):t(keyState?'key_not_configured':keyError?'key_unavailable':'key_loading');
  $('key-verification').textContent=state.verification_key?t('key_last_verification',{result:t(state.verification_key)}):'';
  $('key-override').textContent=state.environment?t('key_environment'):'';
  $('key-message').className=keyError?'err':'hint';
  $('key-message').textContent=[keyError||keyMessage,state.next_class?'key_next_class':''].filter(Boolean).map(k=>t(k)).join(' ');
  $('key-input').disabled=keyBusy;
  $('key-save').disabled=keyBusy||!$('key-input').value;
  $('key-delete').disabled=keyBusy||!state.mask;
  $('key-confirm').hidden=!keyPrompt;
  $('key-confirm-save').disabled=$('key-cancel').disabled=keyBusy;
}
function applyKeyState(state){
  keyState=state;B.engine=state.engine;renderSettings();
}
async function refreshKey(){
  if(keyBusy)return;
  keyBusy=true;keyError='';renderKeySettings();
  try{applyKeyState(await api('/api/key'))}
  catch(e){keyError=e.key||'operation_failed'}
  finally{keyBusy=false;renderKeySettings()}
}
async function updateKey(body){
  if(keyBusy)return;
  keyBusy=true;keyError='';keyMessage=body.action==='verify'?'key_checking':'';renderKeySettings();
  try{
    const state=await api('/api/key',body);
    applyKeyState(state);
    keyPrompt=state.confirmation||'';
    keyMessage=state.message_key||'';
  }catch(e){
    keyError=e.key||'operation_failed';
    keyPrompt='';keyMessage='';
  }finally{keyBusy=false;renderKeySettings()}
}
$('key-input').oninput=()=>{keyPrompt='';keyMessage='';keyError='';renderKeySettings()};
$('key-form').onsubmit=e=>{
  e.preventDefault();
  const input=$('key-input');
  if(keyBusy||!input.value)return;
  const candidate=input.value;
  input.value='';keyPrompt='';
  updateKey({action:'verify',key:candidate});
};
$('key-delete').onclick=()=>{
  if(confirm(t('key_confirm_remove')))updateKey({action:'delete'});
};
$('key-confirm-save').onclick=()=>updateKey({action:'confirm',confirmation:keyPrompt});
$('key-cancel').onclick=()=>updateKey({action:'cancel',confirmation:keyPrompt});

// The class page and floating-caption menu can update display preferences.
async function syncLive(){
  if(pendingConfig||previewValues.size)return;
  const version=configVersion;
  try{
    const j=await api('/api/config');
    if(!j.config||pendingConfig||previewValues.size||version!==configVersion)return;
    for(const key of ['overlay_translation_only','overlay_font','web_font','overlay_opacity','overlay_style','overlay_glass']){
      if(j.config[key]!==undefined)B.config[key]=j.config[key];
    }
    renderSettings();
  }catch(e){}
}
setInterval(()=>{if(!document.hidden&&settingsPages.includes(view))syncLive()},1200);
$('openlicense').onclick=()=>api('/api/open',{mode:'license'}).catch(e=>toast(e.message));
$('openreadme').onclick=()=>api('/api/open',{mode:'readme'}).catch(e=>toast(e.message));
// ---- records
function sortRecords(rows,by,order,language){
  const collator=new Intl.Collator(language,{numeric:true,sensitivity:'base'});
  const compareTime=(a,b)=>(a.timestamp||0)-(b.timestamp||0);
  const compare={
    time:compareTime,title:(a,b)=>collator.compare(a.title,b.title),
    duration:(a,b)=>a.duration-b.duration,sentences:(a,b)=>a.sentences-b.sentences,
  }[by]||compareTime;
  const direction=order==='ascending'?1:-1;
  return [...rows].sort((a,b)=>direction*compare(a,b)||compareTime(b,a)||collator.compare(a.name,b.name));
}
function recordDay(date){
  if(Number.isNaN(date.valueOf()))return '';
  return [date.getFullYear(),String(date.getMonth()+1).padStart(2,'0'),String(date.getDate()).padStart(2,'0')].join('-');
}
function groupRecords(rows,by,order){
  if(by==='none')return [['',rows]];
  const groups=new Map();
  for(const r of rows){
    const key=by==='course'?r.title:recordDay(new Date(r.timestamp*1000));
    if(!groups.has(key))groups.set(key,[]);
    groups.get(key).push(r);
  }
  const entries=[...groups];
  if(by==='date')entries.sort((a,b)=>order==='ascending'?a[0].localeCompare(b[0]):b[0].localeCompare(a[0]));
  return entries;
}
function dateHeading(day){
  const now=new Date(),yesterday=new Date();
  yesterday.setDate(now.getDate()-1);
  if(day===recordDay(now))return t('records_today');
  if(day===recordDay(yesterday))return t('records_yesterday');
  return day?new Date(day+'T12:00:00').toLocaleDateString(UI_LANG,{dateStyle:'full'}):'';
}
function showDuration(value){
  const seconds=Math.max(0,Math.floor(value||0));
  const min=Math.floor(seconds/60),s=String(seconds%60).padStart(2,'0');
  return min<60?min+':'+s:Math.floor(min/60)+':'+String(min%60).padStart(2,'0')+':'+s;
}
async function loadRecords(){
  const query=$('records-search').value.trim(),ticket=++recordsTicket;
  clearTimeout(recordsTimer);
  try{
    const j=await api('/api/records'+(query?'?q='+encodeURIComponent(query):''));
    if(ticket!==recordsTicket||view!=='records'||query!==$('records-search').value.trim())return;
    const previouslyBusy=Object.keys(jobs).filter(k=>jobs[k].state==='busy');
    records=j.records||[];jobs=j.jobs||{};renderRecords();
    for(const k of previouslyBusy){
      const job=jobs[k];
      if(job?.state==='done')toast(job.usage?t('summary_done_cost',{path:job.file||'',input:job.usage.input_tokens,output:job.usage.output_tokens,cost:usd(job.usage.cost)}):t('summary_done',{path:job.file||''}));
    }
  }catch(e){if(ticket===recordsTicket&&view==='records')$('reclist').textContent=e.message}
  finally{
    if(ticket===recordsTicket&&view==='records'){
      const busy=Object.values(jobs).some(job=>job.state==='busy');
      if(busy||records.some(record=>record.recording))recordsTimer=setTimeout(reloadRecords,busy?1500:5000);
    }
  }
}
function reloadRecords(){
  if(view!=='records')return;
  if($('records-sortmenu').open||document.querySelector('.record-more[open]')||document.hidden){
    recordsTimer=setTimeout(reloadRecords,4500);
  }else loadRecords();
}
$('records-search').oninput=()=>{
  ++recordsTicket;clearTimeout(recordsTimer);recordsTimer=setTimeout(loadRecords,180);
};
for(const b of document.querySelectorAll('[data-record-pref]'))b.onclick=()=>{
  changePreference(b.dataset.recordPref,b.dataset.value);renderRecords();
};
document.addEventListener('click',e=>{
  for(const menu of document.querySelectorAll('details[open]'))if(!menu.contains(e.target))menu.open=false;
});
function renderRecord(r){
  const d=document.createElement('article');d.className='card rec';d.dataset.record=r.name;
  d.innerHTML='<span class="record-icon" aria-hidden="true"></span><div class="record-info"><div class="record-label"><button class="record-title" type="button"></button></div><div class="meta"></div><div class="meta job"></div></div><div class="acts"></div>';
  const title=d.querySelector('.record-title');title.textContent=r.title;
  title.title=t('record_details');title.onclick=()=>viewRecord(r);
  const when=new Date(r.timestamp*1000),dateGroup=B.config.records_group==='date';
  const stamp=when.toLocaleString(UI_LANG,dateGroup?{timeStyle:'short'}:{dateStyle:'medium',timeStyle:'short'});
  const bits=[t('records_started_at',{time:stamp}),showDuration(r.duration),t('rec_sentences',{count:r.sentences})];
  if(r.target&&TARGET_NAMES[r.target])bits.push((r.source&&r.source!=='en'?SOURCE_NAMES[r.source]+' → ':'')+TARGET_NAMES[r.target]);
  bits.push(t('sound_'+(r.audio_source||'microphone')));
  d.querySelector('.meta').textContent=bits.join(' · ');
  const job=jobs[r.name],jl=d.querySelector('.job'),acts=d.querySelector('.acts'),icon=d.querySelector('.record-icon');
  const add=(parent,label,fn,disabled=false,action='')=>{
    const b=document.createElement('button');b.type='button';b.className='btn small';b.textContent=label;
    b.disabled=disabled;b.onclick=fn;if(action)b.dataset.action=action;parent.appendChild(b);return b;
  };
  if(r.recording){
    icon.classList.add('active');
    const pill=document.createElement('span');pill.className='recording-tag';pill.textContent=t('recording');
    d.querySelector('.record-label').append(pill);
    add(acts,t('session_return'),()=>{if(r.url)location.href=r.url},!r.url,'return').classList.add('accent-soft');
    return d;
  }
  icon.innerHTML='<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><path d="M6 3h8l4 4v14H6zM14 3v5h4M9 12h6m-6 4h6"/></svg>';
  if(job?.state==='busy')jl.textContent=t('summary_busy');
  else if(job?.state==='failed')jl.textContent=t(job.error_key||'summary_failed');
  if(r.summaries>0)add(acts,t('rec_summary_view'),()=>viewSummary(r),false,'summary-view');
  else add(acts,t('summarize_full'),()=>makeSummary(r),!B.engine||job?.state==='busy','summarize').classList.add('accent-soft');
  add(acts,t('srt_export'),()=>{
    srtRecord=r;$('srtformat').value='bilingual';$('srterr').textContent='';$('srtdlg').showModal();
  },!r.srt_available,'export');
  const menu=document.createElement('details');menu.className='record-more';
  const trigger=document.createElement('summary');trigger.textContent='•••';trigger.setAttribute('aria-label',t('more_actions'));trigger.title=t('more_actions');
  const options=document.createElement('div');menu.append(trigger,options);acts.append(menu);
  add(options,t('rec_open'),()=>api('/api/open',{name:r.name,mode:'open'}).catch(e=>toast(e.message)));
  add(options,t('rec_reveal'),()=>api('/api/open',{name:r.name,mode:'reveal'}).catch(e=>toast(e.message)));
  if(r.summaries>0)add(options,t('rec_summary_again'),()=>makeSummary(r),!B.engine||job?.state==='busy','summarize-again');
  return d;
}
function renderRecords(){
  const c=B.config,box=$('reclist');
  for(const b of document.querySelectorAll('[data-record-pref]'))b.setAttribute('aria-pressed',c[b.dataset.recordPref]===b.dataset.value);
  if(!records.length){
    const d=document.createElement('div');d.className='empty';
    d.textContent=t($('records-search').value.trim()?'records_no_match':'records_empty');
    box.replaceChildren(d);return;
  }
  const sorted=sortRecords(records,c.records_sort,c.records_order,UI_LANG);
  const groups=groupRecords(sorted,c.records_group,c.records_order),nodes=[];
  for(const [key,rows] of groups){
    if(key){
      const heading=document.createElement('h2');heading.className='record-group';
      heading.textContent=c.records_group==='date'?dateHeading(key):key;nodes.push(heading);
    }
    nodes.push(...rows.map(renderRecord));
  }
  box.replaceChildren(...nodes);
}
function usd(v){return 'US$'+(v<0.01?Number(v).toFixed(3):Number(v).toFixed(2))}
async function makeSummary(r){
  if(r.recording)return;
  if(r.estimate&&!confirm(t('summary_confirm',{cost:usd(r.estimate.cost),max:usd(r.estimate.max_cost)})))return;
  try{await api('/api/summarize',{name:r.name});jobs[r.name]={state:'busy'};renderRecords();loadRecords()}
  catch(e){toast(e.message);loadRecords()}
}
let srtRecord;
$('srtform').onsubmit=async e=>{
  e.preventDefault();
  const button=$('srtform').querySelector('[type=submit]');
  button.disabled=true;$('srterr').textContent='';
  try{
    const j=await api('/api/export-srt',{name:srtRecord.name,mode:$('srtformat').value});
    $('srtdlg').close();toast(t('srt_saved',{path:j.path}));
  }catch(e){$('srterr').textContent=e.message}
  finally{button.disabled=false}
};
async function viewRecord(r){
  try{
    const j=await api('/api/record?name='+encodeURIComponent(r.name));
    $('recordtitle').textContent=r.title;
    const b=$('recordbody');b.replaceChildren();renderTranscript(j.text,b,r.source);$('recorddlg').showModal();
  }catch(e){toast(e.message)}
}
function renderTranscript(text,into,source){
  const rows=text.split('\n');
  const stamp=/^\*\*\[(.*?)\]\*\*\s*(.*)$/;
  const targetHint=/^<!-- target: ([\w-]+) -->$/;
  if(!rows.some(line=>stamp.test(line))){mdToDom(text,into);return}
  const meta=[];
  for(let i=0;i<rows.length;i++){
    const line=rows[i],match=line.match(stamp);
    if(!match){if(!line.startsWith('<!--')&&line.trim())meta.push(line);continue}
    if(meta.length){
      const header=document.createElement('p');header.className='record-meta';
      header.textContent=meta.splice(0).map(row=>row.replace(/^#{1,6}\s+/, '')).join('\n');into.append(header);
    }
    const pair=document.createElement('div');pair.className='transcript-pair';
    const time=document.createElement('div');time.className='transcript-time';time.textContent=match[1];
    const original=document.createElement('p');original.className='transcript-original';original.lang=source==='ja'?'ja':'en';
    original.textContent=match[2];pair.append(time,original);
    const translation=document.createElement('p');translation.className='transcript-translation';
    const hint=rows[i+1]?.match(targetHint);
    if(hint){translation.lang=hint[1];i++}
    const translated=[];
    while(i+1<rows.length&&rows[i+1].trim()&&!stamp.test(rows[i+1]))translated.push(rows[++i]);
    if(translated.length){translation.textContent=translated.join('\n');pair.append(translation)}
    into.append(pair);
  }
  if(meta.length){
    const footer=document.createElement('p');footer.className='record-meta';footer.textContent=meta.join('\n');into.append(footer);
  }
}
function mdToDom(text,into){
  const lines=text.split('\n');
  const element=(tag,parent)=>parent.appendChild(document.createElement(tag));
  const inline=(parent,value)=>{
    const pattern=/(`([^`]+)`|\*\*([^*]+)\*\*)/g;
    let offset=0;
    for(const match of value.matchAll(pattern)){
      parent.append(value.slice(offset,match.index));
      element(match[2]?'code':'strong',parent).textContent=match[2]||match[3];
      offset=match.index+match[0].length;
    }
    parent.append(value.slice(offset));
  };
  const cells=line=>line.trim().replace(/^\||\|$/g,'').split('|').map(part=>part.trim());
  const delimiter=value=>/^:?-{3,}:?$/.test(value);
  let list=null;
  for(let i=0;i<lines.length;i++){
    const line=lines[i].trimEnd();
    const bullet=line.match(/^\s*([-*•]|\d+\.)\s+(.*)$/);
    if(bullet){
      const tag=bullet[1].endsWith('.')?'ol':'ul';
      if(!list||list.localName!==tag)list=element(tag,into);
      inline(element('li',list),bullet[2]);continue;
    }
    list=null;
    if(!line.trim())continue;
    const fence=line.match(/^\s*(`{3,}|~{3,})/);
    const heading=line.match(/^(#{1,6})\s+(.*)$/);
    const separators=i+1<lines.length?cells(lines[i+1]):[];
    const header=cells(line);
    if(fence){
      const content=[];
      const closing=new RegExp('^\\s*'+fence[1][0]+'{'+fence[1].length+',}\\s*$');
      while(++i<lines.length&&!closing.test(lines[i]))content.push(lines[i]);
      element('code',element('pre',into)).textContent=content.join('\n');
    }else if(heading){
      inline(element(heading[1].length<=2?'h2':'h3',into),heading[2]);
    }else if(/^\s*>/.test(line)){
      const quote=[];
      do{quote.push(lines[i].replace(/^\s*>\s?/,''));i++}while(i<lines.length&&/^\s*>/.test(lines[i]));
      i--;mdToDom(quote.join('\n'),element('blockquote',into));
    }else if(line.includes('|')&&header.length===separators.length&&separators.every(delimiter)){
      const table=element('table',into);
      const row=(parent,values,tag)=>{
        const tr=element('tr',parent);
        header.forEach((_,index)=>{
          const cell=element(tag,tr),format=separators[index];
          if(format.endsWith(':'))cell.className=format.startsWith(':')?'align-center':'align-right';
          inline(cell,values[index]||'');
        });
      };
      row(element('thead',table),header,'th');
      const body=element('tbody',table);i+=2;
      for(;i<lines.length&&lines[i].includes('|');i++)row(body,cells(lines[i]),'td');
      i--;
    }else{
      inline(element('p',into),line);
    }
  }
}
async function viewSummary(r){
  try{const j=await api('/api/summary?name='+encodeURIComponent(r.name));$('sumtitle').textContent=t('rec_summary_title',{title:r.title});const b=$('sumbody');b.replaceChildren();mdToDom(j.text,b);$('sumdlg').showModal()}
  catch(e){toast(e.message)}}
$('sumclose').onclick=()=>$('sumdlg').close();
// ---- navigation and keyboard
for(const b of document.querySelectorAll('.tab'))b.onclick=()=>{
  if(b===settingsTab&&!settingsNav.hidden){
    settingsNav.hidden=true;settingsTab.setAttribute('aria-expanded','false');return;
  }
  show(b.dataset.view);
};
addEventListener('hashchange',()=>show(location.hash.slice(1),true));
addEventListener('keydown',e=>{
  if(promptPanel.open||colorPanel.open)return;
  if(e.key==='Escape'&&$('records-sortmenu').open){
    $('records-sortmenu').open=false;$('records-sortmenu').querySelector('summary').focus();return;
  }
  if(e.key==='Enter'&&(e.metaKey||e.ctrlKey)&&view==='start'&&!e.repeat){
    e.preventDefault();$('startform').requestSubmit($('startbtn'));return;
  }
  const tab=e.target.closest?.('.tab');
  if(tab&&(e.key==='ArrowDown'||e.key==='ArrowUp')){
    const tabs=[...document.querySelectorAll('.tab')].filter(b=>!b.closest('[hidden]'));
    const direction=e.key==='ArrowDown'?1:-1,index=tabs.indexOf(tab);
    tabs[(index+direction+tabs.length)%tabs.length].focus();e.preventDefault();return;
  }
  if(['INPUT','SELECT','TEXTAREA'].includes(e.target.tagName)||e.metaKey||e.ctrlKey||e.altKey)return;
  const order=['start','records','features','settings','about'];
  const n=parseInt(e.key,10);
  if(n>=1&&n<=5){show(order[n-1]);e.preventDefault()}
});
$('audio-source').value=B.audio.supported?B.config.audio_source:'microphone';
$('title').value=B.config.title||'';$('source').value=B.config.source;fillTargets();$('overlay').checked=!!B.config.overlay;
renderUi();show(location.hash.slice(1)||'start',true);checkPrevious();if(B.audio.supported)refreshAudio();
