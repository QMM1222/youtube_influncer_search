# YouTube Influencer Search

通过 YouTube Data API v3 自动搜索符合条件的博主，采集频道和视频数据，并导出为 CSV 供人工筛选与联系。

## 功能

- 根据关键词批量搜索 YouTube 频道
- 按订阅数、视频数量自动过滤
- 采集频道基础信息：订阅数、总观看数、视频数、国家、语言、类目、简介
- 采集最新视频数据：标题、观看量、点赞数、评论数
- 自动从频道简介和视频简介中提取邮箱
- 自动将频道简介翻译为中文
- 导出完整 CSV，包含频道直链
- 两阶段执行，当日配额内完成全流程（10,000 units/天）
- 断点续传，中断后重新运行自动接续

## 环境要求

- Python 3.9+
- YouTube Data API v3 Key（每日免费配额 10,000 units）

## 安装

```bash
git clone git@github.com:QMM1222/youtube_influncer_search.git
cd youtube_influncer_search

python3 -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate

pip install -r requirements.txt
```

## 配置

**第一步：配置 API Key**

复制环境变量模板并填入你的 YouTube API Key：

```bash
cp .env.example .env
```

编辑 `.env`：

```
YOUTUBE_API_KEY=你的APIKey
```

**第二步：配置搜索参数**

编辑 `config.yaml`：

```yaml
quota:
  daily_limit: 9500              # 建议留 500 units 安全余量
  max_pages_per_keyword: 8       # 每关键词最多 8 页 = 400 个候选

search:
  keywords:
    - "productivity tools"
    - "AI tool recommendations"
  region_code: ""                # 留空不限制，例如: US
  relevance_language: "en"       # 留空不限制，例如: zh

filters:
  min_subscribers: 1000          # 最低订阅数
  max_subscribers: 500000        # 最高订阅数
  min_video_count: 10            # 频道至少发过多少条视频

output:
  db_path: "data/influencers.db"
  export_csv: true
  csv_path: "data/export.csv"
```

## 使用

```bash
# 激活虚拟环境
source venv/bin/activate

# 完整流程（Phase 1 + Phase 2 + 导出 CSV）
python3 main.py

# 只跑 Phase 1（搜索 + 频道数据 + 本地过滤）
python3 main.py --phase 1

# 只跑 Phase 2（获取最新视频数据）
python3 main.py --phase 2

# 重新导出 CSV（不消耗配额）
python3 main.py --export

# 查看数据库统计和今日配额消耗
python3 main.py --stats
```

## 配额说明

| 操作 | 单次消耗 |
|------|---------|
| 搜索频道 `search.list` | 100 units |
| 获取频道详情 `channels.list` | 1 unit / 50个频道 |
| 获取最新视频 ID `playlistItems.list` | 1 unit / 个频道 |
| 获取视频详情 `videos.list` | 1 unit / 50个视频 |

10 个关键词 × 8 页，全流程约消耗 **1,200 units**，远低于每日 10,000 units 上限。

## 导出字段说明

| 字段 | 说明 |
|------|------|
| name | 频道名称 |
| channel_url | 频道直链（可点击） |
| email | 从简介/视频中提取的邮箱 |
| subscriber_count | 订阅数 |
| view_count | 总观看数 |
| video_count | 视频总数 |
| country | 国家 |
| category | 内容类目 |
| description | 频道简介（英文） |
| description_zh | 频道简介（中文翻译） |
| latest_video_title | 最新视频标题 |
| latest_video_views | 最新视频观看量 |
| latest_video_likes | 最新视频点赞数 |
| latest_video_comments | 最新视频评论数 |

## 注意事项

- `.env` 文件已加入 `.gitignore`，不会被提交到代码仓库
- `data/` 目录已加入 `.gitignore`，采集结果保存在本地
- 同一频道被多个关键词命中时自动去重，不重复消耗配额
- 翻译结果缓存在数据库中，重新导出不会重复调用翻译接口
