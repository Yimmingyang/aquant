export function statusLabel(status:string){return ({not_applicable:'暂不适用 · 等待交易条件',qualified:'条件通过',technical_shape_watch:'形态观察 · 证据未齐',missing_data:'缺少数据',reject:'未通过',watch:'观察候选',unavailable:'缺少数据',entry:'条件通过'} as Record<string,string>)[status]||'待核验';}
export class RunGate { private version=0; begin(){return ++this.version;} cancel(){++this.version;} isCurrent(value:number){return value===this.version;} }
export async function requestLab(token:string,path:string,body?:unknown,signal?:AbortSignal,fetcher:typeof fetch=fetch){
 const response=await fetcher(path,{method:body?'POST':'GET',headers:{Authorization:`Bearer ${token}`,...(body?{'Content-Type':'application/json'}:{})},body:body?JSON.stringify(body):undefined,signal});
 if(response.status===401||response.status===403)throw new Error('登录已过期或无权访问，请重新登录后重试');
 if(!response.ok){const data=await response.json().catch(()=>null);const message=data?.message;if(response.status===400&&typeof message==='string'&&message.trim())throw new Error(message.slice(0,600));throw new Error(`策略服务暂不可用（${response.status}），请稍后重试`);}
 return response.json();
}
export function groupResults<T extends {qualified?:boolean;action?:string;status?:string}>(results:T[]){const groups:{qualified:T[];watch:T[];missing:T[];reject:T[];ineligible:T[]}={qualified:[],watch:[],missing:[],reject:[],ineligible:[]};for(const row of results){if(row.status==='not_applicable')groups.ineligible.push(row);else if(row.qualified||row.action==='entry'||row.status==='qualified')groups.qualified.push(row);else if(row.action==='watch'||row.status==='technical_shape_watch')groups.watch.push(row);else if(row.action==='unavailable'||row.status==='missing_data')groups.missing.push(row);else groups.reject.push(row);}return groups;}
