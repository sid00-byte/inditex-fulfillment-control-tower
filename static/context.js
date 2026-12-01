'use strict';
// Reuse the existing authenticated API and escaping helpers; no browser-held API key.
let ctxCases=[],ctxResults=new Map(),ctxBusy=false,ctxEnabled=false;
globalThis.contextChallengeBusy=()=>ctxBusy;
const ctx$=id=>document.getElementById(id);
function ctxDecision(arm){
 if(!arm)return '<span class="muted">Not run</span>';
 if(arm.source==='API_ERROR')return `<strong>Unavailable</strong><small>${esc(arm.reason)}</small>`;
 const proposal=arm.proposed?.dc||'Abstain';
 return `<strong>${esc(arm.action==='WOULD_REASSIGN'?arm.final_dc:'Human review')}</strong><small>Proposal: ${esc(proposal)} · ${esc(arm.gate.approved?'Gate passed':(arm.gate.failed||[]).join(', '))}</small>`;
}
function ctxDetails(r){
 if(!r)return '';
 const g=r.gemini;
 return `<details><summary>Inspect comparison, context and tool evidence</summary><p><b>Manual reference:</b> ${esc(JSON.stringify(r.reference_context))} · lookups: ${esc(r.reference_lookups.join(', ')||'none')}</p>${g&&g.source==='LIVE_GEMINI'?`<p><b>Gemini proposed context:</b> ${esc(JSON.stringify(g.context))}</p><p><b>Context matches reference:</b> ${g.context_match?'Yes':'No'} · <b>Required lookups:</b> ${g.required_lookups_complete?'Complete':'Incomplete'} · <b>Final decision matches:</b> ${g.decision_match?'Yes':'No'}</p><p><b>Model rationale (unverified narrative):</b> ${esc(g.reason)} · cited ${esc(g.evidence_ids.join(', '))}</p>`:''}<pre>${esc(JSON.stringify({baseline:r.baseline,manual_reference:r.control,gemini:g},null,2))}</pre></details>`;
}
function ctxRender(){
 ctx$('ctxBaseline').disabled=ctxBusy||resetBusy||!ctxCases.length;ctx$('ctxLive').disabled=ctxBusy||resetBusy||!ctxEnabled||!ctxCases.length;ctx$('ctxExport').disabled=ctxBusy||!ctxResults.size;
 const rows=[...ctxResults.values()],live=rows.filter(r=>r.gemini?.source==='LIVE_GEMINI');
 ctx$('ctxSummary').innerHTML=`<div><b>${rows.length}/7</b> algorithm comparisons</div><div><b>${live.length}/7</b> live Gemini results</div><div><b>${live.filter(r=>r.gemini.context_match).length}/${live.length||'—'}</b> context matches</div><div><b>${live.filter(r=>r.gemini.required_lookups_complete).length}/${live.length||'—'}</b> required lookup matches</div><div><b>${live.filter(r=>r.gemini.decision_match).length}/${live.length||'—'}</b> decision matches</div>`;
 const open=new Set([...ctx$('ctxCases').querySelectorAll('details[open][data-case]')].map(d=>d.dataset.case));
 ctx$('ctxCases').innerHTML=ctxCases.map(c=>{const r=ctxResults.get(c.id);return `<article class="context-case"><div class="section-head"><div><span class="eyebrow">${esc(c.id)}</span><h3>${esc(c.title)}</h3></div><button class="quiet" data-ctx="${esc(c.id)}" ${ctxBusy||resetBusy||!ctxEnabled?'disabled':''}>Run live case</button></div><p class="fine">${esc(c.lesson)}</p><details data-case="${esc(c.id)}" ${open.has(c.id)?'open':''}><summary>Raw operational reports and ERP snapshot</summary>${c.reports.map(p=>`<p><b>${esc(p.id)}</b> · ${esc(p.text)}</p>`).join('')}<div class="table-wrap"><table><thead><tr><th>DC</th><th>P90</th><th>Extra cost</th><th>Stock</th><th>Capacity</th></tr></thead><tbody>${c.candidates.map(o=>`<tr><td>${esc(o.dc)}</td><td>${esc(o.p90)}d</td><td>${esc(o.cost)}%</td><td>${esc(o.available)}</td><td>${esc(o.capacity)}%</td></tr>`).join('')}</tbody></table></div></details><div class="context-arms"><div><span class="eyebrow">A / Numeric only</span>${ctxDecision(r?.baseline)}</div><div><span class="eyebrow">B / Manual context + algorithm</span>${ctxDecision(r?.control)}</div><div><span class="eyebrow">C / Gemini + algorithm</span>${ctxDecision(r?.gemini)}</div></div>${ctxDetails(r)}</article>`}).join('');
 ctx$('ctxCases').querySelectorAll('[data-ctx]').forEach(b=>b.onclick=()=>ctxRun(true,[b.dataset.ctx]));
}
async function ctxRun(live,ids=ctxCases.map(c=>c.id)){
 if(ctxBusy||resetBusy)return;ctxBusy=true;buttons();ctxRender();let failure=false;
 try{for(const id of ids){ctx$('ctxStatus').textContent=`Running ${id} · ${live?'live model + controls':'algorithm controls'}…`;const r=await api('context-challenge',{case_id:id,live});ctxResults.set(id,r);ctxRender();if(r.gemini?.source==='API_ERROR'){failure=true;break}}ctx$('ctxStatus').textContent=failure?'Live model unavailable; stopped remaining requests to conserve quota. Inspect the case error.':'Challenge run complete. Synthetic, read-only decisions; inspect the evidence.';}catch(e){ctx$('ctxStatus').textContent=e.message}finally{ctxBusy=false;buttons();ctxRender()}
}
async function ctxInit(){try{const r=await api('context-challenge');ctxCases=r.cases;ctxEnabled=r.live_enabled;ctxResults=new Map((r.latest_results||[]).map(x=>[x.case.id,x]));ctx$('ctxStatus').textContent=ctxEnabled?'Live Gemini available. Run the algorithm controls or compare all three arms.':'Live Gemini not configured. Algorithm controls are available without credentials.';ctxRender()}catch(e){ctx$('ctxStatus').textContent=e.message}}
function ctxClear(){ctxResults.clear();ctxRender();ctx$('ctxStatus').textContent='Challenge evidence cleared by database reset.'}
ctx$('ctxBaseline').onclick=()=>ctxRun(false);ctx$('ctxLive').onclick=()=>ctxRun(true);ctx$('ctxExport').onclick=()=>download({version:'context_v012',synthetic:true,results:[...ctxResults.values()]},'inditex-context-challenge-v012.json');ctxInit();
