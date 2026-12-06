# APK 静态反向分析记录

分析对象：用户提供的 `base.apk.1`。本记录只描述 APK 包内静态资源，不等于已完成运行态验证、登录态接口分析或完整功能复刻。

## 已确认的资源

| 资源 | 静态内容/用途线索 |
|---|---|
| `assets/protocol/new_home_search_entry.json` | 首页搜索入口数据 |
| `assets/protocol/new_home_carousel.json` | 首页轮播欢迎文案及图片资源地址 |
| `assets/protocol/home_cache.json` | 首页动态组件缓存，含 `ai1688_home_daily_report` 组件标识 |
| `assets/dsl/workflows.json` | 多个视频发布场景的工作流路径 |
| `assets/dsl/workflow_graph_default.json` | 视频录制、素材选择、编辑、合并、预览等页面动作图 |
| `assets/dsl/taopai_workflow_default.json` | 淘拍相关工作流资源（存在性已确认） |
| `res/layout/layout_ainew_input_open_shop_fragment.xml` | AI 开店输入页面布局资源 |
| `res/layout/layout_research_result_activity.xml` | 研究结果页面布局资源 |
| `res/layout/next_home_page.xml` | 首页相关布局资源 |
| `res/layout/layout_ainew_home_search_fragment.xml` | 首页 AI 搜索布局资源（存在性已确认） |
| `res/layout/layout_ainew_input_deep_research_fragment.xml` | 深度研究输入布局资源（存在性已确认） |

## 首页入口 JSON 中的明确文案

`new_home_search_entry.json` 的 `searchEntryList` 含以下标题：

- AI一键开店，轻松当老板
- 深度研究
- 找同款
- AI参谋，市场洞察
- AI找厂，直达源头产地
- AI查企，生意信任

同一资源中可见路由类型线索：`openShop`、`deepThink`、`findFactory`；找同款 URL 含 `scan.lite.1688.com`；AI参谋 URL 含 `ai.research.lite.1688.com`；AI查企 URL 含 `AIAppSearch`。这些仅为 APK 静态资源中出现的字符串，不代表接口可由第三方直接调用。

## 视频工作流线索

`workflows.json` 中存在 `socialpublish`、`unipublish_qianniupublish`、`tbonionpublish`、`iHomepublish` 等场景，部分路径经过 `start_record`、`record_preview`、`preview_merge`、`merge_end`；其他场景还包含 `select_preview`、`preview_edit`、`edit_merge`、`merge_publish` 等节点。

`workflow_graph_default.json` 的动作图可见录制入口、视频/图片选择、音乐选择、编辑、合并、预览等页面动作名称。该信息用于重建工作流概念，不意味着本项目已实现真实渲染或发布。

## 限制

- APK 中布局 XML 是 Android 二进制 XML，不能把原始字节直接当作可读 XML 文本。
- 当前尚未逐页运行 APK，也未完成所有动态页面模板下载与分析。
- 没有验证登录后的真实接口请求、参数、签名或响应。
- 本项目不提取、不保存 APK 内密钥或用户隐私数据，也不绕过平台鉴权。
