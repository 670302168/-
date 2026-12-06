// 独立实现的演示工作流图；不执行网络请求或真实视频渲染。
export const videoWorkflow = [
  { id: "brief", title: "商品卖点整理", next: "script" },
  { id: "script", title: "视频脚本", next: "storyboard" },
  { id: "storyboard", title: "分镜规划", next: "assets" },
  { id: "assets", title: "素材选择", next: "edit" },
  { id: "edit", title: "剪辑与字幕", next: "voice" },
  { id: "voice", title: "配音与音乐", next: "render" },
  { id: "render", title: "视频合成", next: "preview" },
  { id: "preview", title: "预览与导出", next: null }
];

export function createDemoRun() {
  return videoWorkflow.map((node, index) => ({
    ...node,
    status: index === 0 ? "ready" : "waiting",
    note: "演示节点；未连接渲染器"
  }));
}
