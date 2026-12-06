# 店铺运营中心

## 页面

启动本地服务后访问 \`http://127.0.0.1:8765/store-operations\`。

## 当前能力

- 创建店铺档案，记录平台、店铺名称、店铺 ID。
- 为店铺建立商品链接档案，记录商品 ID、标题、描述、类目、价格、库存和链接。
- 手动录入竞品店铺、商品标题、商品 ID、价格和链接。
- 根据已录入数据生成标题、详情和价格观察建议。
- 标题/详情建议需用户填写最终内容并审批；价格只提供竞品价格中位数参考，不自动调整。
- 建议生成和审批写入操作审计日志。

## 自动修改的安全边界

当前店铺状态默认是 \`manual_import\`。审批只代表用户确认了建议，不代表平台商品已经更新。执行接口在店铺未授权时拒绝执行；即使状态标记为 connected，本版本也会因尚未配置平台官方商品编辑适配器而拒绝执行，不会伪造成功状态。

后续每个平台必须单独完成：
1. 官方 OAuth/商家授权与令牌安全存储。
2. 查询店铺、商品详情和商品编辑权限。
3. 读取平台当前商品版本，防止覆盖用户刚刚修改的内容。
4. 将审批内容映射到平台允许编辑的字段，并校验平台规则。
5. 提交修改后重新读取平台商品，核对实际结果。
6. 保存请求 ID、响应摘要、修改前后值、执行人和时间；失败时保留审批状态并提示人工处理。

不会要求用户把店铺密码、短信验证码或登录 Cookie 粘贴进本地系统。竞品数据当前需要用户手动录入或导入合规取得的报表；未接入平台官方接口前，不声称自动抓取竞品。

## API

- \`GET/POST /api/stores\`
- \`GET /api/listings\`
- \`POST /api/stores/{storeId}/listings\`
- \`GET/POST /api/listings/{listingId}/competitors\`
- \`POST /api/listings/{listingId}/recommendations/generate\`
- \`GET /api/recommendations\`
- \`POST /api/recommendations/{id}/approve\`
- \`POST /api/recommendations/{id}/apply\`
- \`GET /api/audit\`
