export function countProgress(completed,total){
 if(!Number.isInteger(completed)||!Number.isInteger(total)||total<=0||completed<0||completed>total)return null;
 return {completed,total,percent:Math.round(completed/total*100)};
}
