export function roleQuestion(template){
 const questions={summary:'请总结当前范围的核心要点、结论与待办，保留原文依据。',analyst:'请分析当前范围的主要观点、论据与联系，区分事实和推断并引用原文。',review:'请审核当前范围的事实、证据与结论是否一致，指出矛盾、遗漏和需核实的问题。',challenge:'请质疑当前范围的隐含前提与论据缺口，提出替代解释和待验证问题并引用原文。'};
 return questions[template.id]||`请按照“${template.name}”模板分析当前范围，保留原文依据并明确不确定性。`;
}
