const relations=new Set(['supports','contrasts','causes','sequence','related']);
const kinds=new Set(['author_claim','source_fact','analysis','unspecified']);
export const attributionLabel=value=>({author_claim:'作者主张',source_fact:'资料陈述',analysis:'分析判断',unspecified:'归属未标注'}[value]||'归属未标注');
export const relationshipLabel=value=>({supports:'支持',contrasts:'对照',causes:'因果主张',sequence:'先后关系',related:'相关'}[value]||'联系');
export const pointAttribution=value=>kinds.has(value)?value:'unspecified';
const object=value=>value&&typeof value==='object'&&!Array.isArray(value);
const issueLabels={unsupported_schema:'结构版本不受支持',missing_schema:'缺少结构版本',missing_structure:'未提供结构',invalid_structure:'结构格式不完整',invalid_overview:'总述不是完整单段文字',invalid_point_indices:'要点索引无效',missing_core_points:'缺少核心要点',empty_graph:'知识结构没有节点',graph_limit:'知识结构超出容量',invalid_node:'节点无效',invalid_hierarchy:'主题层级无效',invalid_relation:'知识联系无效',auxiliary_budget_exceeded:'结构超出保存预算'};
function savedIssues(result){
 if(!Array.isArray(result?.understanding_issues))return [];
 return [...new Set(result.understanding_issues.slice(0,16).flatMap(issue=>{
  const section=issue?.section==='overview'?'连贯总述':issue?.section==='synthesis'?'整体概括':issue?.section==='knowledge_graph'?'知识结构':null,reason=Object.hasOwn(issueLabels,issue?.code)?issueLabels[issue.code]:null;
  return section&&reason?[`${section}：${reason}（${issue.code}）`]:[];
 }))];
}

function references(value,points){
 if(!Array.isArray(value)||!value.length||value.length>4096)return null;
 const seen=new Set(),result=[];
 for(const index of value){const point=points.get(index);if(!Number.isSafeInteger(index)||index<0||!point||!point.citations.length)return null;if(!seen.has(index)){seen.add(index);result.push(point);}}
 return result;
}

