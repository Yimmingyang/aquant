'use strict';
const $=s=>document.querySelector(s), defaults=['US.AAPL','US.NVDA','US.MSFT','US.TSLA','US.AMZN','US.GOOGL','US.META'], benchmarks=['US.SPY','US.QQQ','US.DIA'];
const names={'US.AAPL':'苹果','US.NVDA':'英伟达','US.MSFT':'微软','US.TSLA':'特斯拉','US.AMZN':'亚马逊','US.GOOGL':'谷歌','US.META':'Meta'};
let watches=[...defaults];
try{const stored=JSON.parse(localStorage.getItem('wangjian-watchlist'));if(Array.isArray(stored)&&stored.length&&stored.length<=12&&stored.every(x=>typeof x==='string'&&/^US\.[A-Z][A-Z0-9-]{0,10}(?:\.[A-Z]{1,2})?$/.test(x)))watches=[...new Set(stored)];}catch{}
let selected=watches[0], days=90, quotes=new Map(), remaining=30, busy=false, chartVersion=0;
function el(tag,className,text){const n=document.createElement(tag);if(className)n.className=className;if(text!==undefined)n.textContent=text;return n;}
const num=(v,d=2)=>typeof v==='number'&&Number.isFinite(v)?v.toLocaleString('en-US',{minimumFractionDigits:d,maximumFractionDigits:d}):'—';
const signed=(v,suffix='')=>typeof v==='number'&&Number.isFinite(v)?(v>0?'+':'')+num(v)+suffix:'—';
const direction=v=>typeof v!=='number'?'neutral':v<0?'down':v>0?'up':'neutral';
function notice(message){$('#notice').textContent=message||'';$('#notice').hidden=!message;}
function persist(){try{localStorage.setItem('wangjian-watchlist',JSON.stringify(watches));}catch{notice('浏览器未允许保存自选，当前列表将在本次访问中保留。');}}
async function api(url){const controller=new AbortController(),timer=setTimeout(()=>controller.abort(),22000);try{const r=await fetch(url,{signal:controller.signal});let body;try{body=await r.json();}catch{throw new Error('服务正在恢复，请稍后重试');}if(!r.ok)throw new Error(body.message||'行情暂时不可用，请稍后重试');return body;}finally{clearTimeout(timer);}}
function renderRows(){
 const root=$('#stock-rows');root.replaceChildren();$('#watch-count').textContent=watches.length;
 for(const code of watches){const q=quotes.get(code),row=el('div','stock-row'+(selected===code?' selected':''));
  const select=el('button','stock-select');select.type='button';select.setAttribute('aria-label','查看 '+code.slice(3)+' 走势');select.setAttribute('aria-pressed',String(selected===code));select.append(el('span','stock-ticker',code.slice(3)),el('span','stock-name',q?.name||names[code]||'等待行情'));select.onclick=()=>choose(code);
  const remove=el('button','remove','×');remove.type='button';remove.setAttribute('aria-label','移除 '+code.slice(3));remove.onclick=()=>{if(watches.length===1)return notice('至少保留一只自选股票');watches=watches.filter(x=>x!==code);persist();if(selected===code)choose(watches[0]);else renderRows();};
  row.append(select,el('span','row-price',num(q?.price)),el('span','row-change '+direction(q?.change_pct),signed(q?.change_pct,'%')),remove);root.append(row);
 }
}
function renderDetail(){
 const q=quotes.get(selected);$('#selected-title').replaceChildren(document.createTextNode(selected.slice(3)),el('span','',q?.name||names[selected]||''));
 $('#detail-price').textContent=num(q?.price);const change=$('#detail-change');change.textContent=q?signed(q.change)+' ('+signed(q.change_pct,'%')+')':'等待行情';change.className='detail-change '+direction(q?.change_pct);
 for(const key of ['open','high','low'])$('#detail-'+key).textContent=num(q?.[key]);
 $('#detail-volume').textContent=typeof q?.volume==='number'?new Intl.NumberFormat('zh-CN',{notation:'compact',maximumFractionDigits:2}).format(q.volume):'—';
 $('#quote-time').textContent='报价时间 '+(q?.time||'—');
}
function choose(code){selected=code;renderRows();renderDetail();loadChart();}
async function refresh(){
 if(busy)return;busy=true;$('#refresh').disabled=true;
 try{const all=[...new Set([...watches,...benchmarks])];const result=await api('/opend-api/quotes?symbols='+encodeURIComponent(all.join(',')));quotes=new Map(result.data.map(q=>[q.symbol,q]));
  renderRows();renderDetail();
  for(const code of benchmarks){const card=document.querySelector('[data-benchmark="'+code+'"]'),q=quotes.get(code);card.querySelector('.benchmark-price').textContent=num(q?.price);const n=card.querySelector('.benchmark-change');n.textContent=q?signed(q.change_pct,'%')+'  '+signed(q.change):'暂无权限或数据';n.className='benchmark-change '+direction(q?.change_pct);}
  $('#connection-dot').className=result.stale?'failed':'connected';$('#connection-text').replaceChildren(document.createTextNode(result.stale?'显示缓存行情':'行情已连接'),el('small','', '数据源 · Futu OpenD'));
  $('#last-update').textContent='同步于 '+new Date(result.fetched_at).toLocaleTimeString('zh-CN',{hour12:false});notice(result.stale?result.message:'');remaining=30;
 }catch(error){notice(error.name==='AbortError'?'行情请求超时，请稍后刷新':error.message);$('#connection-dot').className='failed';$('#connection-text').replaceChildren(document.createTextNode('行情暂不可用'),el('small','','等待重新连接'));}
 finally{busy=false;$('#refresh').disabled=false;}
}
function svgEl(tag,attributes,text){const n=document.createElementNS('http://www.w3.org/2000/svg',tag);for(const[k,v]of Object.entries(attributes))n.setAttribute(k,String(v));if(text!==undefined)n.textContent=text;return n;}
function drawChart(rows){
 const root=$('#chart');root.replaceChildren();
 if(rows.length<2){root.append(el('div','chart-state','暂无足够的日线数据'));return;}
 const w=600,h=250,left=10,right=55,top=18,bottom=28,prices=rows.map(x=>x.close);let low=Math.min(...prices),high=Math.max(...prices);const pad=(high-low)*.12||high*.02||1;low-=pad;high+=pad;
 const x=i=>left+i/(rows.length-1)*(w-left-right),y=p=>top+(high-p)/(high-low)*(h-top-bottom);
 const svg=svgEl('svg',{viewBox:`0 0 ${w} ${h}`,role:'img','aria-label':selected.slice(3)+' 最近 '+days+' 天前复权收盘价走势'});
 const defs=svgEl('defs',{}),gradient=svgEl('linearGradient',{id:'chart-gradient',x1:0,x2:0,y1:0,y2:1});gradient.append(svgEl('stop',{offset:'0%','stop-color':'#8eac69','stop-opacity':'.23'}),svgEl('stop',{offset:'100%','stop-color':'#b9d695','stop-opacity':'.015'}));defs.append(gradient);svg.append(defs);
 for(let i=0;i<4;i++){const price=low+(high-low)*i/3,cy=y(price);svg.append(svgEl('line',{x1:left,x2:w-right,y1:cy,y2:cy,stroke:'#e8ede3','stroke-dasharray':'3 5'}),svgEl('text',{x:w-right+8,y:cy+3,fill:'#9da991','font-size':10},num(price)));}
 const path=rows.map((r,i)=>(i?'L':'M')+x(i).toFixed(2)+','+y(r.close).toFixed(2)).join(' ');svg.append(svgEl('path',{d:path+` L${x(rows.length-1)},${h-bottom} L${left},${h-bottom} Z`,fill:'url(#chart-gradient)'}),svgEl('path',{d:path,fill:'none',stroke:'#739c4c','stroke-width':2.4,'stroke-linejoin':'round','stroke-linecap':'round'}));
 for(const i of [0,Math.floor((rows.length-1)/2),rows.length-1])svg.append(svgEl('text',{x:x(i),y:h-7,'text-anchor':i===0?'start':i===rows.length-1?'end':'middle',fill:'#a2ad96','font-size':10},rows[i].date.slice(5)));
 const cursor=svgEl('line',{x1:0,x2:0,y1:top,y2:h-bottom,stroke:'#9aaf7d','stroke-dasharray':'3 3',visibility:'hidden'}),dot=svgEl('circle',{r:4,fill:'#648e3f',stroke:'white','stroke-width':2,visibility:'hidden'});svg.append(cursor,dot);root.append(svg);const tip=el('div','tooltip');tip.hidden=true;root.append(tip);
 svg.addEventListener('pointermove',e=>{const rect=svg.getBoundingClientRect(),px=(e.clientX-rect.left)/rect.width*w,index=Math.min(rows.length-1,Math.max(0,Math.round((px-left)/(w-left-right)*(rows.length-1)))),r=rows[index];cursor.setAttribute('x1',x(index));cursor.setAttribute('x2',x(index));cursor.setAttribute('visibility','visible');dot.setAttribute('cx',x(index));dot.setAttribute('cy',y(r.close));dot.setAttribute('visibility','visible');tip.hidden=false;tip.textContent=r.date+' · 收盘 $'+num(r.close);});
 svg.addEventListener('pointerleave',()=>{tip.hidden=true;cursor.setAttribute('visibility','hidden');dot.setAttribute('visibility','hidden');});
 $('#chart-caption').textContent=rows[0].date+' — '+rows.at(-1).date;
 const table=el('table'),thead=el('thead'),head=el('tr');for(const t of ['日期','开盘','最高','最低','收盘'])head.append(el('th','',t));thead.append(head);table.append(thead);const body=el('tbody');for(const r of rows.slice(-15).reverse()){const tr=el('tr');for(const v of [r.date,num(r.open),num(r.high),num(r.low),num(r.close)])tr.append(el('td','',v));body.append(tr);}table.append(body);$('#history-table').replaceChildren(table);
}
async function loadChart(){const version=++chartVersion,code=selected;$('#chart').replaceChildren(el('div','chart-state','正在加载日线…'));$('#history-table').replaceChildren();$('#chart-caption').textContent='日线走势';try{const result=await api('/opend-api/history?symbol='+encodeURIComponent(code)+'&days='+days);if(version!==chartVersion)return;drawChart(result.data);if(result.stale)$('#chart-caption').textContent+=' · 缓存数据';}catch(error){if(version===chartVersion)$('#chart').replaceChildren(el('div','chart-state',error.name==='AbortError'?'日线请求超时，请切换范围重试':error.message));}}
$('#add-form').addEventListener('submit',async e=>{e.preventDefault();let code=$('#ticker').value.trim().toUpperCase();if(!code.startsWith('US.'))code='US.'+code;if(!/^US\.[A-Z][A-Z0-9-]{0,10}(?:\.[A-Z]{1,2})?$/.test(code))return notice('请输入美股代码，例如 AAPL、NVDA');if(watches.includes(code)){choose(code);$('#ticker').value='';return;}if(watches.length>=12)return notice('最多添加 12 只自选股票');const button=e.currentTarget.querySelector('button');button.disabled=true;try{const result=await api('/opend-api/quotes?symbols='+encodeURIComponent(code));if(!result.data.some(x=>x.symbol===code&&x.price!==null))throw new Error('未找到可用报价，请确认美股代码');watches.push(code);for(const q of result.data)quotes.set(q.symbol,q);persist();$('#ticker').value='';notice('');choose(code);await refresh();}catch(error){notice(error.name==='AbortError'?'查询超时，请重试':error.message);}finally{button.disabled=false;}});
document.querySelectorAll('[data-days]').forEach(button=>button.onclick=()=>{days=Number(button.dataset.days);document.querySelectorAll('[data-days]').forEach(b=>b.classList.toggle('selected',b===button));loadChart();});
$('#refresh').onclick=()=>refresh();$('#date-label').textContent=new Date().toLocaleDateString('zh-CN',{year:'numeric',month:'long',day:'numeric',weekday:'long'});
renderRows();renderDetail();refresh();loadChart();
setInterval(()=>{if(document.hidden||busy)return;remaining--;$('#countdown').textContent=Math.max(0,remaining)+'s';if(remaining<=0){remaining=30;refresh();}},1000);
document.addEventListener('visibilitychange',()=>{if(!document.hidden)refresh();});
