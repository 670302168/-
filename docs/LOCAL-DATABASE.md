# 本地服务与 SQLite 数据中心

## 启动

Windows 双击仓库根目录的 `run_windows.bat`。首次启动会创建 Python 虚拟环境并安装 Flask；随后访问：

- 工作台：`http://127.0.0.1:8765/`
- 分时选品雷达：`http://127.0.0.1:8765/selection-radar`\n- 店铺运营中心：`http://127.0.0.1:8765/store-operations`
- 健康检查：`http://127.0.0.1:8765/api/health`

默认只监听本机回环地址，不会把本地经营数据暴露到局域网或公网。数据库默认位于 `data/1688ai.sqlite3`，已加入 Git 忽略规则。可用环境变量 `1688AI_DATABASE` 指定其他数据库路径。

## API

- `GET /api/health`：服务与记录数。
- `POST /api/import`：导入已归一化记录，JSON 格式为 `{"sourceName":"report.csv","records":[...]}`。
- `GET /api/products?limit=5000&platform=pdd`：读取历史观测记录。
- `GET /api/summary`：记录数、平台数、商品数、日期覆盖及最近导入批次。

导入必填字段：`platform`、`productId`、`title`、`observedAt`。数值字段必须为数字；退款率使用 0 到 1 的比例值。每批最多 20,000 行，HTTP 请求体最大 8MB。数据库使用 SQLite 参数化写入、外键、WAL 和索引；原始归一化行保存在 `raw_json`，以便后续扩展字段时仍可追溯。

## 数据边界

此服务只保存用户主动导入的数据，不会登录或抓取电商平台，也不会伪造实时销量。数据来源、币种、平台口径仍需按原始报表核对。备份时停止服务后复制数据库文件；若启用 WAL，请同时确认 WAL 检查点完成或使用 SQLite 在线备份机制。

## 测试

安装依赖后运行：

```bash
python -m unittest discover -s tests -p "test_*.py"
npm test
```
