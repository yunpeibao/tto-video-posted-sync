# TTO Video Posted Sync

把 TikTok One for Partners（TTO）里每个项目的 **Video posted** 数量，按 US / Europe / Other regions
三个地区抓取并求和，写入飞书表格的「发布数量」列。

A skill for sync-ing TikTok One for Partners campaign video counts into a Feishu sheet.

## 快速开始 / Quick start

```bash
# 1. 首次登录（弹出窗口，人工登录一次）
uv run --with playwright python scripts/login.py

# 2. 配置飞书凭证
cp config.example.json config.json    # 填 feishu_app_id / feishu_app_secret / 表格 token

# 3. 干跑，只看差异不写表
uv run --with playwright python scripts/sync.py --sheet Y26-Q3

# 4. 确认后写入
uv run --with playwright python scripts/sync.py --sheet Y26-Q3 --apply
```

## 常用参数

| 参数 | 说明 |
|---|---|
| `--sheet Y26-Q3\|Y26-Q4` | 目标工作表（在 config.json 的 sheets 里定义）|
| `--apply` | 真正写入；不加则只打印差异 |
| `--include-filled` | 连已有值一起重算覆盖 |
| `--rows 2:101` | 限定行范围 |
| `--blank-col V` | 只处理 V 列为空的行 |
| `--only-id <id>` | 只处理某个 Campaign ID |
| `--channel chrome\|chromium` | 用本机 Chrome 或 Playwright 自带 Chromium |

## 怎么工作的

1. 用持久化浏览器 profile 打开 TTO（**必须有头**，无头会被 403）
2. 拉取项目列表 `PartnerCampaignList`（约 612 个项目）
3. 用工作日表 **U 列（Campaign ID）** 关联行，避免 F 列（上级 campaign id，多行共用）和重名项目名
4. 对每个 campaign 在三个地区 host 上取 `PartnerGetCampaignOverview.subPageCnt.videosListTotalCount`
5. 三者求和写入 I 列，默认干跑

详细接口说明、踩过的坑见 [SKILL.md](SKILL.md)。

## 注意

- TikTok 的 campaignID 是 19 位整数，**不能**在 JavaScript 里 `JSON.parse`（会精度丢失）。脚本取原始文本由 Python 解析。
- 频繁开关浏览器会触发 TikTok 邮箱验证，脚本检测到会等待人工处理。
- `config.json`、`probe_out/` 已加入 `.gitignore`，不会进入仓库。