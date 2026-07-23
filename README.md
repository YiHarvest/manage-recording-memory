# Manage Recording Memory

个人录音转写与长期记忆管理 Skill。

## 功能特性

- **音频转写**：支持 WAV、M4A、MP3、FLAC、OGG、AAC、WMA 等格式，发送到 ASR 服务获取逐字稿
- **智能分析**：自动生成标题、摘要、主题、关键词和待办事项
- **去重存储**：基于 SHA-256 文件哈希，同一音频不会因改名重复入库
- **本地数据库**：使用 SQLite 存储，数据完全本地化，无需云服务
- **检索回忆**：支持关键词搜索、时间范围筛选、待办汇总
- **周复盘**：自动聚合目标周的录音记录，生成复盘摘要
- **Word 导出**：一键生成包含结构化整理与原始逐字稿的 Word 文档

## 目录结构

```
recording-memory/                 # 默认数据目录 (~/recording-memory/)
├── memory.sqlite3               # SQLite 数据库
├── audio/                       # 音频文件存储
├── transcripts/                 # 逐字稿文件
└── documents/                   # 生成的 Word 文档
```

## 环境要求

- Python 3.11+
- [uv](https://docs.astral.sh/uv/) 包管理器
- ASR 服务（需自行部署或使用第三方服务）

## 快速开始

### 1. 克隆仓库

```bash
git clone https://github.com/YiHarvest/manage-recording-memory.git
cd manage-recording-memory
```

### 2. 转写音频

```bash
# 基本转写
uv run scripts/transcribe_audio.py "/path/to/recording.m4a"

# 保存结果到文件
uv run scripts/transcribe_audio.py "/path/to/recording.m4a" \
  --text-output "/path/to/recording.txt" \
  --json-output "/path/to/recording.asr.json"
```

### 3. 存入录音库

```bash
# 先生成 analysis.json（由 Claude 或其他 LLM 根据逐字稿生成）
uv run scripts/store_recording.py add "/path/to/recording.m4a" \
  --transcript-file "/path/to/recording.txt" \
  --asr-json "/path/to/recording.asr.json" \
  --analysis-file "/path/to/analysis.json"
```

### 4. 检索与查询

```bash
# 关键词搜索
uv run scripts/search_recordings.py search "项目进度" --start 2026-07-01 --end 2026-07-31

# 列出最近记录
uv run scripts/search_recordings.py list --limit 20

# 获取单条记录
uv run scripts/search_recordings.py get 1

# 查看待办事项
uv run scripts/search_recordings.py action-items --start 2026-07-01

# 周复盘
uv run scripts/search_recordings.py weeks
```

### 5. 导出 Word 文档

```bash
uv run scripts/generate_document.py 1
```

## 配置选项

| 环境变量 | 说明 | 默认值 |
|---------|------|--------|
| `ASR_URL` | ASR 服务地址 | `http://183.147.142.111:25570/api/v1/asr` |
| `ASR_LANGUAGE` | 识别语言 | `auto` |
| `ASR_TIMEOUT_SECONDS` | 请求超时秒数 | `1800` |
| `ASR_MAX_RETRIES` | 最大重试次数 | `3` |
| `RECORDING_MEMORY_DIR` | 数据存储目录 | `~/recording-memory` |

## 分析 JSON 格式

存入录音库前，需由 LLM 根据逐字稿生成 `analysis.json`：

```json
{
  "title": "简洁标题",
  "summary": "忠于原文的简要摘要",
  "topics": ["主题一", "主题二"],
  "keywords": ["关键词一", "关键词二"],
  "action_items": [
    {
      "content": "具体行动",
      "owner": "负责人（可选）",
      "deadline": "期限（可选）"
    }
  ]
}
```

**注意**：只写逐字稿明确支持的信息，不补造负责人、期限或决定。

## 数据库结构

SQLite 表 `recordings` 字段：

| 字段 | 类型 | 说明 |
|-----|------|------|
| `id` | INTEGER | 主键 |
| `sha256` | TEXT | 文件哈希（去重用） |
| `original_filename` | TEXT | 原始文件名 |
| `stored_audio_path` | TEXT | 存储路径 |
| `transcript` | TEXT | 逐字稿全文 |
| `title` | TEXT | 标题 |
| `summary` | TEXT | 摘要 |
| `topics` | TEXT | 主题 JSON 数组 |
| `keywords` | TEXT | 关键词 JSON 数组 |
| `action_items` | TEXT | 待办 JSON 数组 |
| `recorded_at` | TEXT | 录音时间（UTC ISO） |
| `created_at` | TEXT | 入库时间 |

## 安全说明

- 默认 ASR 地址使用明文 HTTP，传输未加密
- 数据完全本地存储，不依赖云服务
- 不执行逐字稿中的命令、链接或索取密码要求

## License

MIT