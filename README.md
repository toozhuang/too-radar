# Too Radar

个人多主题财经与热度信号雷达（适配 iPad 宽屏与安卓竖屏，零成本托管于 GitHub Actions + GitHub Pages）。

在线访问：**https://toozhuang.github.io/too-radar/**

---

## 核心特性（V2）

- **多主题可扩展架构**：通过 `config/topics/*.json` 配置新频道，前端顶部频道栏自动生效。
- **首个频道 — 小米集团（`1810.HK`）**：
  - **港股实时快照与大盘对比**：收盘价、涨跌幅、成交额、20 日量比、PE(TTM)、总市值、52 周区间、最新财报核心指标，以及相对**恒生指数 / 恒生科技**的当日 Alpha。
  - **南向港股通（北水）持股追踪**：合并统计沪港通 + 深港通每日持股、总占比、持仓市值与近 1/5/20 日估算净流向，配近 30 日净流向柱图 + 持股比例趋势线。
  - **近 30 日 K 线与回购追踪**：在走势图上标注小米实际回购交易日，自动统计累计回购次数、股数、估算金额及**现价相对加权回购均价的偏离度**。
  - **AI 投研简报（可选开启）**：支持 Gemini（免费额度）/ DeepSeek / OpenAI 兼容接口，合并同类媒体报道输出今日 Top 3 核心事件、多头支撑与风险分歧。
  - **大行研报与评级追踪 + 港交所披露易公告**：自动提取券商评级与目标价，并直连 HKEXnews 拉取中文官方公告 PDF。
  - **手机 & iPad 主动推送提醒（可选开启）**：同时支持 **ntfy**（安卓 + iPad 通用免注册）、**Bark**（iPad 原生）和 **Telegram**，支持盘后日报与突发信号预警（新公告 / 新回购 / 涨跌超 ±4% / 热度 ≥ 80 / 北水单日净流向超 5 亿）。

---

## 开启推送提醒与 AI 简报（在 GitHub Secrets 中配置）

进入仓库 **Settings → Secrets and variables → Actions → New repository secret**，按需添加以下任意项（全部为可选项，不填不影响网页正常运行）：

### 1. 开启 AI 投研简报（二选一）
- **方案一（推荐，有免费额度）：Google Gemini**
  - `GEMINI_API_KEY`：Google AI Studio 申请的密钥
  - `GEMINI_MODEL`（可选，默认 `gemini-2.5-flash`）
- **方案二：DeepSeek / OpenAI / 任意兼容接口**
  - `OPENAI_API_KEY`：API Key
  - `OPENAI_BASE_URL`（可选，如 DeepSeek 填 `https://api.deepseek.com/v1`）
  - `OPENAI_MODEL`（可选，如 `deepseek-chat` 或 `gpt-4o-mini`）

### 2. 开启安卓 & iPad 主动推送（任选一个或多个）
- **ntfy（最简单，安卓 + iPad 通吃，无需注册）**
  - 在手机和 iPad 装免费 App **ntfy**，订阅一个自己起的不易猜中的频道名（如 `too-radar-8f3a9c`）；
  - 添加 Secret：`NTFY_URL` = `https://ntfy.sh/too-radar-8f3a9c`
- **Bark（iPad / iPhone 原生极简推送）**
  - 在 App Store 装免费 App **Bark**，复制你的推送地址；
  - 添加 Secret：`BARK_URL` = `https://api.day.app/你的设备Key`
- **Telegram Bot**
  - 添加 Secrets：`TELEGRAM_BOT_TOKEN` 和 `TELEGRAM_CHAT_ID`

配置完成后，可在 **Actions → Update Too Radar → Run workflow** 里把 `notify_mode` 选为 `force` 立刻测试一条推送。

---

## 本地测试

```bash
python3 -m unittest discover -s tests -v
python3 -m src.radar.main
```

> 免责声明：本项目仅用于个人公开信息聚合与热度整理，不构成任何投资建议。
