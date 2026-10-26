export const trialBuild=import.meta.env?.VITE_SOUNDQUILL_ASR_TRIAL==='1';
// Explicit build-time local development port; default desktop destinations stay unchanged.
const devPort=import.meta.env?.VITE_SOUNDQUILL_DEV_PORT;
export const apiUrl=/^\d{1,5}$/.test(devPort??'')&&Number(devPort)>0&&Number(devPort)<=65535?'http://127.0.0.1:'+Number(devPort):trialBuild?'http://127.0.0.1:8766':'http://127.0.0.1:8765';
export function asrJobUrl(provider,experimental=false){
 const params=new URLSearchParams({provider});
 if(experimental&&provider==='nano')params.set('input_boundary_policy','pause-safe-v1');
 return '/api/jobs?'+params.toString();
}
