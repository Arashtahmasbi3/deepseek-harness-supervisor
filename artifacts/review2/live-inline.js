
(() => {
  'use strict';
  const $ = (id) => document.getElementById(id);
  const fmt = new Intl.NumberFormat('en-US');
  const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
  const COL = {violet:'#a78bfa',teal:'#2dd4bf',amber:'#fbbf24',red:'#f87171',green:'#34d399',blue:'#60a5fa',grid:'rgba(148,163,184,.075)'};
  function withProject(url){
    if(!S.project) return url;
    return url + (url.includes('?')?'&':'?') + 'project=' + encodeURIComponent(S.project);
  }
  const READ_TOKEN=(new URLSearchParams(location.search).get('token')||localStorage.getItem('panelReadToken')||'');
  if(READ_TOKEN) localStorage.setItem('panelReadToken',READ_TOKEN);
  function withReadToken(url){
    if(!READ_TOKEN) return url;
    return url + (url.includes('?')?'&':'?') + 'token=' + encodeURIComponent(READ_TOKEN);
  }
  const S = {data:null, range:60, paused:false, error:null, series:null, es:null, pollTimer:null, mode:'idle', project:'', projects:[]};

  /* ---------- canvas ---------- */
  const canvases = {};
  function fit(c){
    const r=c.getBoundingClientRect();
    const dpr=Math.min(2, window.devicePixelRatio||1);
    c.width=Math.max(1,Math.round(r.width*dpr));
    c.height=Math.max(1,Math.round(r.height*dpr));
    const ctx=c.getContext('2d');
    ctx.setTransform(dpr,0,0,dpr,0,0);
    c._w=r.width; c._h=r.height;
    return ctx;
  }
  function setup(){
    for(const id of ['eeg-ds','eeg-ol','ecg','task']){
      const c=$(id);
      canvases[id]={el:c,ctx:fit(c)};
    }
    const ro=new ResizeObserver(()=>{for(const id in canvases){canvases[id].ctx=fit(canvases[id].el);} draw();});
    for(const id in canvases) ro.observe(canvases[id].el);
  }
  function grid(ctx,w,h,rows=4,cols=8){
    ctx.save(); ctx.strokeStyle=COL.grid; ctx.lineWidth=1;
    for(let i=0;i<=rows;i++){const y=Math.round(i*h/rows)+.5;ctx.beginPath();ctx.moveTo(0,y);ctx.lineTo(w,y);ctx.stroke();}
    for(let i=0;i<=cols;i++){const x=Math.round(i*w/cols)+.5;ctx.beginPath();ctx.moveTo(x,0);ctx.lineTo(x,h);ctx.stroke();}
    ctx.restore();
  }
  function xOf(t,w){
    const d=S.data;
    if(!d) return w;
    const start=d.ts - S.range;
    return ((t-start)/S.range)*w;
  }
  function text(ctx,msg,x,y,color='rgba(143,160,184,.75)',size=10){
    ctx.save(); ctx.fillStyle=color; ctx.font=`${size}px "Vazirmatn Latin", "Vazirmatn", monospace`; ctx.fillText(msg,x,y); ctx.restore();
  }

  function drawEEG(id, points, color){
    const o=canvases[id]; if(!o) return;
    const {ctx,el}=o, w=el._w, h=el._h;
    ctx.clearRect(0,0,w,h); grid(ctx,w,h,2,8);
    const mid=h*0.58, amp=h*0.36;
    if(!points || points.length<2){
      ctx.save(); ctx.strokeStyle='rgba(143,160,184,.28)'; ctx.setLineDash([4,5]);
      ctx.beginPath(); ctx.moveTo(0,mid); ctx.lineTo(w,mid); ctx.stroke(); ctx.restore();
      text(ctx,'در انتظار داده…',8,h-7);
      return;
    }
    const pts=[];
    for(const p of points){
      const x=xOf(p.t,w); if(x<-20||x>w+20) continue;
      pts.push([x, mid - (clamp(p.v,0,100)/100)*amp]);
    }
    if(pts.length<2) return;
    const lx=w, lv=pts[pts.length-1][1];
    pts.push([lx,lv]);
    const grad=ctx.createLinearGradient(0,mid-amp,0,mid+amp);
    grad.addColorStop(0,color+'44'); grad.addColorStop(1,color+'00');
    ctx.beginPath(); ctx.moveTo(pts[0][0],pts[0][1]);
    for(let i=1;i<pts.length-1;i++){
      const xc=(pts[i][0]+pts[i+1][0])/2, yc=(pts[i][1]+pts[i+1][1])/2;
      ctx.quadraticCurveTo(pts[i][0],pts[i][1],xc,yc);
    }
    ctx.lineTo(pts[pts.length-1][0],pts[pts.length-1][1]);
    ctx.strokeStyle=color; ctx.lineWidth=1.8; ctx.shadowColor=color; ctx.shadowBlur=9; ctx.stroke(); ctx.shadowBlur=0;
    ctx.lineTo(pts[pts.length-1][0],h); ctx.lineTo(pts[0][0],h); ctx.closePath(); ctx.fillStyle=grad; ctx.fill();
    ctx.save(); ctx.setLineDash([4,5]); ctx.strokeStyle='rgba(148,163,184,.16)'; ctx.beginPath(); ctx.moveTo(0,mid); ctx.lineTo(w,mid); ctx.stroke(); ctx.restore();
    ctx.beginPath(); ctx.arc(lx,lv,3,0,Math.PI*2); ctx.fillStyle=color; ctx.shadowColor=color; ctx.shadowBlur=12; ctx.fill(); ctx.shadowBlur=0;
  }

  function beatShape(ctx,x,base,amp,color){
    ctx.beginPath();
    ctx.moveTo(x-9,base); ctx.lineTo(x-7,base-amp*.10); ctx.lineTo(x-5,base);
    ctx.lineTo(x-3,base+amp*.14); ctx.lineTo(x-1,base-amp); ctx.lineTo(x+1.4,base+amp*.28);
    ctx.lineTo(x+3.5,base); ctx.lineTo(x+6,base-amp*.20); ctx.lineTo(x+9,base);
    ctx.strokeStyle=color; ctx.lineWidth=2; ctx.lineJoin='round'; ctx.shadowColor=color; ctx.shadowBlur=10; ctx.stroke(); ctx.shadowBlur=0;
  }

  function eventEpoch(e){
    const raw=String(e.ts||'').replace(' ','T');
    const ms=Date.parse(raw);
    return Number.isFinite(ms)?ms/1000:0;
  }

  function drawECG(){
    const o=canvases.ecg; if(!o) return;
    const {ctx,el}=o, w=el._w, h=el._h;
    ctx.clearRect(0,0,w,h); grid(ctx,w,h,4,10);
    const base=h*.62;
    ctx.beginPath();
    for(let x=0;x<=w;x+=3){
      const y=base+Math.sin(x*.08+(S.data?S.data.ts:0)*2.2)*1.1+Math.sin(x*.31)*.6;
      x===0?ctx.moveTo(x,y):ctx.lineTo(x,y);
    }
    ctx.strokeStyle='rgba(45,212,191,.22)'; ctx.lineWidth=1; ctx.stroke();
    if(!S.data){return;}
    const start=S.data.ts-S.range;
    const requests=(S.data.server_requests||[]).filter(r=>{
      const t=eventEpoch(r);
      return t>=start && t<=S.data.ts+2;
    });
    const events=(S.data.events||[]).filter(e=>{
      const t=eventEpoch(e);
      return t>=start && t<=S.data.ts+2 && ['verdict','review','preflight','model_missing','proxy'].includes(e.kind);
    });
    // Prefer the server log: it sees direct Ollama clients (app, CLI, curl),
    // not only Judge/proxy traffic. Fall back to activity events.
    const beats=requests.length?requests.map(r=>({t:eventEpoch(r),lat:Number(r.duration_s)||0,err:!r.ok})):events.map(e=>({t:eventEpoch(e),lat:Number(e.latency_s)||0,err:e.ok===false||e.verdict==='error'}));
    const evs=beats;
    if(!evs.length) text(ctx,'در انتظار درخواست مدل…',8,h-6);
    for(const e of evs){
      const t=e.t; if(!t) continue;
      const x=xOf(t,w); if(x<-15||x>w+15) continue;
      const amp=clamp(18+(Number(e.lat)||0)*2.2,18,42);
      beatShape(ctx,x,base,amp,e.err?COL.red:COL.teal);
    }
    const sx=xOf(S.data.ts,w);
    ctx.save();
    const g=ctx.createLinearGradient(sx-40,0,sx,0); g.addColorStop(0,'rgba(45,212,191,0)'); g.addColorStop(1,'rgba(45,212,191,.20)');
    ctx.fillStyle=g; ctx.fillRect(sx-40,0,40,h);
    ctx.strokeStyle='rgba(45,212,191,.55)'; ctx.lineWidth=1; ctx.beginPath(); ctx.moveTo(sx,0); ctx.lineTo(sx,h); ctx.stroke(); ctx.restore();
  }

  function area(ctx,series,key,color,fill=true){
    const t=series.t; if(!t || t.length<2) return;
    const w=ctx.canvas._w, h=ctx.canvas._h;
    const pts=[];
    for(let i=0;i<t.length;i++){
      const x=xOf(t[i],w); if(x<-20||x>w+20) continue;
      const v=clamp(Number(series[key][i])||0,0,100);
      pts.push([x,h-(v/100)*h]);
    }
    if(pts.length<2) return;
    const lx=w, lv=pts[pts.length-1][1]; pts.push([lx,lv]);
    ctx.beginPath(); ctx.moveTo(pts[0][0],pts[0][1]);
    for(let i=1;i<pts.length-1;i++){const xc=(pts[i][0]+pts[i+1][0])/2,yc=(pts[i][1]+pts[i+1][1])/2;ctx.quadraticCurveTo(pts[i][0],pts[i][1],xc,yc);}
    ctx.lineTo(pts[pts.length-1][0],pts[pts.length-1][1]);
    ctx.strokeStyle=color; ctx.lineWidth=1.6; ctx.shadowColor=color; ctx.shadowBlur=7; ctx.stroke(); ctx.shadowBlur=0;
    if(fill){ctx.lineTo(pts[pts.length-1][0],h);ctx.lineTo(pts[0][0],h);ctx.closePath();const g=ctx.createLinearGradient(0,0,0,h);g.addColorStop(0,color+'22');g.addColorStop(1,color+'00');ctx.fillStyle=g;ctx.fill();}
  }

  function drawTask(){
    const o=canvases.task; if(!o) return;
    const {ctx,el}=o, w=el._w, h=el._h;
    ctx.clearRect(0,0,w,h); grid(ctx,w,h,4,8);
    if(!S.data||!S.data.series){return;}
    area(ctx,S.data.series,'system_ram',COL.blue,true);
    area(ctx,S.data.series,'system_cpu',COL.amber,true);
    area(ctx,S.data.series,'system_gpu',COL.teal,true);
    text(ctx,'100',3,9); text(ctx,'0',3,h-3);
  }

  function activitySeries(key, scale){
    const s=S.data && S.data.series;
    if(!s||!s.t||s.t.length<2) return [];
    const out=[]; let smooth=0;
    for(let i=1;i<s.t.length;i++){
      const current=Number(s[key][i]), before=Number(s[key][i-1]);
      if(!Number.isFinite(current) || !Number.isFinite(before)) continue;
      const dt=clamp(s.t[i]-s.t[i-1],.5,5.0);
      const rate=Math.max(0,(current-before)/dt);
      const act=100*Math.tanh(rate/scale);
      smooth=smooth*.55+act*.45;
      out.push({t:s.t[i],v:smooth});
    }
    const raw = key==='ollama_eval' ? S.data.rates.ollama_eval_per_s : S.data.rates.deepseek_output_per_s;
    const cur = Number(raw);
    if(Number.isFinite(cur) && cur>0) out.push({t:S.data.ts,v:100*Math.tanh(cur/scale)});
    return out;
  }

  /* ---------- DOM ---------- */
  function pill(id, cls, text){
    const el=$(id); el.className='pill '+cls; $('#'+id+'-t');
  }
  function setPill(id, cls, text){
    const el=$(id); el.className='pill '+cls; $(id+'-t').textContent=text;
  }
  function fmtTokens(n){
    n=Number(n)||0;
    if(n>=1e6) return (n/1e6).toFixed(1)+'M';
    if(n>=1e3) return (n/1e3).toFixed(1)+'K';
    return fmt.format(Math.round(n));
  }
  function bytes(n){ n=Number(n)||0; return n>=1e9?(n/1e9).toFixed(1)+'GB':(n/1e6).toFixed(0)+'MB'; }
  function renderProject(p){
    const body=$('project-body'), phase=$('project-phase');
    if(!p){
      phase.textContent='—'; phase.className='state no';
      body.innerHTML='<div>پروژه‌ای انتخاب نشده؛ هیچ Session یا مصرفی بدون پروژه نمایش داده نمی‌شود.</div>';
      return;
    }
    phase.textContent=p.phase||'unknown';
    phase.className='state '+(p.phase==='done'?'ok':'warn');
    const cur=p.current_step||{};
    const owner=p.owner||{};
    const session=p.session||{};
    const judge=p.judge||{};
    const producer=p.producer||{};
    const tokens=session.tokens||null;
    const stateTokens=p.state_tokens||null;
    const errors=p.errors||[];
    const binding=session.binding||{};
    const suggestion=p.correction_suggestion||{};
    const row=(label,value)=>`<div style="display:flex;gap:6px;justify-content:space-between"><span>${escapeHtml(label)}</span><b style="color:var(--ink);font-weight:600">${value}</b></div>`;
    body.innerHTML = [
      row('مرحله', `${escapeHtml(cur.id||'—')} · ${escapeHtml(cur.status||'—')}`),
      row('پیشرفت', `${(p.steps&&p.steps.passed)||0}/${(p.steps&&p.steps.total)||0}`),
      row('Busy', p.busy ? `بله (pid ${escapeHtml(String(owner.pid||'?'))} · ${escapeHtml(String(owner.mode||'?'))})` : 'خیر'),
      row('Producer', `${escapeHtml(producer.status||'—')} · تلاش ${escapeHtml(String(producer.producer_attempts||0))}`),
      row('Judge', `${escapeHtml(judge.status||'—')} · ${escapeHtml(judge.model||'—')}`),
      row('Observer', binding.bound ? ('yes - ' + (binding.mode || 'observer') + ' - read-only - ' + String(binding.messages || 0) + ' messages') : 'no'),
      row('Correction', suggestion.available ? 'proposal ready - send it in DSH' : '-'),
      row('Session', session.id ? `<span class="num">${escapeHtml(session.id)}</span>` : '—'),
      row('کنترل', `${escapeHtml(String((p.control&&p.control.events)||0))} رویداد · ${escapeHtml(String((p.control&&p.control.evidence_attempts)||0))} شاهد · ${escapeHtml(String((p.control&&p.control.queue_pending)||0))} در صف${(p.control&&p.control.needs_human)?' · <span style="color:var(--red)">نیازمند انسان</span>':''} <button class="ctl" style="font-size:10px;padding:2px 6px" onclick="approvePlan('${escapeHtml(p.id)}')">تأیید پلن</button>`),
      row('توکن Session', tokens ? fmtTokens(tokens.total) : 'نامعلوم'),
      row('توکن State', stateTokens && stateTokens.known ? fmtTokens(stateTokens.total) : 'نامعلوم/قدیمی'),
      row('اختلاف', p.token_delta===null||p.token_delta===undefined ? '—' : fmt.format(p.token_delta)),
      row('هزینه', tokens && session.cost_usd!=null ? `$${Number(session.cost_usd).toFixed(4)}` : '—'),
      row('آخرین به‌روزرسانی', escapeHtml(p.updated_at||'—')),
      errors.length ? `<div style="margin-top:5px;color:var(--red)">${errors.slice(0,3).map(e=>escapeHtml(e)).join('<br>')}</div>` : '',
    ].join('');
  }

  async function approvePlan(project){
    const token=prompt('توکن پنل (SUPERVISOR_PANEL_TOKEN) را وارد کن:');
    if(!token) return;
    try{
      const r=await fetch('/api/approve',{method:'POST',headers:{'Content-Type':'application/json','X-Panel-Token':token},body:JSON.stringify({project:project,kind:'plan'})});
      const data=await r.json();
      alert(r.ok ? 'پلن تأیید شد' : ('خطا: '+(data.error||r.status)));
      loadProjects();
    }catch(err){ alert('خطای شبکه: '+err); }
  }

  function render(){
    const d=S.data;
    if(!d) return;
    const o=d.ollama||{}, ds=d.deepseek||{}, sys=d.system||{}, rates=d.rates||{};
    const models=o.models||[];
    const loaded=o.loaded||[];
    const modelCount=o.model_count||models.length||0;
    const up=o.up===true;
    const judge=d.judge||{};
    const vramPct=sys.vram_total_mb? (Number(sys.vram_used_mb)||0)/Number(sys.vram_total_mb)*100 :0;
    renderProject(d.project||null);

    if(!up) setPill('ollama-pill','bad','قطع');
    else if(!modelCount) setPill('ollama-pill','bad','سرویس بالا · ۰ مدل');
    else setPill('ollama-pill','ok',`سرویس بالا · ${modelCount} مدل`);

    const lastErr=d.last_error||'';
    if(!up || !modelCount || lastErr) setPill('judge-pill','bad', lastErr?'خطا':'در دسترس نیست');
    else setPill('judge-pill','ok','در دسترس');

    if(ds.available) setPill('ds-pill','ok',`فعال · ${ds.model||'—'}`);
    else setPill('ds-pill','warn', d.project ? 'بدون Session مرتبط' : 'بدون پروژه');

    const gpuCls = vramPct>90?'bad':(vramPct>70?'warn':'ok');
    setPill('gpu-pill',gpuCls,`${Math.round(Number(sys.gpu_pct)||0)}% · ${Math.round(Number(sys.vram_used_mb)||0)}/${Math.round(Number(sys.vram_total_mb)||0)} MB`);

    const alert=$('alert');
    if(!up){
      alert.className='alert'; $('alert-title').textContent='سرویس اولاما پاسخ نمی‌دهد';
      $('alert-sub').textContent=lastErr||'اتصال 11434 برقرار نیست؛ داور در دسترس نیست.';
    }else if(!modelCount){
      alert.className='alert'; $('alert-title').textContent='هیچ مدلی در مخزن نیست';
      $('alert-sub').textContent='هر فراخوانی داور 404 می‌شود؛ preflight اجرا را متوقف می‌کند.';
    }else if(lastErr){
      alert.className='alert'; $('alert-title').textContent='خطای مدل/داور';
      $('alert-sub').textContent=lastErr;
    }else if(judge.idle){
      alert.className='alert warn';
      $('alert-title').textContent='داور در حال حاضر فراخوانی نمی‌شود';
      $('alert-sub').textContent = judge.last_ts
        ? `آخرین داوری ${judge.idle_minutes} دقیقه پیش بود؛ برای فعال‌شدن ناظر، watch/loop را اجرا کن یا یک پروژهٔ در جریان بساز.`
        : 'هنوز هیچ داوری ثبت نشده؛ watch/loop را اجرا کن یا یک پروژهٔ در جریان بساز.';
    }else if(vramPct>90){
      alert.className='alert warn'; $('alert-title').textContent='VRAM در آستانهٔ اشباع';
      $('alert-sub').textContent='با نزدیک‌شدن VRAM به سقف، latency بالا می‌رود و احتمال سرریز به CPU/OOM وجود دارد.';
    }else{
      alert.className='alert hidden';
    }

    const olTokens=o.tokens||{prompt:0,eval:0,total:0};
    const dsTokens=ds.tokens_known ? (ds.tokens||null) : null;
    const seriesDelta=(key)=>{
      const s=d.series;
      if(!s||!s.t||s.t.length<2) return 0;
      let first=null, last=null;
      for(let i=0;i<s.t.length;i++){
        const value=Number(s[key][i]);
        if(!Number.isFinite(value)) continue;
        if(first===null) first=value;
        last=value;
      }
      return first===null?0:Math.max(0,last-first);
    };
    const windowMin=Math.max(1,S.range/60);
    const dsPerMin=seriesDelta('ds_out')/windowMin;
    const olPerMin=seriesDelta('ollama_eval')/windowMin;
    const dsRate=dsPerMin/60;
    const olRate=olPerMin/60;
    $('kpi-ds').textContent=dsTokens?fmtTokens(dsTokens.output):'—';
    $('kpi-ds-s').textContent=dsTokens
      ? `${fmt.format(Math.round(dsPerMin))} tok/min out · total ${fmtTokens(dsTokens.total)} (cache ${fmtTokens(dsTokens.cache_read)})`
      : (ds.reason || 'Session مرتبط با پروژه پیدا نشد');
    $('kpi-ol').textContent=fmtTokens(olTokens.total);
    $('kpi-ol-s').textContent=`${fmt.format(Math.round(olPerMin))} tok/min eval · ${Number(judge.calls)||0} داوری`;
    $('kpi-ev').textContent=fmt.format(Number(rates.events_per_min)||0);
    $('kpi-ev-s').textContent=`BPM ${Math.round(Number(rates.bpm)||0)}`;
    const req=o.requests||{};
    const err=Number(req.errors)||0, chat=Number(req.chat)||0;
    const errPct=(req.error_pct===null||req.error_pct===undefined)?null:Number(req.error_pct);
    $('kpi-err').textContent=errPct===null?'—':`${Math.round(errPct)}٪`;
    $('kpi-err-s').textContent=req.error_label||`${err} خطا از ${chat} chat`;
    $('kpi-vram').textContent=`${Math.round(vramPct)}٪`;
    $('kpi-vram-s').textContent=`${Math.round(Number(sys.vram_used_mb)||0)} / ${Math.round(Number(sys.vram_total_mb)||0)} MB`;
    const lv=o.last_verdict||{};
    const lastLatency=Number(lv.latency_s)||0;
    $('kpi-lat').textContent=lv.latency_s!=null?Number(lv.latency_s).toFixed(2):'—';
    $('kpi-lat-s').textContent=lv.model?`${lv.model} · ${lv.verdict||''}`:'ثانیه';

    const alerts=[];
    if(vramPct>90){
      alerts.push({level:'bad',title:'VRAM در آستانهٔ اشباع',body:`${Math.round(vramPct)}٪ از VRAM مصرف شده؛ خطر سرریز به CPU و OOM.`});
    }
    if(chat>=3 && errPct!==null && errPct>20){
      alerts.push({level:'',title:'نرخ خطای مدل بالا',body:`${Math.round(errPct)}٪ از درخواست‌های مدل خطا داده‌اند (${err} از ${chat}).`});
    }
    if(lastLatency>30){
      alerts.push({level:'',title:'latency بالاست',body:`آخرین داوری ${lastLatency.toFixed(1)} ثانیه طول کشیده؛ VRAM/صف را بررسی کن.`});
    }
    $('toasts').innerHTML=alerts.map(a=>`<div class="toast ${a.level}" role="status"><b>${escapeHtml(a.title)}</b>${escapeHtml(a.body)}</div>`).join('');

    $('registry-state').textContent=up?(modelCount?`${modelCount} مدل`:'۰ مدل'):'نامشخص';
    $('registry-state').className='state '+(modelCount?'ok':'no');
    const list=$('model-list');
    if(!models.length){
      list.innerHTML='<div class="model"><div class="name"><b>هیچ مدلی نصب نیست</b></div><span class="state no">خالی</span></div>';
    }else{
      list.innerHTML=models.slice(0,4).map(m=>{
        const load=loaded.find(l=>l.name===m.name);
        const state=load?`<span class="state ok">${load.processor||'loaded'}</span>`:'<span class="state ok">آماده</span>';
        return `<div class="model"><div class="name"><b>${escapeHtml(m.name)}</b><span class="meta">${bytes(m.size)}</span></div>${state}</div>`;
      }).join('');
    }
    $('cloud-errors').textContent=String((o.requests&&o.requests.cloud_errors)||0);

    const feed=$('feed');
    const evs=(d.events||[]).slice(0,10);
    feed.innerHTML=evs.length?evs.map((e,i)=>{
      const st=e.ok===false?'error':(e.verdict==='pass'?'pass':(e.verdict==='fail'?'fail':'info'));
      const label=e.ok===false?'error':(e.verdict||e.kind||'');
      const time=String(e.ts||'').slice(11,19)||'—';
      const toks=e.eval_count!=null?`${e.eval_count}t`:'—';
      return `<div class="ev"><span class="t num">${time}</span><span class="k"><b>${escapeHtml(e.kind||'')}</b><span class="tag">${escapeHtml(e.model||'')}</span></span><span class="s ${st}">${escapeHtml(label)}</span><span class="lat num">${e.latency_s!=null&&e.ok!==false?Number(e.latency_s).toFixed(2)+'s':toks}</span></div>`;
    }).join(''):'<div class="ev"><span class="t">—</span><span class="k" style="color:var(--dim)">رویدادی نیست</span></div>';
    $('feed-note').textContent=`${evs.length} رویداد`;

    $('eeg-ds-sub').textContent=`${fmt.format(Math.round(dsPerMin))} tok/min`;
    $('eeg-ol-sub').textContent=`${fmt.format(Math.round(olPerMin))} tok/min`;
    $('eeg-ds-val').textContent=Math.round(100*Math.tanh(dsRate/40));
    $('eeg-ol-val').textContent=Math.round(100*Math.tanh(olRate/60));
    $('bpm').textContent=Math.round(Number(rates.bpm)||0);
    const latestEvent=(d.events||[])[0];
    const latestReq=(d.server_requests||[]).slice(-1)[0];
    const recentBad=latestReq?(!latestReq.ok):(latestEvent && latestEvent.ok===false);
    $('rhythm').textContent=!up?'بدون سیگنال':(!modelCount?'مدل ندارد':(recentBad?'خطا دارد':'پایدار'));

    const vramBar=$('vram-bar'); vramBar.style.width=clamp(vramPct,0,100)+'%';
    $('vram-t').textContent=`${Math.round(Number(sys.vram_used_mb)||0)} / ${Math.round(Number(sys.vram_total_mb)||0)}`;
    const pressure=clamp(0.6*vramPct+0.25*(Number(sys.cpu_pct)||0)+0.15*(Number(sys.ram_pct)||0),0,100);
    $('pressure').textContent=Math.round(pressure)+'٪';
    $('pressure-bar').style.width=pressure+'%';

    const procs=d.processes||{};
    const p=(key)=>({cpu:Number(procs[key]&&procs[key].cpu_pct)||0,rss:Number(procs[key]&&procs[key].rss_mb)||0});
    for(const [key,id] of [['ollama','p-ol'],['deepseek','p-ds'],['chrome','p-ch'],['python','p-py']]){
      const v=p(key); $(id).style.width=clamp(v.cpu,0,100)+'%'; $(id+'-v').textContent=v.cpu.toFixed(1)+'%';
    }

    $('notes-live').textContent=`حالت: ${up?'Ollama up':'Ollama down'} · مدل: ${modelCount} · DeepSeek: ${ds.available?'active':(ds.reason||'unlinked')} · خطای ابری: ${Number(o.requests&&o.requests.cloud_errors)||0} · هزینهٔ تخمینی: ${ds.cost_usd!=null?'$'+Number(ds.cost_usd).toFixed(4):'—'}`;
    const rangeLabel=S.range>=3600?(S.range/3600)+'h':S.range+'s';
    $('footer-state').textContent=`آخرین به‌روزرسانی: ${new Date(d.ts*1000).toLocaleTimeString('en-GB',{hour12:false})} · ${rangeLabel}`;
    $('clock').textContent=new Date(d.ts*1000).toLocaleTimeString('en-GB',{hour12:false});

    draw();
  }

  function draw(){
    if(!S.data){ return; }
    const dsAct=activitySeries('ds_out',40);
    const olAct=activitySeries('ollama_eval',60);
    drawEEG('eeg-ds',dsAct,COL.violet);
    drawEEG('eeg-ol',olAct,COL.teal);
    drawECG();
    drawTask();
  }

  function escapeHtml(s){
    return String(s==null?'':s).replace(/[&<>"']/g,(c)=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  }

  function emptySeries(){
    return {t:[],ollama_cpu:[],ollama_eval:[],ds_out:[],system_cpu:[],system_ram:[],system_gpu:[],vram:[]};
  }
  function setLive(mode){
    const el=$('live'), txt=$('live-text');
    if(mode==='sse'){el.className='live';txt.textContent='زنده · SSE';}
    else if(mode==='poll'){el.className='live';txt.textContent='زنده · polling';}
    else if(mode==='pause'){el.className='live pause';txt.textContent='متوقف';}
    else {el.className='live off';txt.textContent='قطع اتصال';}
    S.mode=mode;
  }
  function sampleOf(d){
    const dsKnown = !!(d.deepseek && d.deepseek.tokens_known && d.deepseek.tokens);
    return {
      t:Number(d.ts)||Date.now()/1000,
      ollama_cpu:Number(d.ollama&&d.ollama.cpu_pct)||0,
      ollama_eval:Number(d.ollama&&d.ollama.tokens&&d.ollama.tokens.eval)||0,
      ds_out: dsKnown ? (Number(d.deepseek.tokens.output)||0) : null,
      system_cpu:Number(d.system&&d.system.cpu_pct)||0,
      system_ram:Number(d.system&&d.system.ram_pct)||0,
      system_gpu:Number(d.system&&d.system.gpu_pct)||0,
      vram:Number(d.system&&d.system.vram_used_mb)||0,
    };
  }
  function ensureSeries(d){
    if(!S.series || !S.series.t || !S.series.t.length){
      const incoming=d&&d.series;
      S.series=(incoming&&incoming.t&&incoming.t.length)?incoming:emptySeries();
    }
  }
  function appendSample(d){
    ensureSeries(d);
    const s=S.series, p=sampleOf(d);
    const last=s.t.length?Number(s.t[s.t.length-1]):0;
    if(p.t-last>=.35){
      for(const k of ['t','ollama_cpu','ollama_eval','ds_out','system_cpu','system_ram','system_gpu','vram']){
        s[k].push(p[k]);
      }
    }
    const cutoff=p.t-S.range;
    let i=0;
    while(i<s.t.length && Number(s.t[i])<cutoff) i++;
    if(i>0){ for(const k of Object.keys(s)) s[k]=s[k].slice(i); }
  }
  function apply(d){
    if(!d || d.error) return;
    S.data=d;
    if(S.series && S.series.t && S.series.t.length) appendSample(d); else ensureSeries(d);
    S.data.series=S.series;
    S.error=null;
    render();
  }
  async function seed(){
    try{
      const res=await fetch(withReadToken(withProject(`/api/live?seconds=${S.range}`)),{cache:'no-store'});
      if(!res.ok) throw new Error('HTTP '+res.status);
      const d=await res.json();
      S.data=d;
      S.series=(d.series&&d.series.t&&d.series.t.length)?d.series:emptySeries();
      S.data.series=S.series;
      S.error=null;
      render();
      return true;
    }catch(err){
      S.error=String(err&&err.message||err);
      setLive('off');
      $('footer-state').textContent='قطع اتصال به پنل — تلاش دوباره…';
      return false;
    }
  }
  async function loadProjects(){
    try{
      const res=await fetch(withReadToken('/api/projects'),{cache:'no-store'});
      if(!res.ok) throw new Error('HTTP '+res.status);
      const data=await res.json();
      S.projects=data.projects||[];
      const sel=$('project');
      const previous=S.project;
      sel.innerHTML='<option value="">— بدون پروژه —</option>' + S.projects.map((p)=>{
        const label=`${p.id} · ${p.phase||'unknown'}${p.busy?' · busy':''}`;
        return `<option value="${escapeHtml(p.id)}">${escapeHtml(label)}</option>`;
      }).join('');
      if(previous && S.projects.some(p=>p.id===previous)) S.project=previous;
      else {
        const preferred=S.projects.find(p=>p.busy) || S.projects.find(p=>p.session&&p.session.available) || S.projects[0];
        S.project=preferred?preferred.id:'';
      }
      sel.value=S.project;
      if(data.errors && data.errors.length){
        $('footer-state').textContent='خطای خواندن پروژه: ' + data.errors[0];
      }
    }catch(err){
      S.projects=[];
      S.project='';
    }
  }
  function stopUpdates(){
    if(S.es){ S.es.close(); S.es=null; }
    if(S.pollTimer){ clearInterval(S.pollTimer); S.pollTimer=null; }
  }
  async function pollOnce(){
    if(S.paused) return;
    try{
      const res=await fetch(withReadToken(withProject(`/api/live?seconds=${S.range}`)),{cache:'no-store'});
      if(!res.ok) throw new Error('HTTP '+res.status);
      const d=await res.json();
      S.data=d;
      S.series=(d.series&&d.series.t)?d.series:emptySeries();
      S.data.series=S.series;
      S.error=null;
      setLive('poll');
      render();
    }catch(err){
      S.error=String(err&&err.message||err);
      setLive('off');
      $('footer-state').textContent='قطع اتصال به پنل — تلاش دوباره…';
    }
  }
  function startPolling(){
    if(S.pollTimer) return;
    setLive('poll');
    S.pollTimer=setInterval(pollOnce,1000);
    pollOnce();
  }
  function connectSSE(){
    if(S.paused) return;
    stopUpdates();
    if(!window.EventSource){ startPolling(); return; }
    try{
      const es=new EventSource(withReadToken(withProject('/api/live/stream')));
      S.es=es;
      es.onopen=()=>setLive('sse');
      es.onmessage=(ev)=>{
        try{
          const d=JSON.parse(ev.data);
          if(d.error) throw new Error(d.error);
          apply(d);
          setLive('sse');
        }catch(err){
          S.error=String(err&&err.message||err);
          setLive('off');
        }
      };
      es.onerror=()=>{
        if(es.readyState===EventSource.CLOSED){
          es.close();
          if(S.es===es) S.es=null;
          setLive('off');
          startPolling();
        }
      };
    }catch(err){
      S.error=String(err&&err.message||err);
      startPolling();
    }
  }

  function download(name, content, type){
    const blob=new Blob([content],{type});
    const url=URL.createObjectURL(blob);
    const a=document.createElement('a'); a.href=url; a.download=name; document.body.appendChild(a); a.click(); a.remove();
    setTimeout(()=>URL.revokeObjectURL(url),1000);
  }
  function exportJSON(){
    if(!S.data) return;
    download(`live-${Date.now()}.json`,JSON.stringify(S.data,null,2),'application/json');
  }
  function exportCSV(){
    const s=S.data&&S.data.series; if(!s||!s.t) return;
    const keys=['t','ollama_cpu','ollama_eval','ds_out','system_cpu','system_ram','system_gpu','vram'];
    const lines=[keys.join(',')];
    for(let i=0;i<s.t.length;i++) lines.push(keys.map(k=>s[k]?s[k][i]:'').join(','));
    download(`live-${Date.now()}.csv`,lines.join('\n'),'text/csv;charset=utf-8');
  }

  function boot(){
    setup();
    $('range').value=String(S.range);
    $('live-text').textContent='در حال اتصال…';
    $('range').addEventListener('change',(e)=>{
      S.range=Number(e.target.value)||60;
      if(S.paused) return;
      seed();
      if(!S.es) connectSSE();
    });
    $('project').addEventListener('change',(e)=>{
      S.project=e.target.value||'';
      stopUpdates();
      if(S.paused) return;
      seed().then(()=>connectSSE());
    });
    $('pause').addEventListener('click',()=>{
      S.paused=!S.paused;
      $('pause').textContent=S.paused?'ادامه':'توقف';
      $('pause').style.borderColor=S.paused?'var(--amber)':'';
      $('pause').style.color=S.paused?'var(--amber)':'';
      if(S.paused){
        stopUpdates();
        setLive('pause');
      }else{
        seed().then(()=>connectSSE());
      }
    });
    $('export-json').addEventListener('click',exportJSON);
    $('export-csv').addEventListener('click',exportCSV);
    loadProjects().then(()=>seed()).then(()=>connectSSE());
  }
  document.addEventListener('DOMContentLoaded',boot);
})();
