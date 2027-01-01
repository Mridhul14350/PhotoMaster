import { test } from 'node:test';
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { mkdtemp,mkdir,writeFile,readFile,rm,symlink,link,stat } from 'node:fs/promises';
import { randomBytes } from 'node:crypto';
import path from 'node:path';
import { tmpdir } from 'node:os';
import sharp from 'sharp';
import { PDFDocument } from 'pdf-lib';
import { layoutSheet,getPreset } from '../../src/core/index.js';
import { Client } from '@modelcontextprotocol/sdk/client/index.js';
import { StdioClientTransport } from '@modelcontextprotocol/sdk/client/stdio.js';
const tsx=path.resolve('node_modules/tsx/dist/cli.mjs');
const cliEntry=path.resolve('tools/node-tools/src/cli.ts');
const mcpEntry=path.resolve('tools/node-tools/src/mcp.ts');
const cli=(args:string[])=>{const windows=process.platform==='win32';const result=spawnSync(windows?process.execPath:path.resolve('scripts/photomaster'),windows?[tsx,cliEntry,...args,'--json']:[...args,'--json'],{encoding:'utf8'});if(result.error)throw result.error;return {exit:result.status,data:JSON.parse(result.stdout),stderr:result.stderr};};
const mcpTransport=(cwd:string)=>{const windows=process.platform==='win32';return new StdioClientTransport({command:windows?process.execPath:path.resolve('scripts/photomaster-mcp'),args:windows?[tsx,mcpEntry]:[],cwd,stderr:'pipe'});};
test('CLI actual process: presets, inspect, crop, project handoff, single/sheet, stable failures',async()=>{const dir=await mkdtemp(path.join(tmpdir(),'photomaster-cli-'));try{const input=path.join(dir,'portrait.jpg');await writeFile(input,await sharp({create:{width:1200,height:1600,channels:3,background:'#8099bb'}}).jpeg().toBuffer());let result=cli(['presets']);assert.equal(result.exit,0);assert.equal(result.data.result.presets.length,5);result=cli(['inspect','--input',input]);assert.equal(result.data.result.width,1200);result=cli(['crop','--input',input,'--preset','35x45']);assert(result.data.result.crop.width>0);const project=path.join(dir,'handoff.json');result=cli(['project','--input',input,'--preset','35x45','--embed','--output',project]);assert.equal(result.exit,0);assert(JSON.parse(await readFile(project,'utf8')).source.dataUrl.startsWith('data:image/jpeg;base64,'));assert(!JSON.stringify(result.data).includes('base64,'));const output=path.join(dir,'out.jpg');result=cli(['render','--project',project,'--output',output]);assert.equal(result.exit,0);assert.equal((await sharp(await readFile(output)).metadata()).width,413);result=cli(['render','--project',project,'--output',output]);assert.equal(result.exit,4);assert.equal(result.data.error.code,'OUTPUT_EXISTS');result=cli(['sheet','--input',input,'--preset','2x2','--format','pdf','--output',path.join(dir,'sheet.pdf')]);assert.equal(result.exit,0);assert.equal(result.data.result.count,6);result=cli(['render','--input',input,'--output',input,'--overwrite']);assert.equal(result.exit,4);assert.equal(result.data.error.code,'SOURCE_OVERWRITE');result=cli(['inspect','--input',path.join(dir,'missing.jpg')]);assert.equal(result.exit,3);await writeFile(path.join(dir,'bad.json'),'{}');result=cli(['render','--project',path.join(dir,'bad.json'),'--output',path.join(dir,'bad.jpg')]);assert.equal(result.exit,2);assert.equal(result.data.error.code,'PROJECT_VERSION');}finally{await rm(dir,{recursive:true,force:true});}});
test('MCP real stdio exposes schemas, renders and hands off without network',async()=>{const dir=await mkdtemp(path.join(tmpdir(),'photomaster-mcp-'));const transport=mcpTransport(dir);const client=new Client({name:'photomaster-test',version:'1.0.0'});try{const input=path.join(dir,'portrait.png');await writeFile(input,await sharp({create:{width:1200,height:1600,channels:3,background:'#aabbcc'}}).png().toBuffer());await client.connect(transport);const list=await client.listTools();assert.equal(list.tools.length,8);for(const tool of list.tools){assert(tool.inputSchema);assert(tool.outputSchema);}const call=async(name:string,args:Record<string,unknown>)=>{const result=await client.callTool({name,arguments:args});return {isError:result.isError,...JSON.parse((result.content as {text:string}[])[0]!.text)};};let out=await call('photomaster_presets',{});assert.equal(out.result.presets.length,5);out=await call('photomaster_inspect',{input});assert.equal(out.result.width,1200);out=await call('photomaster_crop',{input,presetId:'2x2'});assert.equal(out.result.crop.height,1200);out=await call('photomaster_layout',{presetId:'35x45',paperId:'4x6'});assert.equal(out.result.placements.length,8);assert.equal(out.result.orientation,'landscape');assert.equal(out.result.style,'edge-to-edge');out=await call('photomaster_render',{input,presetId:'2x2',output:path.join(dir,'single.png'),format:'png'});assert.equal(out.ok,true);out=await call('photomaster_sheet',{input,presetId:'35x45',paperId:'4x6',output:path.join(dir,'sheet.pdf'),format:'pdf'});assert.equal(out.result.count,8);out=await call('photomaster_project',{input,presetId:'35x45',output:path.join(dir,'project.json')});assert.equal(out.ok,true);out=await call('photomaster_inspect',{input:path.join(dir,'missing.png')});assert.equal(out.isError,true);assert.equal(out.ok,false);out=await call('photomaster_render',{input,presetId:'2x2',output:input,overwrite:true});assert.equal(out.ok,false);}finally{await client.close();await rm(dir,{recursive:true,force:true});}});

