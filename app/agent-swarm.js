// 独立实现的智能体任务节点与依赖调度示例。
// 这是编排数据结构，不是模型推理器。
export const agentNodes = [
  { id: "discover", name: "商品发现", dependsOn: [] },
  { id: "market", name: "市场研究", dependsOn: ["discover"] },
  { id: "competitor", name: "竞品分析", dependsOn: ["market"] },
  { id: "supply", name: "供应链分析", dependsOn: ["competitor"] },
  { id: "content", name: "内容创作", dependsOn: ["supply"] },
  { id: "decision", name: "运营决策", dependsOn: ["content"] }
];

export function getReadyNodes(doneIds = []) {
  const done = new Set(doneIds);
  return agentNodes.filter(node =>
    !done.has(node.id) && node.dependsOn.every(id => done.has(id))
  );
}

export function createCursorReplay() {
  return agentNodes.map((node, index) => ({
    cursorId: "cursor-" + (index + 1),
    nodeId: node.id,
    label: node.name,
    frame: index,
    status: "queued"
  }));
}
