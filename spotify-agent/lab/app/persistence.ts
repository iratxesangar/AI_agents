import { type LabState } from './model';

export function createSaveQueue<T>({dirty,read,write,acknowledge,start,finish,failed}:{dirty:()=>boolean,read:()=>{state:T,revision:number,sequence:number},write:(state:T,revision:number)=>Promise<number>,acknowledge:(sequence:number,revision:number)=>void,start:()=>void,finish:()=>void,failed:(error:Error)=>void}) {
 let pending:Promise<boolean>|null=null;
 return function save():Promise<boolean>{
  if(pending)return pending;
  if(!dirty())return Promise.resolve(true);
  pending=(async()=>{start();try{while(dirty()){const snapshot=read();const revision=await write(snapshot.state,snapshot.revision);acknowledge(snapshot.sequence,revision);}return true;}catch(error){failed(error instanceof Error?error:new Error('No se pudo guardar.'));return false;}finally{finish();}})();
  const current=pending;
  void current.finally(()=>{if(pending===current)pending=null;});
  return current;
 };
}

export async function writeLab(state:LabState,revision:number):Promise<number>{
 const body=JSON.stringify({state,revision});
 for(let attempt=0;attempt<2;attempt++){
  let response:Response;
  try{response=await fetch('/api/lab',{method:'PUT',headers:{'Content-Type':'application/json'},body,signal:AbortSignal.timeout(20000)});}catch(error){if(attempt===0)continue;throw new Error('No se pudo confirmar el guardado. Tus cambios siguen en esta pestaña; reintenta o exporta una copia antes de salir.');}
  const text=await response.text();
  let data:{revision:number,error?:string};try{data=JSON.parse(text);}catch{throw new Error('La sesión o la conexión han cambiado. Exporta tus cambios antes de iniciar sesión de nuevo.');}
  if(response.ok)return data.revision;
  if(response.status===409){
   // A committed request can lose its response. Recognize its exact state before reporting a conflict.
   const latest=await fetch('/api/lab',{cache:'no-store'});
   if(latest.ok){const current=await latest.json() as {state:LabState,revision:number};if(JSON.stringify(current.state)===JSON.stringify(state))return current.revision;}
  }
  throw new Error(data.error||'No se pudo guardar. Tus cambios siguen en esta pestaña.');
 }
 throw new Error('No se pudo confirmar el guardado.');
}