const plain=(format:'jpeg'|'png'='jpeg')=>sharp({create:{width:1200,height:1600,channels:3,background:'#8099bb'}})[format]().toBuffer();
const withDir=async(fn:(dir:string)=>Promise<void>)=>{const dir=await mkdtemp(path.join(tmpdir(),'photomaster-iface-'));try{await fn(dir);}finally{await rm(dir,{recursive:true,force:true});}};
const exists=(file:string)=>stat(file).then(()=>true,()=>false);
/** Minimal HEIC-like file: a correct ftyp box, a meta box holding two ispe boxes (thumbnail + primary), then filler. It cannot be decoded. */
function fakeHeic(width:number,height:number,brand='heic',filler=60000){
  const box=(type:string,payload:Buffer)=>{const b=Buffer.alloc(8+payload.length);b.writeUInt32BE(b.length,0);b.write(type,4,'latin1');payload.copy(b,8);return b;};
  const ispe=(w:number,h:number)=>{const payload=Buffer.alloc(12);payload.writeUInt32BE(w,4);payload.writeUInt32BE(h,8);return box('ispe',payload);};
  const ftyp=box('ftyp',Buffer.concat([Buffer.from(brand),Buffer.alloc(4),Buffer.from('mif1'),Buffer.from(brand)]));
  const meta=box('meta',Buffer.concat([Buffer.alloc(4),ispe(64,48),ispe(width,height)]));
  return Buffer.concat([ftyp,meta,box('mdat',randomBytes(filler))]);
}
test('CLI output format follows the extension; a --format that disagrees fails and writes nothing',async()=>withDir(async(dir)=>{
  const input=path.join(dir,'p.jpg');await writeFile(input,await plain());
  let r=cli(['render','--input',input,'--preset','35x45','--output',path.join(dir,'a.png')]);
  assert.equal(r.exit,0);assert.equal((await sharp(path.join(dir,'a.png')).metadata()).format,'png');
  r=cli(['render','--input',input,'--preset','35x45','--output',path.join(dir,'b.pdf')]);
  assert.equal(r.exit,0);assert.equal((await readFile(path.join(dir,'b.pdf'))).subarray(0,4).toString(),'%PDF');
  r=cli(['render','--input',input,'--preset','35x45','--output',path.join(dir,'c.JPEG')]);
  assert.equal((await sharp(path.join(dir,'c.JPEG')).metadata()).format,'jpeg');
  r=cli(['render','--input',input,'--preset','35x45','--format','jpeg','--output',path.join(dir,'d.png')]);
  assert.equal(r.exit,2);assert.equal(r.data.error.code,'FORMAT_EXTENSION_MISMATCH');assert.equal(await exists(path.join(dir,'d.png')),false);
  r=cli(['render','--input',input,'--preset','35x45','--output',path.join(dir,'e.webp')]);
  assert.equal(r.exit,2);assert.equal(r.data.error.code,'FORMAT_EXTENSION_MISMATCH');
  r=cli(['render','--input',input,'--preset','35x45','--format','png','--output',path.join(dir,'f.png')]);
  assert.equal(r.exit,0);
  r=cli(['sheet','--input',input,'--preset','35x45','--format','pdf','--output',path.join(dir,'g.png')]);
  assert.equal(r.data.error.code,'FORMAT_EXTENSION_MISMATCH');
}));
test('overwrite guard protects --project, symlinks and hardlinks to it; the project file is untouched',async()=>withDir(async(dir)=>{
  const input=path.join(dir,'p.jpg');await writeFile(input,await plain());
  const projectDir=path.join(dir,'project');await mkdir(projectDir);
  const project=path.join(projectDir,'p.photomaster.json');
  assert.equal(cli(['project','--input',input,'--preset','35x45','--embed','--output',project]).exit,0);
  const before=await readFile(project);
  const symlinkDir=path.join(dir,'sym-dir');await symlink(projectDir,symlinkDir,process.platform==='win32'?'junction':'dir');
  const symlinkTarget=path.join(symlinkDir,path.basename(project));
  await link(project,path.join(dir,'hard.json'));
  for(const target of [project,symlinkTarget,path.join(dir,'hard.json')])
    for(const extra of [[],['--overwrite']]){
      const r=cli(['render','--project',project,'--output',target,'--format','png',...extra]);
      assert.equal(r.exit,4,`${target} ${extra}`);assert.equal(r.data.error.code,'SOURCE_OVERWRITE');
    }
  assert.deepEqual(await readFile(project),before);
  const r=cli(['project','--input',input,'--preset','35x45','--output',input,'--overwrite']);
  assert.equal(r.data.error.code,'SOURCE_OVERWRITE');
}));
test('exit codes: INVALID_OUTPUT_KIND is not an output error; missing project and preset conflicts are typed',async()=>withDir(async(dir)=>{
  const input=path.join(dir,'p.jpg');await writeFile(input,await plain());
  const project=path.join(dir,  'p.photomaster.json');
  cli(['project','--input',input,'--preset','35x45','--embed','--output',project]);
  const value=JSON.parse(await readFile(project,'utf8'));
  await writeFile(path.join(dir,'kind.json'),JSON.stringify({...value,outputKind:'poster'}));
  let r=cli(['render','--project',path.join(dir,'kind.json'),'--output',path.join(dir,'k.jpg')]);
  assert.equal(r.data.error.code,'INVALID_OUTPUT_KIND');assert.equal(r.exit,2);
  r=cli(['render','--project',path.join(dir,'missing.json'),'--output',path.join(dir,'m.jpg')]);
  assert.equal(r.exit,3);assert.equal(r.data.error.code,'PROJECT_NOT_FOUND');assert.doesNotMatch(r.data.error.message,new RegExp(dir.replace(/[.*+?^${}()|[\]\\]/g,'\\$&')));
  await writeFile(path.join(dir,'junk.json'),'not json');
  r=cli(['render','--project',path.join(dir,'junk.json'),'--output',path.join(dir,'j.jpg')]);
  assert.equal(r.exit,2);assert.equal(r.data.error.code,'INVALID_PROJECT');
  r=cli(['render','--project',project,'--preset','2x2','--output',path.join(dir,'c.jpg')]);
  assert.equal(r.exit,2);assert.equal(r.data.error.code,'PRESET_PROJECT_CONFLICT');assert.equal(await exists(path.join(dir,'c.jpg')),false);
  r=cli(['render','--project',project,'--preset','35x45','--output',path.join(dir,'same.jpg')]);
  assert.equal(r.exit,0);
  r=cli(['render','--input',input,'--output',path.join(dir,'x'),'--bogus']);
  assert.equal(r.exit,2);assert.equal(r.data.error.code,'INVALID_ARGUMENT');
  r=cli(['render','--input',input,'--preset','35x45','--crop','{oops','--output',path.join(dir,'x.jpg')]);
  assert.equal(r.exit,2);assert.equal(r.data.error.code,'INVALID_JSON');
  for(const bad of ['null','[]','5','"x"','{}','{"centerX":1}']){
    r=cli(['crop','--input',input,'--preset','35x45','--landmarks',bad]);
    assert.equal(r.exit,2,bad);assert.equal(r.data.error.code,'INVALID_JSON',bad);
  }
  r=cli(['render','--input',input,'--preset','35x45','--crop','null','--output',path.join(dir,'null.jpg')]);
  assert.equal(r.exit,2);assert.equal(r.data.error.code,'INVALID_JSON');assert.equal(await exists(path.join(dir,'null.jpg')),false);
  r=cli(['render','--input',input,'--preset','35x45','--output',path.join(dir,'nodir','x.jpg')]);
  assert.equal(r.exit,4);assert.equal(r.data.error.code,'OUTPUT_DIRECTORY');
}));
test('CLI background replacement on 35x45 embeds XMP, leaves warnings empty, and stamps PDF metadata',async()=>withDir(async(dir)=>{
  const input=path.join(dir,'p.jpg');await writeFile(input,await plain());
  const project=path.join(dir,'bg.photomaster.json');
  cli(['project','--input',input,'--preset','35x45','--embed','--output',project]);
  const value=JSON.parse(await readFile(project,'utf8'));
  const mask=(await sharp({create:{width:1200,height:1600,channels:4,background:{r:255,g:255,b:255,alpha:0}}}).png().toBuffer()).toString('base64');
  value.background={enabled:true,color:'#00ff00',tolerance:24,maskDataUrl:'data:image/png;base64,'+mask};
  await writeFile(project,JSON.stringify(value));
  let r=cli(['render','--project',project,'--output',path.join(dir,'bg.jpg')]);
  assert.equal(r.exit,0,JSON.stringify(r.data));assert.equal(r.data.result.backgroundReplaced,true);assert.deepEqual(r.data.result.warnings,[]);
  const meta=await sharp(path.join(dir,'bg.jpg')).metadata();
  assert(meta.xmp?.toString().includes('Background replaced with PhotoMaster'));
  {const px=[...(await sharp(path.join(dir,'bg.jpg')).removeAlpha().raw().toBuffer()).subarray(0,3)];assert(px[1]!>240&&px[0]!<20&&px[2]!<20,`expected green, got ${px}`);}
  r=cli(['sheet','--project',project,'--output',path.join(dir,'bg-sheet.pdf')]);
  assert.equal(r.exit,0);
  const pdf=await PDFDocument.load(await readFile(path.join(dir,'bg-sheet.pdf')),{updateMetadata:false});
  assert(pdf.getSubject()?.includes('an independent open-source project, not affiliated with or endorsed by any government'));
  assert(pdf.getKeywords()?.includes('Background replaced with PhotoMaster'));
  value.background.enabled=false;await writeFile(project,JSON.stringify(value));
  r=cli(['render','--project',project,'--output',path.join(dir,'plain.png')]);
  assert.equal(r.data.result.backgroundReplaced,false);assert.deepEqual(r.data.result.warnings,[]);assert.equal((await sharp(path.join(dir,'plain.png')).metadata()).xmp,undefined);
}));
test('MCP: sheet respects the project paper and dpi, relative paths are rejected, typed errors are surfaced',async()=>{
  const dir=await mkdtemp(path.join(tmpdir(),  'photomaster-mcp2-'));
    const transport=mcpTransport(dir);
    const client=new Client({name:'photomaster-test',version:'1.0.0'});
  try{
    const input=path.join(dir,'p.jpg');await writeFile(input,await plain());
    const project=path.join(dir,'a4.photomaster.json');
    assert.equal(cli(['project','--input',input,'--preset','35x45','--embed','--output',project]).exit,0);
    const value=JSON.parse(await readFile(project,'utf8'));value.paperId='a4';value.dpi=200;value.format='pdf';await writeFile(project,JSON.stringify(value));
    await client.connect(transport);
    const list=await client.listTools();
    for(const name of ['photomaster_render','photomaster_sheet','photomaster_inspect','photomaster_crop','photomaster_project'])
      assert.match(JSON.stringify(list.tools.find(t=>t.name===name)),/absolute/i);
    const sheetSchema=list.tools.find(t=>t.name==='photomaster_sheet')!.inputSchema as {properties:Record<string,{default?:unknown}>;required?:string[]};
    for(const key of ['paperId','overwrite','dpi','format']) assert.equal(sheetSchema.properties[key]?.default,undefined,key);
    const call=async(name:string,args:Record<string,unknown>)=>{const result=await client.callTool({name,arguments:args});return {isError:result.isError,...JSON.parse((result.content as {text:string}[])[0]!.text)};};
    let out=await call('photomaster_sheet',{projectPath:project,output:path.join(dir,'from-project.pdf')});
    assert.equal(out.ok,true,JSON.stringify(out));
    let pdf=await PDFDocument.load(await readFile(path.join(dir,'from-project.pdf')),{updateMetadata:false});
    assert(Math.abs(pdf.getPage(0).getWidth()-210*72/25.4)<1e-6);assert.equal(out.result.widthMm,210);
    assert(pdf.getSubject()?.includes('not affiliated with or endorsed by any government'));
    out=await call('photomaster_sheet',{projectPath:project,paperId:'letter',output:path.join(dir,'letter.pdf')});
    pdf=await PDFDocument.load(await readFile(path.join(dir,'letter.pdf')),{updateMetadata:false});
    assert(Math.abs(pdf.getPage(0).getWidth()-layoutSheet(getPreset('35x45'),'letter',200).widthMm*72/25.4)<1e-6);
    out=await call('photomaster_sheet',{input,presetId:'35x45',output:path.join(dir,'default.pdf')});
    assert.equal(out.result.widthMm,152.4);assert.equal(out.result.layout.orientation,'landscape');
    out=await     call('photomaster_sheet',{projectPath:project,output:path.join(dir,'from-project.pdf')});
    assert.equal(out.error.code,'OUTPUT_EXISTS');
    out=await call('photomaster_sheet',{projectPath:project,output:project,overwrite:true});
    assert.equal(out.error.code,'SOURCE_OVERWRITE');
    out=await call('photomaster_render',{input,presetId:'35x45',output:path.join(dir,'x.png'),format:'jpeg'});
    assert.equal(out.error.code,'FORMAT_EXTENSION_MISMATCH');
    out=await call('photomaster_render',{input,presetId:'35x45',output:path.join(dir,'inferred.png')});
    assert.equal(out.ok,true);assert.equal((await sharp(path.join(dir,'inferred.png')).metadata()).format,'png');
    out=await call('photomaster_render',{projectPath:project,presetId:'2x2',output:path.join(dir,'conflict.jpg')});
    assert.equal(out.error.code,'PRESET_PROJECT_CONFLICT');
    out=await call('photomaster_render',{projectPath:path.join(dir,'missing.json'),output:path.join(dir,'m.jpg')});
    assert.equal(out.error.code,'PROJECT_NOT_FOUND');
    for(const [name,args] of [
      ['photomaster_inspect',{input:'p.jpg'}],
      ['photomaster_crop',{input:'p.jpg',presetId:'2x2'}],
      ['photomaster_render',{input:'p.jpg',presetId:'2x2',output:path.join(dir,'rel.jpg')}],
      ['photomaster_render',{input,presetId:'2x2',output:'rel.jpg'}],
      ['photomaster_render',{projectPath:'a4.photomaster.json',output:path.join(dir,'rel.jpg')}],
      ['photomaster_sheet',{input,presetId:'2x2',output:'rel.pdf'}],
      ['photomaster_project',{input,presetId:'2x2',output:'rel.json'}],
      ['photomaster_project',{input:'p.jpg',presetId:'2x2',output:path.join(dir,'rel.json')}],
    ] as [string,Record<string,unknown>][]){
      out=await call(name,args);
      assert.equal(out.isError,true,name);assert.equal(out.error.code,'PATH_NOT_ABSOLUTE',name);
    }
    assert.equal(await exists(path.join(dir,'rel.jpg')),false);assert.equal(await exists(path.join(dir,'rel.pdf')),false);
  }finally{await client.close();await rm(dir,{recursive:true,force:true});}
});

