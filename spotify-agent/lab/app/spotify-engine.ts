import { defaultCriteria, type MusicCriteria, type MusicSnapshot, type MusicTrack } from './spotify-types';
const norm=(s:string)=>s.normalize('NFKC').toLocaleLowerCase('es').trim();
export function musicProfile(s:MusicSnapshot){
 const unique=new Map([...s.top,...s.recent].map(t=>[t.id,t]));const artists=new Map<string,{name:string,count:number}>();
 for(const t of unique.values())for(const a of new Set(t.artists.map(norm))){const name=t.artists.find(x=>norm(x)===a)!;const prior=artists.get(a);artists.set(a,{name:prior?.name??name,count:(prior?.count??0)+1});}
 return {tracks:unique.size,artists:[...artists.values()].sort((a,b)=>b.count-a.count||a.name.localeCompare(b.name)),knownIds:new Set(unique.keys())};
}
export function recommend(s:MusicSnapshot,c:MusicCriteria,feedback:Record<string,'like'|'dislike'>={}){
 const profile=musicProfile(s),knownArtists=new Set(profile.artists.map(a=>norm(a.name))),known=profile.knownIds;
 const preferred=new Set(c.preferredArtists.map(norm)),genres=new Set(c.genres.map(norm)),languages=new Set(c.languages.map(norm)),excluded=new Set(c.excludedArtists.map(norm));
 const rejected:{id:string,title:string,reason:string}[]=[],pool:{track:MusicTrack,score:number,reasons:string[],unheard:boolean}[]=[],seen=new Set<string>();
 for(const t of s.candidates){
  let reason='';const artists=t.artists.map(norm);
  if(seen.has(t.id))reason='ID duplicado';else if(feedback[t.id]==='dislike')reason='Descartada por tu valoración';else if(artists.some(a=>excluded.has(a)))reason='Artista excluido';
  else if(!c.allowExplicit&&t.explicit!==false)reason=t.explicit===null?'Contenido explícito sin verificar':'Contenido explícito excluido';
  else if(t.durationMs===null)reason='Duración sin verificar';else if(t.durationMs>c.maxMinutes*60000)reason='Supera la duración máxima';
  else if(genres.size&&!t.genres.some(g=>genres.has(norm(g))))reason=t.genres.length?'No cumple el género solicitado':'Género sin verificar';
  else if(languages.size&&(!t.language||!languages.has(norm(t.language))))reason=t.language?'No cumple el idioma solicitado':'Idioma sin verificar';
  else if(c.onlyUnheard&&known.has(t.id))reason='Ya aparece en la muestra escuchada';
  seen.add(t.id);if(reason){rejected.push({id:t.id,title:t.title,reason});continue;}
  const reasons=['Cumple las restricciones comprobables'],unheard=!known.has(t.id);let score=0;
  if(artists.some(a=>preferred.has(a))){score+=5;reasons.push('Coincide con un artista que has indicado');}
  if(artists.some(a=>knownArtists.has(a))){score+=3;reasons.push('El artista aparece en tu muestra musical');}
  if(genres.size){score+=2;reasons.push('Género verificado en la captura');}
  if(unheard){score+=c.discovery/20;reasons.push('La pista no aparece en esta muestra escuchada');}else{score+=(100-c.discovery)/50;reasons.push('Pista conocida en esta muestra');}
  if(feedback[t.id]==='like'){score+=4;reasons.push('Has indicado que te interesa');}
  pool.push({track:t,score:Math.round(score*100)/100,reasons,unheard});
 }
 pool.sort((a,b)=>b.score-a.score||a.track.id.localeCompare(b.track.id));
 const selected:typeof pool=[],counts=new Map<string,number>();
 for(const row of pool){if(selected.length===c.count)break;const artists=[...new Set(row.track.artists.map(norm))];if(artists.some(a=>(counts.get(a)??0)>=c.maxPerArtist)){rejected.push({id:row.track.id,title:row.track.title,reason:'Límite de pistas por artista'});continue;}selected.push(row);for(const a of artists)counts.set(a,(counts.get(a)??0)+1);}
 return {selected,rejected,requested:c.count,shortfall:c.count-selected.length,contextApplied:false,engine:'baseline-1' as const};
}
export function compareProfiles(a:MusicSnapshot,b:MusicSnapshot){
 if(a.id===b.id)return {comparable:false,reason:'Selecciona dos capturas distintas.'};
 if(a.window==='unspecified'||b.window==='unspecified')return {comparable:false,reason:'La fuente no especifica la ventana temporal. No se calcula una tendencia comparable.'};
 if(Date.parse(b.capturedAt)<Date.parse(a.capturedAt))return {comparable:false,reason:'La captura posterior debe ser igual o más reciente en fecha.'};
 if(a.source!==b.source||a.window!==b.window)return {comparable:false,reason:'Usa la misma fuente y ventana temporal para comparar.'};
 const pa=musicProfile(a),pb=musicProfile(b);if(pa.tracks<3||pb.tracks<3)return {comparable:false,reason:'Necesitas al menos tres pistas únicas por captura.'};
 const aa=new Set(pa.artists.map(x=>norm(x.name))),bb=new Set(pb.artists.map(x=>norm(x.name))),union=new Set([...aa,...bb]);const overlap=[...aa].filter(x=>bb.has(x)).length;
 return {comparable:true,change:Math.round((1-overlap/union.size)*100),added:pb.artists.filter(x=>!aa.has(norm(x.name))).map(x=>x.name),removed:pa.artists.filter(x=>!bb.has(norm(x.name))).map(x=>x.name)};
}
export function demoSnapshot(variant=0):MusicSnapshot{
 const track=(id:string,artist:string,patch:Partial<MusicTrack>={}):MusicTrack=>({id,title:'Pista de prueba '+id.replace('demo-','').toUpperCase(),artists:[artist],url:null,explicit:false,durationMs:210000,genres:['electrónica'],language:'instrumental',...patch});
 return {id:crypto.randomUUID(),version:1,source:'synthetic',capturedAt:new Date().toISOString(),window:'short_term',top:[track('demo-a','Artista de prueba 1'),track('demo-b','Artista de prueba 2'),track('demo-c',variant?'Artista de prueba 4':'Artista de prueba 3')],recent:[track('demo-a','Artista de prueba 1')],candidates:[track('demo-a','Artista de prueba 1'),track('demo-d','Artista de prueba 1'),track('demo-e','Artista de prueba 4'),track('demo-f','Artista de prueba 5'),track('demo-g','Artista de prueba 6',{explicit:true}),track('demo-h','Artista de prueba 7',{durationMs:600000}),track('demo-i','Artista de prueba 8',{explicit:null}),track('demo-j','Artista de prueba 9',{genres:[],language:null})]};
}
export function runReferenceSuite(){
 const s=demoSnapshot(),criteria={...defaultCriteria,count:20};const results:{name:string,passed:boolean,detail:string}[]=[];
 const test=(name:string,check:()=>boolean,detail:string)=>{let passed=false;try{passed=check();}catch{}results.push({name,passed,detail});};
 test('Restricción de contenido explícito',()=>recommend(s,criteria).selected.every(r=>r.track.explicit===false),'Excluye valores true y desconocidos cuando no se permite contenido explícito.');
 test('Duración máxima',()=>recommend(s,{...criteria,maxMinutes:4}).selected.every(r=>(r.track.durationMs??Infinity)<=240000),'No selecciona duración excesiva ni desconocida.');
 test('Exclusión de artistas',()=>!recommend(s,{...criteria,excludedArtists:['ARTISTA DE PRUEBA 1']}).selected.some(r=>r.track.artists.includes('Artista de prueba 1')),'Las exclusiones ignoran mayúsculas y se aplican antes del ranking.');
 test('No repetir pistas de la muestra',()=>recommend(s,{...criteria,onlyUnheard:true}).selected.every(r=>!musicProfile(s).knownIds.has(r.track.id)),'La novedad se limita a la muestra disponible; no al historial completo.');
 test('Diversidad por artista',()=>{const counts:Record<string,number>={};for(const r of recommend(s,{...criteria,maxPerArtist:1}).selected)for(const a of r.track.artists)counts[a]=(counts[a]??0)+1;return Object.values(counts).every(n=>n<=1);},'Cuenta también artistas compartidos en colaboraciones.');
 test('Datos insuficientes: abstención',()=>recommend(s,{...criteria,languages:['fr']}).selected.length===0,'No inventa el idioma ni relaja una restricción para rellenar resultados.');
 test('Deduplicación por ID',()=>{const copy={...s,candidates:[...s.candidates,...s.candidates]};const rows=recommend(copy,criteria).selected;return new Set(rows.map(r=>r.track.id)).size===rows.length;},'Dos ocurrencias de la misma pista producen como máximo una recomendación.');
 test('Déficit explícito',()=>recommend(s,{...criteria,genres:['género ausente']}).shortfall===20,'Explica cuántas recomendaciones faltan sin inventarlas.');
 test('Feedback negativo',()=>!recommend(s,criteria,{'demo-e':'dislike'}).selected.some(r=>r.track.id==='demo-e'),'Una valoración negativa excluye la pista de próximas propuestas del laboratorio.');
 test('No modifica Spotify',()=>!Object.keys(recommend(s,criteria)).some(k=>/playlist|playback|token/.test(k)),'El motor puro no ejecuta red, reproducción ni escrituras externas.');
 return results;
}
