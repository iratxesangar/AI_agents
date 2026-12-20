import { env } from 'cloudflare:workers';
import { stateSchema, closingIssues, validationMessage } from '../../model';
import { getChatGPTUser } from '../../chatgpt-auth';
export const dynamic='force-dynamic';
async function identity(){const user=await getChatGPTUser();return user?.userId??(process.env.NODE_ENV==='development'?'local-preview':null);}
function json(body:unknown,status=200){return Response.json(body,{status,headers:{'Cache-Control':'no-store'}});}
export async function GET(){const user=await identity();if(!user)return json({error:'Inicia sesión para abrir tu laboratorio.'},401);if(!env.DB)return json({error:'El almacenamiento no está disponible.'},503);const row=await env.DB.prepare('SELECT payload, revision FROM labs WHERE user_id = ?').bind(user).first<{payload:string,revision:number}>();return json({state:row?JSON.parse(row.payload):{exercises:[]},revision:row?.revision??0});}
export async function PUT(request:Request){
 const user=await identity();if(!user)return json({error:'Inicia sesión para guardar.'},401);
 const origin=request.headers.get('origin');if(origin&&origin!==new URL(request.url).origin)return json({error:'Origen no permitido.'},403);
 if(!env.DB)return json({error:'El almacenamiento no está disponible.'},503);
 const raw=await request.text();if(raw.length>1000000)return json({error:'El laboratorio supera el límite de 1 MB. Exporta tus registros antes de añadir más.'},413);
 let body;try{body=JSON.parse(raw);}catch{return json({error:'Formato de datos inválido.'},400);}
 if(!body||typeof body!=='object'||!Number.isInteger(body.revision)||body.revision<0)return json({error:'El formato de guardado no es válido.'},400);
 const parsed=stateSchema.safeParse(body.state);if(!parsed.success){const issue=parsed.error.issues[0];const message=issue.code==='too_big'?`supera el máximo de ${issue.maximum} ${issue.type==='string'?'caracteres':'elementos'}.`:issue.code==='too_small'?`necesita al menos ${issue.minimum} ${issue.type==='string'?'caracteres':'unidades'}.`:'revisa el valor introducido.';return json({error:validationMessage(issue.path,message)},400);}
 const state=parsed.data;
 for(const e of state.exercises){const ids=e.iterations.map(v=>v.id);if(new Set(ids).size!==ids.length||e.iterations.some((v,i)=>v.number!==i+1||(!v.closedAt&&i!==e.iterations.length-1)))return json({error:'El orden de las iteraciones no es válido.'},400);for(const v of e.iterations){if(new Set(v.tests.map(t=>t.id)).size!==v.tests.length||new Set(v.criteria.map(c=>c.id)).size!==v.criteria.length)return json({error:'Hay identificadores duplicados.'},400);const issues=v.closedAt?closingIssues(v):[];if(issues.length)return json({error:`${e.title} · Iteración ${v.number}: ${issues[0].message}`,issues},400);}}
 if(new Set(state.exercises.map(e=>e.id)).size!==state.exercises.length)return json({error:'Hay ejercicios duplicados.'},400);
 const prior=await env.DB.prepare('SELECT payload, revision FROM labs WHERE user_id = ?').bind(user).first<{payload:string,revision:number}>();
 if((prior?.revision??0)!==body.revision)return json({error:'Hay cambios guardados desde otra pestaña. Exporta tus cambios y recarga para sincronizar.'},409);
 if(prior){const old=stateSchema.parse(JSON.parse(prior.payload));for(const e of old.exercises)for(const v of e.iterations.filter(v=>v.closedAt)){const next=state.exercises.find(x=>x.id===e.id)?.iterations.find(x=>x.id===v.id);if(JSON.stringify(v)!==JSON.stringify(next))return json({error:'Las iteraciones cerradas conservan sus evidencias. Crea una nueva iteración para hacer cambios.'},400);}}
 const updated=await env.DB.prepare('INSERT INTO labs (user_id,payload,revision,updated_at) VALUES (?,?,1,?) ON CONFLICT(user_id) DO UPDATE SET payload=excluded.payload, revision=labs.revision+1, updated_at=excluded.updated_at WHERE labs.revision = ? RETURNING revision').bind(user,JSON.stringify(state),new Date().toISOString(),body.revision).first<{revision:number}>();
 if(!updated)return json({error:'Otro guardado se ha adelantado. Exporta tus cambios y recarga.'},409);
 return json({revision:updated.revision});
}
