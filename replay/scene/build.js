import { build } from 'esbuild';
import { execFileSync } from 'node:child_process';
import { readFile,writeFile } from 'node:fs/promises';
import { dirname,join,resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { validateScene } from './validate.js';

export async function buildConfiguredScene(path, spec, output, temporary, modelOverride) {
  const here=dirname(fileURLToPath(import.meta.url)), checkedPath=join(temporary,'trace.json');
  const source=modelOverride ?? resolve(dirname(path),spec.model);
  const trace=spec.motion.trace ?? 'contacts';
  if (!['contacts','full'].includes(trace)) throw Error('Unknown motion.trace: '+trace);
  const options=trace==='contacts' ? ['--contacts',spec.motion.query] : [];
  execFileSync('python3',[join(here,'../../engine/molish.py'),'check',source,'-o',checkedPath,...options],{stdio:'inherit'});
  const checked=JSON.parse(await readFile(checkedPath,'utf8'));
  validateScene(spec,checked);
  const bundle=await build({entryPoints:[join(here,'player.js')],format:'iife',bundle:true,write:false,
    metafile:true,minify:true,legalComments:'inline',absWorkingDir:dirname(here)});
  const inputs=Object.keys(bundle.metafile.inputs);
  if(inputs.some(name=>!(name.startsWith('scene/') || name.startsWith('node_modules/three/') ||
      ['motion.js','contacts.js','transfers.js'].includes(name))))throw Error('Undeclared runtime dependency: '+inputs);
  const shell=await readFile(join(here,'player.html'),'utf8'),license=await readFile(join(here,'../node_modules/three/LICENSE'),'utf8');
  const data=JSON.stringify({spec,checked}).replaceAll('<','\\u003c');
  await writeFile(output,shell.replace('<!-- DATA -->',()=>'<script id="scene-data" type="application/json">'+data+'</script>')
    .replace('<!-- PLAYER -->',()=>'<script>'+bundle.outputFiles[0].text.replace(/<\/script/gi,'<\\/script')+'</script>\n<!--'+license+'-->'));
  console.log('Configured scene built from '+source+' and '+path+'; '+inputs.length+' bundled modules.\n'+output);
}
