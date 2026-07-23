# ASR 接口

## 默认配置

- 地址：`http://183.147.142.111:25570/api/v1/asr`
- 方法：`POST`
- 查询参数：`language`，默认 `auto`
- 请求体：`multipart/form-data`
- 文件字段：`file`
- 超时：1800 秒
- 最大尝试次数：3

默认地址使用 HTTP，音频传输未加密。调用前向用户说明这一点。不要在未经用户明确
要求时发送文件。

## 响应

成功响应必须是 JSON：

```json
{
  "text": "转写文本",
  "language": "zh",
  "task_id": "可选任务 ID"
}
```

`text` 必须是非空字符串。4xx 不重试；网络错误、超时和 5xx 按最大尝试次数重试。
失败时不要猜测录音内容，也不要自行切换服务。

## 覆盖配置

命令参数优先于环境变量。可用环境变量：

- `ASR_URL`
- `ASR_LANGUAGE`
- `ASR_TIMEOUT_SECONDS`
- `ASR_MAX_RETRIES`

示例：

```bash
ASR_URL="https://asr.example/api/v1/asr" \
uv run "$SKILL_DIR/scripts/transcribe_audio.py" "/绝对路径/录音.m4a"
```
