import { build } from 'esbuild';
import { buildConfiguredScene } from './scene/build.js';
import { execFileSync } from 'node:child_process';
import { mkdtemp, readFile, readdir, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { basename, dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const here = dirname(fileURLToPath(import.meta.url));
const sourceDir = join(here, '../examples/author');
const output = resolve(process.argv[2] ?? 'Molish-Author-Replay.html');
const args = process.argv.slice(3);
const overrideIndex = args.indexOf('--model');
let modelOverride;
if (overrideIndex !== -1) {
  const [, source] = args.splice(overrideIndex, 2);
  if (!source || args.length !== 1) throw Error('--model needs a source and one track scene');
  modelOverride = resolve(source);
}
const scenes = args.length ? args :
  (await readdir(sourceDir)).filter(name => name.endsWith('.scene.json')).sort().map(name => join(sourceDir, name));
const temporary = await mkdtemp(join(tmpdir(), 'molish-author-'));
try {
  const single = scenes.length === 1 ? JSON.parse(await readFile(scenes[0], 'utf8')) : null;
  if (single?.format === 'molish-track-scene/1') {
    await buildConfiguredScene(scenes[0], single, output, temporary, modelOverride);
  } else {
    if (modelOverride) throw Error('--model requires a track scene');
    await buildSchematics();
  }
} finally {
  await rm(temporary, {recursive: true, force: true});
}

async function buildSchematics() {
  const works = [];
  for (const path of scenes) {
    if (!path.endsWith('.scene.json')) throw Error('Expected a .scene.json file');
    const scene = JSON.parse(await readFile(path, 'utf8'));
    const source = path.slice(0, -'.scene.json'.length) + '.mol';
    const json = join(temporary, 'checked.json');
    execFileSync('python3', [join(here, '../engine/molish.py'), 'check', source, '-o', json], {stdio: 'inherit'});
    const checked = JSON.parse(await readFile(json, 'utf8'));
    function matchKeys(actual, expected, group) {
      if (JSON.stringify(Object.keys(actual).sort()) !== JSON.stringify(expected.sort()))
        throw Error(basename(path) + ': incomplete or unknown ' + group + ' binding');
    }
    const byKind = kind => Object.keys(checked.entities).filter(name => checked.entities[name] === kind);
    const depictedEntities = byKind('entity').filter(name => Object.hasOwn(scene.actors, name));
    matchKeys(scene.actors, [...byKind('actor'), ...depictedEntities], 'actor');
    matchKeys(scene.sites, byKind('site'), 'site');
    matchKeys(scene.queries, Object.keys(checked.queries), 'query');
    matchKeys(scene.captions, Object.keys(checked.rules), 'rule');
    for (const [actor, spec] of Object.entries(scene.actors)) {
      for (const slot of Object.keys(spec.stateLooks ?? {})) {
        if (checked.slots[slot] !== actor) throw Error('Unknown or mismatched state owner: ' + slot);
      }
      const [first] = Object.values(checked.queries);
      if (!spec.home && (!spec.lift || !first.frames[0].contacts[actor]))
        throw Error('A free actor needs a home, a lifting actor needs an initial anchor: ' + actor);
    }
    works.push({ scene, checked });
  }
  const bundled = await build({entryPoints: [join(here, 'player.js')], bundle: true, minify: true,
    format: 'iife', write: false, legalComments: 'inline'});
  const shell = await readFile(join(here, 'player.html'), 'utf8');
  const licenses = await readFile(join(here, 'node_modules/three/LICENSE'), 'utf8');
  const html = shell.replace('<!-- DATA -->', () => '<script type="application/json" id="models">' +
    JSON.stringify(works).replaceAll('<', '\\u003c') + '</script>')
    .replace('<!-- PLAYER -->', () => '<script>' + bundled.outputFiles[0].text.replace(/<\/script/gi, '<\\/script') +
      '</script>\n<!--\n' + licenses + '\n-->');
  await writeFile(output, html);
  console.log(output);
}
