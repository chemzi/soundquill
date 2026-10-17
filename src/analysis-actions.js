export function roleQuestion(template){
 const questions={summary:'请总结当前范围的主题、核心观点与原文依据，按内容自然组织，区分表达者的观点和推断。仅在原文明示任务或下一步时列出行动项；不适用的栏目直接省略，不输出无待办等占位说明。',analyst:'请分析当前范围的主要观点、论据与联系，区分事实和推断并引用原文。',review:'请审核当前范围的事实、证据与结论是否一致，指出矛盾、遗漏和需核实的问题。',challenge:'请质疑当前范围的隐含前提与论据缺口，提出替代解释和待验证问题并引用原文。'};
 return questions[template.id]||`请按照“${template.name}”模板分析当前范围，保留原文依据并明确不确定性。`;
}