test('HEIC is refused by every print preset: project, crop and render, CLI and MCP',async()=>withDir(async(dir)=>{
  const file=path.join(dir,'p.heic');await writeFile(file,fakeHeic(3024,4032));
  for(const preset of ['2x2','35x45']){
    const out=path.join(dir,`${preset}.json`);
    let r=cli(['project','--input',file,'--preset',preset,'--embed','--output',out]);
    assert.equal(r.exit,3,preset);assert.equal(r.data.error.code,'UNSUPPORTED_IMAGE');assert.match(r.data.error.message,/JPEG/);assert.equal(await exists(out),false);
    r=cli(['crop','--input',file,'--preset',preset]);assert.equal(r.data.error.code,'UNSUPPORTED_IMAGE');
  }
  let r=cli(['project','--input',file,'--output',path.join(dir,'default.json')]);
  assert.equal(r.data.error.code,'UNSUPPORTED_IMAGE');assert.equal(await exists(path.join(dir,'default.json')),false);
    const transport=mcpTransport(dir);
    const client=new Client({name:'photomaster-test',version:'1.0.0'});
  try{
    await client.connect(transport);
    const call=async(name:string,args:Record<string,unknown>)=>{const result=await client.callTool({name,arguments:args});return {isError:result.isError,...JSON.parse((result.content as {text:string}[])[0]!.text)};};
    let out=await call('photomaster_project',{input:file,presetId:'2x2',output:path.join(dir,'mcp.json')});
    assert.equal(out.isError,true);assert.equal(out.error.code,'UNSUPPORTED_IMAGE');assert.equal(await exists(path.join(dir,'mcp.json')),false);
  }finally{await client.close();}
}));
test('CLI render reports checks and warnings for saved landmarks without blocking',async()=>withDir(async(dir)=>{
  const input=path.join(dir,'p.jpg');await writeFile(input,await plain());
  const project=path.join(dir,'lm.photomaster.json');
  assert.equal(cli(['project','--input',input,'--preset','2x2','--embed','--output',project]).exit,0);
  const value=JSON.parse(await readFile(project,'utf8'));
  value.crop={x:0,y:0,width:1200,height:1200};value.landmarks={centerX:600,crownY:100,chinY:900,eyesY:300};
  await writeFile(project,JSON.stringify(value));
  let r=cli(['render','--project',project,'--output',path.join(dir,'lm.jpg')]);
  assert.equal(r.exit,0,JSON.stringify(r.data));
  assert.equal(r.data.result.checks.find((c:{id:string})=>c.id==='eyes').status,'fail');
  assert.equal(r.data.result.warnings.length,1);
  r=cli(['sheet','--project',project,'--output',path.join(dir,'lm-sheet.pdf')]);
  assert.equal(r.exit,0);assert(Array.isArray(r.data.result.checks));
}));

