export const trialBuild=import.meta.env?.VITE_SOUNDQUILL_ASR_TRIAL==='1';
export const apiUrl=trialBuild?'http://127.0.0.1:8766':'http://127.0.0.1:8765';
export function asrJobUrl(provider,experimental=false){
 const params=new URLSearchParams({provider});
 if(experimental&&provider==='nano')params.set('input_boundary_policy','pause-safe-v1');
 return '/api/jobs?'+params.toString();
}
