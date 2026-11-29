// Source-level contracts only. These checks do not claim mounted browser UI coverage.
import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
const source=readFileSync(new URL('../src/SubtitleImport.jsx',import.meta.url),'utf8');
test('Automatic content detection is the default and explicit modes remain',()=>{
 assert.match(source,/useState\('auto'\)/);
 for(const mode of ['auto','srt','vtt','plain'])assert.ok(source.includes(`value="${mode}"`));
});
test('Late import results cannot navigate after unmount or newer selection',()=>{
 assert.match(source,/mounted\.current&&selection\.current===version\)onImported/);
 assert.match(source,/mounted\.current=false;selection\.current\+\+/);
});
test('Late file reads require matching selection and full UTF8 reader',()=>{
 assert.match(source,/const version=\+\+selection\.current/);
 assert.match(source,/await readImportText\(file\);if\(mounted\.current&&selection\.current===version\)/);
 assert.match(source,/useEffect\(\(\)=>\{if\(sourceFile\)loadFile\(sourceFile\)/);
});
test('Submit preserves explicit source filename and is guarded while reading',()=>{
 assert.match(source,/if\(reading\|\|!beginIntake\(\)\)return/);
 assert.match(source,/source_filename:filename/);
 assert.match(source,/setText\(e\.target\.value\);setFilename\(''\)/);
});
