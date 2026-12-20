import { strict as assert } from 'node:assert';
import { createRequire } from 'node:module';
import { mkdir,readFile,writeFile } from 'node:fs/promises';
const require=createRequire(import.meta.url),ts=require('typescript');
const dir=new URL('../.sites-runtime/music-check/',import.meta.url);await mkdir(dir,{recursive:true});
for(const name of ['spotify-types','spotify-engine','model','spotify-guide']){
 let source=await readFile('app/'+name+'.ts','utf8');for(const dependency of ['spotify-types','spotify-engine','model'])source=source.replaceAll("'./"+dependency+"'","'./"+dependency+".mjs'");
 await writeFile(new URL(name+'.mjs',dir),ts.transpileModule(source,{compilerOptions:{module:ts.ModuleKind.ESNext,target:ts.ScriptTarget.ES2022}}).outputText);
}
const {defaultCriteria,snapshotSchema,emptySpotifyProject}=await import(new URL('spotify-types.mjs',dir));
const {demoSnapshot,recommend,runReferenceSuite,compareProfiles,musicProfile}=await import(new URL('spotify-engine.mjs',dir));
const {musicStages,stageExercise,agentBrief}=await import(new URL('spotify-guide.mjs',dir));
const {stateSchema}=await import(new URL('model.mjs',dir));
const demo=demoSnapshot(),out=recommend(demo,defaultCriteria);assert.equal(out.selected.length,5);assert.equal(out.shortfall,0);assert.equal(out.contextApplied,false);assert.equal(musicProfile(demo).tracks,3);assert.ok(out.selected.every(r=>r.track.explicit===false));
const suite=runReferenceSuite();assert.equal(suite.length,10);assert.ok(suite.every(t=>t.passed),JSON.stringify(suite.filter(t=>!t.passed)));
assert.equal(recommend(demo,{...defaultCriteria,languages:['fr']}).selected.length,0);
assert.equal(snapshotSchema.safeParse({...demo,access_token:'must-not-be-stored'}).success,false);
assert.equal(snapshotSchema.safeParse({...demo,candidates:[{...demo.candidates[0],url:'javascript:alert(1)'}]}).success,false);
assert.equal(snapshotSchema.safeParse({...demo,candidates:[{...demo.candidates[0],url:'https://evil.example/track/'+demo.candidates[0].id}]}).success,false);
assert.equal(snapshotSchema.safeParse({...demo,capturedAt:'2999-01-01T00:00:00.000Z'}).success,false);
assert.equal(compareProfiles(demo,{...demoSnapshot(1),window:'medium_term'}).comparable,false);
assert.equal(compareProfiles({...demo,window:'unspecified'},{...demoSnapshot(1),window:'unspecified'}).comparable,false);
const change=compareProfiles(demo,demoSnapshot(1));assert.equal(change.comparable,true);assert.equal(change.change,50);assert.deepEqual(change.added,['Artista de prueba 4']);assert.deepEqual(change.removed,['Artista de prueba 3']);
const p=emptySpotifyProject();p.snapshots.push(demo);p.lastSuite={at:new Date().toISOString(),engine:'baseline-1',results:suite};
const legacy={exercises:[]};assert.deepEqual(stateSchema.parse(legacy),legacy);assert.ok(stateSchema.safeParse({...legacy,spotifyProject:p}).success);assert.equal(musicStages.length,6);
const exercises=musicStages.map(s=>stageExercise(s,defaultCriteria));assert.equal(new Set(exercises.map(e=>e.projectStage)).size,6);assert.ok(exercises.every(e=>stateSchema.safeParse({exercises:[e],spotifyProject:p}).success));assert.ok(exercises.every(e=>e.iterations[0].tests.every(t=>t.status==='pending')));assert.ok(agentBrief(defaultCriteria).includes('No crees playlists'));
console.log('Spotify checks passed: 10 reference cases, strict imports, unknown metadata, independent legacy data, six guided exercises, explainable ranking and compatible snapshot comparison.');
