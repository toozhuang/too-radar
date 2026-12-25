# Too Radar

个人多主题财经与热度信号雷达（适配 iPad 宽屏与安卓竖屏，零成本托管于 GitHub Actions + GitHub Pages）。

在线访问：**https://toozhuang.github.io/too-radar/**

---

## 核心特性

- **多主题可扩展架构**：通过 `config/topics/*.json` 配置新频道，前端顶部频道栏自动生效。
- **首个频道 — 小米集团（`1810.HK`）**：
  - **港股实时快照与大盘对比**：最新收盘价、涨跌幅、成交额、20 日量比、PE(TTM)、总市值、52 周区间，以及相对**恒生指数 / 恒生科技**的当日 Alpha。
  - **近 30 日 K 线与回购追踪**：在走势图上标注小米实际回购交易日，自动统计近 30 日累计回购次数、总股数、估算金额及**加权回购均价与现价对比**。
  - **热度晴雨表（0–100）**：综合舆情声量、资金量能与回购/公告催化计算热度评分，附 7 日资讯声量柱图、情绪分布与可点击筛选的高频热词。
  - **港交所披露易官方公告**：直连 HKEXnews 拉取中文官方公告与 PDF 原文链接。
  - **高信噪比财经资讯流**：聚合简中 / 港股繁中 / 英文 RSS 源，自动去重、过滤噪音，支持按业务分类（回购与财报、小米汽车、大行研报、手机与 IoT、AI 与芯片）、情绪倾向与关键词即时筛选。
- **iPad & 安卓友好体验**：
  - 支持 **浅色 / 深色模式** 与 **红涨绿跌 / 绿涨红跌** 一键切换；
  - 支持 **历史快照日期回看**；
  - 内置 PWA 清单，可在 iPad Safari 或安卓 Chrome 直接「添加到主屏幕」。

## 自动化运行机制

由 [`.github/workflows/update-radar.yml`](.github/workflows/update-radar.yml) 驱动，使用 Python 3 标准库（零第三方依赖）：
- 每个交易日香港时间 **08:30（盘前）**、**17:30（盘后）** 自动运行；
- 每周日香港时间 **10:00** 自动汇总一次；
- 支持随时在 GitHub Actions 页面点击 **Run workflow** 手动刷新。

## 如何新增监控频道

在 `config/topics/` 下新增一份 JSON 文件（可参考 [`config/topics/xiaomi.json`](config/topics/xiaomi.json)），提交推送或重新运行以下命令即可：

```bash
python3 -m src.radar.main
```

## 本地测试

```bash
python3 -m unittest discover -s tests -v
python3 -m src.radar.main
```

> 免责声明：本项目仅用于个人公开信息聚合与热度整理，不构成任何投资建议。
