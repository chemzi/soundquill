// Engine configuration readiness is distinct from an authenticated local API connection.
// readHealth retains desktop instance checks; the backend enforces Origin and capability headers.
export async function bootstrapLocalSession(readHealth,fetcher){
 await readHealth();
 const response=await fetcher({method:'POST',headers:{'X-SoundQuill-Bootstrap':'1'},cache:'no-store'});
 if(!response.ok)throw Error('本地会话连接失败，请重新打开工作台。');
 const {capability}=await response.json();
 if(typeof capability!=='string'||!capability||capability.length>1024)throw Error('本地会话响应无效。');
 return capability;
}
