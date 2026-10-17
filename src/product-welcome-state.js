// This local flag records only that the current product introduction was read.
// Analysis authorization remains with the existing destination-bound settings.
export const PRODUCT_INTRO_VERSION='1.0.0:2026-10-17';
export const PRODUCT_INTRO_STORAGE_KEY='soundquill.product-intro.read-version';

export function hasReadProductIntro(storage){
 try{
  const target=storage===undefined?globalThis.window?.localStorage:storage;
  return target?.getItem(PRODUCT_INTRO_STORAGE_KEY)===PRODUCT_INTRO_VERSION;
 }catch{return false;}
}

export function markProductIntroRead(storage){
 try{
  const target=storage===undefined?globalThis.window?.localStorage:storage;
  if(!target||typeof target.setItem!=='function')return false;
  target.setItem(PRODUCT_INTRO_STORAGE_KEY,PRODUCT_INTRO_VERSION);
  return true;
 }catch{return false;}
}
