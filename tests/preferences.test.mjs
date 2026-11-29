import test from 'node:test';
import assert from 'node:assert/strict';
import {chineseLocaleReport,createTranslator,getLocale,t} from '../src/i18n/index.js';
import {createPreferences,defaultPreferences} from '../src/preferences.js';

test('Chinese is the default and both approved locale packs have exact key parity',()=>{
  assert.deepEqual(chineseLocaleReport,{missing:[],extra:[],typeMismatch:[]});
  assert.equal(getLocale(),'zh');
  assert.equal(t('app.name'),'听见');
  assert.equal(createTranslator('en')('app.name'),'SoundQuill');
});

test('system appearance resolves live without changing the persisted selection',()=>{
  let stored,modified;
  const scheme={matches:false,addEventListener(event,listener){assert.equal(event,'change');modified=listener;}};
  const storage={getItem:()=>stored,setItem(key,value){assert.equal(key,'app.preferences');stored=value;}};
  const model=createPreferences({storage,scheme});
  assert.deepEqual(model.getSnapshot(),{...defaultPreferences,themePreference:'light'});
  let updates=0;
  model.subscribe(()=>updates++);
  model.update({theme:'system',locale:'en',width:'wide',motion:'reduced'});
  assert.equal(model.getSnapshot().theme,'light');
  assert.equal(JSON.parse(stored).theme,'system');
  scheme.matches=true;
  modified();
  assert.equal(model.getSnapshot().theme,'dark');
  assert.equal(model.getSnapshot().themePreference,'system');
  assert.deepEqual(createPreferences({storage,scheme}).getSnapshot(),model.getSnapshot());
  assert.equal(updates,2);
});

test('unsupported iframe preferences do not change or persist application settings',()=>{
  const storage={getItem:()=>JSON.stringify({locale:'xx',motion:'full',width:'narrow'}),setItem:()=>assert.fail('invalid update must not write')};
  const model=createPreferences({storage});
  model.update({locale:'xx',fontSize:'xx',theme:['dark'],width:42,key:'not-a-preference'});
  assert.deepEqual(model.getSnapshot(),{...defaultPreferences,width:'narrow',themePreference:'light'});
});