const noisyJpeg=(width=2000,height=2000)=>sharp({create:{width,height,channels:3,background:'#808080',noise:{type:'gaussian',mean:128,sigma:50}}}).jpeg({quality:92}).toBuffer();
test('CLI: --layout and --orientation on layout and sheet, invalid values are INVALID_ARGUMENT-style failures',async()=>{
  const dir=await mkdtemp(path.join(tmpdir(),'photomaster-cli-layout-'));
  try{
    const input=path.join(dir,'p.jpg');await writeFile(input,await sharp({create:{width:1200,height:1600,channels:3,background:'#8099bb'}}).jpeg().toBuffer());
    let r=cli(['layout','--preset','35x45','--paper','4x6']);assert.equal(r.data.result.placements.length,8);assert.equal(r.data.result.orientation,'landscape');
    r=cli(['layout','--preset','35x45','--paper','4x6','--layout','cut-marks']);assert.equal(r.data.result.placements.length,6);assert.equal(r.data.result.style,'cut-marks');
    r=cli(['layout','--preset','35x45','--paper','4x6','--orientation','portrait']);assert.equal(r.data.result.placements.length,6);assert.equal(r.data.result.orientation,'portrait');
    r=cli(['layout','--preset','35x45','--paper','letter']);assert.equal(r.data.result.placements.length,28);assert.equal(r.data.result.style,'cut-marks');
    r=cli(['layout','--preset','35x45','--paper','letter','--layout','edge-to-edge']);assert.equal(r.data.result.placements.length,36);
    r=cli(['layout','--preset','35x45','--layout','fancy']);assert.equal(r.exit,2);assert.equal(r.data.error.code,'INVALID_SHEET_STYLE');
    r=cli(['layout','--preset','35x45','--orientation','sideways']);assert.equal(r.exit,2);assert.equal(r.data.error.code,'INVALID_SHEET_ORIENTATION');
    // The PDF page follows the resolved orientation.
    r=cli(['sheet','--input',input,'--preset','35x45','--paper','4x6','--output',path.join(dir,'e.pdf')]);assert.equal(r.exit,0,JSON.stringify(r.data));assert.equal(r.data.result.count,8);assert.equal(r.data.result.layout.orientation,'landscape');
    let pdf=await PDFDocument.load(await readFile(path.join(dir,'e.pdf')),{updateMetadata:false});assert(Math.abs(pdf.getPage(0).getWidth()-152.4*72/25.4)<1e-6);assert(Math.abs(pdf.getPage(0).getHeight()-101.6*72/25.4)<1e-6);
    r=cli(['sheet','--input',input,'--preset','35x45','--paper','4x6','--layout','cut-marks','--orientation','portrait','--output',path.join(dir,'c.pdf')]);assert.equal(r.data.result.count,6);
    pdf=await PDFDocument.load(await readFile(path.join(dir,'c.pdf')),{updateMetadata:false});assert(Math.abs(pdf.getPage(0).getWidth()-101.6*72/25.4)<1e-6);
    // Raster sheet: pixels follow the oriented layout.
    r=cli(['sheet','--input',input,'--preset','35x45','--paper','4x6','--output',path.join(dir,'e.png')]);assert.equal(r.exit,0);const meta=await sharp(path.join(dir,'e.png')).metadata();assert.equal(meta.width,1800);assert.equal(meta.height,1200);
    r=cli(['sheet','--input',input,'--preset','35x45','--layout','bogus','--output',path.join(dir,'z.pdf')]);assert.equal(r.exit,2);
  }finally{await rm(dir,{recursive:true,force:true});}
});
test('CLI digital: DV lottery 600x600 under 240 KB, SSC-like 20-50 KB, padding, unreachable, no upscaling',async()=>{
  const dir=await mkdtemp(path.join(tmpdir(),'photomaster-cli-digital-'));
  try{
    const input=path.join(dir,'p.jpg');await writeFile(input,await noisyJpeg());
    let r=cli(['digital','--input',input,'--preset','2x2','--width','600','--height','600','--max-kb','240','--kb-bytes','1000','--output',path.join(dir,'dv.jpg')]);
    assert.equal(r.exit,0,JSON.stringify(r.data));
    const dv=await readFile(path.join(dir,'dv.jpg'));const m=await sharp(dv).metadata();
    assert.equal(m.width,600);assert.equal(m.height,600);assert.equal(m.format,'jpeg');assert(dv.length<=240_000,String(dv.length));assert.equal(r.data.result.bytes,dv.length);assert.equal(r.data.result.padded,false);assert(r.data.result.quality>=0.3);
    assert(Array.isArray(r.data.result.checks)&&Array.isArray(r.data.result.warnings)&&Array.isArray(r.data.result.fileChecks));
    // A different shape from the preset: the crop is derived from the target, and measurements are skipped with a warning.
    r=cli(['digital','--input',input,'--preset','35x45','--width','200','--height','230','--min-kb','20','--max-kb','50','--output',path.join(dir,'ssc.jpg')]);
    assert.equal(r.exit,0,JSON.stringify(r.data));const ssc=await readFile(path.join(dir,'ssc.jpg'));const sm=await sharp(ssc).metadata();
    assert.equal(sm.width,200);assert.equal(sm.height,230);assert(ssc.length>=20*1024&&ssc.length<=50*1024,String(ssc.length));
    // Unreachable: a huge noisy target under a tiny cap.
    r=cli(['digital','--input',input,'--preset','2x2','--width','1200','--height','1200','--max-kb','20','--output',path.join(dir,'no.jpg')]);assert.equal(r.exit,2);assert.equal(r.data.error.code,'FILE_SIZE_UNREACHABLE');assert.match(r.data.error.message,/smaller pixel size/);
    // Never enlarges.
    r=cli(['digital','--input',input,'--preset','2x2','--width','2400','--height','2400','--max-kb','900','--output',path.join(dir,'up.jpg')]);assert.equal(r.exit,2);assert.equal(r.data.error.code,'LOW_RESOLUTION');
    r=cli(['digital','--input',input,'--preset','2x2','--width','600','--height','600','--max-kb','nope','--output',path.join(dir,'x.jpg')]);assert.equal(r.exit,2);assert.equal(r.data.error.code,'INVALID_DIGITAL_TARGET');
    r=cli(['digital','--input',input,'--preset','2x2','--width','600','--output',path.join(dir,'x.jpg')]);assert.equal(r.exit,2);assert.equal(r.data.error.code,'ARGUMENT_REQUIRED');
    r=cli(['digital','--input',input,'--preset','2x2','--width','600','--height','600','--max-kb','240','--output',path.join(dir,'x.png')]);assert.equal(r.exit,2);assert.equal(r.data.error.code,'FORMAT_EXTENSION_MISMATCH');
    r=cli(['digital','--input',input,'--preset','2x2','--width','600','--height','600','--max-kb','240','--output',path.join(dir,'dv.jpg')]);assert.equal(r.exit,4);assert.equal(r.data.error.code,'OUTPUT_EXISTS');
  }finally{await rm(dir,{recursive:true,force:true});}
});
test('MCP digital tool and sheet style/orientation parameters',async()=>{
  const dir=await mkdtemp(path.join(tmpdir(),  'photomaster-mcp-digital-'));
    const transport=mcpTransport(dir);
    const client=new Client({name:'photomaster-test',version:'1.0.0'});
  try{
    const input=path.join(dir,'p.jpg');await writeFile(input,await noisyJpeg());
    await client.connect(transport);
    const list=await client.listTools();
    const digital=list.tools.find(t=>t.name==='photomaster_digital')!;assert(digital);assert.match(JSON.stringify(digital),/absolute/i);
    const props=(digital.inputSchema as {properties:Record<string,{default?:unknown}>}).properties;for(const k of ['minKB','maxKB','kbBytes','crop','overwrite'])assert.equal(props[k]?.default,undefined,k);
    const sheetProps=(list.tools.find(t=>t.name==='photomaster_sheet')!.inputSchema as {properties:Record<string,{default?:unknown}>}).properties;for(const k of ['sheetStyle','sheetOrientation']){assert(sheetProps[k],k);assert.equal(sheetProps[k]!.default,undefined,k);}
    const call=async(name:string,args:Record<string,unknown>)=>{const result=await client.callTool({name,arguments:args});return {isError:result.isError,...JSON.parse((result.content as {text:string}[])[0]!.text)};};
    let out=await call('photomaster_digital',{input,presetId:'2x2',widthPx:600,heightPx:600,maxKB:240,kbBytes:1000,output:path.join(dir,'dv.jpg')});
    assert.equal(out.ok,true,JSON.stringify(out));assert(out.result.bytes<=240_000);assert.equal(out.result.width,600);assert.equal(typeof out.result.quality,'number');assert.equal(out.result.padded,false);
    const meta=await sharp(await readFile(path.join(dir,'dv.jpg'))).metadata();assert.equal(meta.width,600);assert.equal(meta.height,600);
    out=await call('photomaster_digital',{input,presetId:'2x2',widthPx:600,heightPx:600,output:'rel.jpg'});assert.equal(out.error.code,'PATH_NOT_ABSOLUTE');
    out=await call('photomaster_digital',{input,presetId:'2x2',widthPx:1200,heightPx:1200,maxKB:20,output:path.join(dir,'no.jpg')});assert.equal(out.error.code,'FILE_SIZE_UNREACHABLE');assert.equal(out.isError,true);
    out=await call('photomaster_sheet',{input,presetId:'35x45',paperId:'4x6',sheetStyle:'cut-marks',sheetOrientation:'portrait',output:path.join(dir,'s.pdf')});assert.equal(out.result.count,6);assert.equal(out.result.layout.style,'cut-marks');assert.equal(out.result.widthMm,101.6);
    out=await call('photomaster_layout',{presetId:'2x2',paperId:'4x6'});assert.equal(out.result.placements.length,6);
    out=await call('photomaster_layout',{presetId:'35x45',paperId:'letter',sheetStyle:'edge-to-edge'});assert.equal(out.result.placements.length,36);assert.equal(out.result.orientation,'portrait');
  }finally{await client.close();await rm(dir,{recursive:true,force:true});}
});