export function isOverviewParagraph(value){
 if(typeof value!=='string')return false;
 const text=value.trim();
 return !!text&&!/[\r\n\u2028\u2029]/.test(text)&&!/^(?:#{1,6}(?:\s|$)|[-+*](?:\s|$)|\d+[.)](?:\s|$)|>|`{3}|~{3}|\|)/.test(text);
}

// Only project statements and relations that were actually returned with sources.
export function buildKnowledgeModel(result,points){
 const schema=result?.schema,declared=['understanding-v1','understanding-v2'].includes(schema)||Array.isArray(result?.understanding_issues),issues=savedIssues(result);
 points=new Map(points.map(point=>[point.index,point]));
 let overview=null,synthesis=null,graph=null;
 if(!['understanding-v1','understanding-v2'].includes(schema))return {declared,schema,overview,synthesis,graph,issues};
 if(schema==='understanding-v2'&&object(result.overview)){
  const selected=references([result.overview.point_index],points);
  if(selected&&isOverviewParagraph(selected[0].claim))overview=selected[0];
  else issues.push('连贯总述未通过单段文字与来源索引核对');
 }
 if(schema==='understanding-v1'&&object(result.synthesis)){
  const sections=[];
  for(const [key,title] of [['central_idea','中心思想'],['author_intent','作者意图'],['overall_conclusion','整体判断']]){
   const indices=result.synthesis[key]?.point_indices;
   if(key==='author_intent'&&Array.isArray(indices)&&!indices.length){sections.push({key,title,points:[]});continue;}
   const selected=references(indices,points);if(!selected){issues.push('整体概括结构不可用');sections.length=0;break;}sections.push({key,title,points:selected});
  }
  if(sections.length===3)synthesis=sections;
 }
 const candidate=result.knowledge_graph;
 if(object(candidate)&&Array.isArray(candidate.nodes)&&Array.isArray(candidate.relations)&&candidate.nodes.length>0&&candidate.nodes.length<=200&&candidate.relations.length<=400){
  const nodes=[],ids=new Set();let valid=true;
  for(const node of candidate.nodes){
   const selected=references(node?.point_indices,points);
   if(!object(node)||typeof node.id!=='string'||!node.id.trim()||node.id.length>80||ids.has(node.id)||typeof node.title!=='string'||!node.title.trim()||node.title.length>160||!(node.parent_id===null||typeof node.parent_id==='string')||!selected){valid=false;break;}
   ids.add(node.id);nodes.push({id:node.id,parentId:node.parent_id,title:node.title,points:selected});
  }
  const byId=new Map(nodes.map(node=>[node.id,node]));
  if(valid)for(const node of nodes){const seen=new Set([node.id]);let parent=node.parentId;while(parent!==null){if(!byId.has(parent)||seen.has(parent)){valid=false;break;}seen.add(parent);parent=byId.get(parent).parentId;}if(!valid)break;node.depth=seen.size-1;}
  const links=[];
  if(valid)for(const edge of candidate.relations){const selected=references(edge?.point_indices,points);if(!object(edge)||!ids.has(edge.source_id)||!ids.has(edge.target_id)||edge.source_id===edge.target_id||!relations.has(edge.relation)||!selected){valid=false;break;}links.push({sourceId:edge.source_id,targetId:edge.target_id,relation:edge.relation,points:selected});}
  if(valid)graph={nodes,relations:links};
 }
 if(schema==='understanding-v2'&&!overview&&!issues.length)issues.push('本次未保存可用的连贯总述');
 if(schema==='understanding-v1'&&!synthesis&&!issues.length)issues.push('本次未提供可用的整体概括');
 if(!graph)issues.push('本次未提供可用的知识结构');
 return {declared,schema,overview,synthesis,graph,issues:[...new Set(issues)]};
}

export function initialKnowledgeTopic(){return '';}

export function layoutKnowledgeGraph(graph,{collapsed=[],rootId=null,maxNodes=200}={}){
 const children=new Map(),byId=new Map(graph.nodes.map(node=>[node.id,node])),closed=new Set(collapsed);
 for(const node of graph.nodes){const key=node.parentId;children.set(key,[...(children.get(key)||[]),node]);}
 const roots=rootId&&byId.has(rootId)?[byId.get(rootId)]:(children.get(null)||[]),nodes=[],edges=[];
 const descendants=node=>(children.get(node.id)||[]).reduce((count,child)=>count+1+descendants(child),0);
 let row=0,truncated=false;
 function place(node,depth){
  if(nodes.length>=maxNodes){truncated=true;return null;}
 const visible=closed.has(node.id)?[]:(children.get(node.id)||[]);
  const own={...node,x:depth*268+24,y:0,width:204,height:100,childCount:(children.get(node.id)||[]).length,collapsed:closed.has(node.id),hiddenCount:closed.has(node.id)?descendants(node):0};
  nodes.push(own);
  const placedChildren=[];
  for(const child of visible){const placed=place(child,depth+1);if(placed){placedChildren.push(placed);edges.push({source:own,target:placed});}}
  if(!placedChildren.length){own.y=row*128+24;row++;}else{own.y=(placedChildren[0].y+placedChildren.at(-1).y)/2;}
  return own;
 }
 roots.forEach(node=>{place(node,0);row+=.35;});
 const visibleIds=new Set(nodes.map(node=>node.id));
 return {nodes,edges,truncated,collapsedCount:nodes.reduce((count,node)=>count+node.hiddenCount,0),relations:graph.relations.filter(edge=>visibleIds.has(edge.sourceId)&&visibleIds.has(edge.targetId)),width:Math.max(252,...nodes.map(node=>node.x+node.width+24)),height:Math.max(148,...nodes.map(node=>node.y+node.height+24))};
}
export function fitKnowledgeTransform(layout,viewport){
 const scale=Math.max(.0001,Math.min(1,Math.max(1,viewport.width-48)/layout.width,Math.max(1,viewport.height-48)/layout.height));
 return {scale,x:(viewport.width-layout.width*scale)/2,y:(viewport.height-layout.height*scale)/2};
}
export function zoomKnowledgeTransform(current,requested,origin){
 const scale=Math.max(.0001,Math.min(2,requested));
 return {scale,x:origin.x-(origin.x-current.x)*scale/current.scale,y:origin.y-(origin.y-current.y)*scale/current.scale};
}
export function recenterKnowledgeTransform(current,before,after){
 return {...current,x:current.x+(after.width-before.width)/2,y:current.y+(after.height-before.height)/2};
}
