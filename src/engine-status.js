// Health readiness checks engine configuration; it does not grant task permission.
export function engineStatusText(health){
 if(!health)return '本地引擎配置检测中';
 return health.ready===true?'本地引擎配置就绪':'本地引擎配置未就绪';
}
