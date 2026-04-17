# social-digest

多平台内容日报服务骨架，当前先支持微博采集，并输出：

- `report_markdown`
- `feishu_card`
- HTML 邮件发送

## 目录

- `config/sources.yaml`: 采集源配置
- `sources/`: 各平台采集器
- `pipeline/`: 汇总与总结逻辑
- `outputs/`: 飞书、邮件等输出
- `main.py`: FastAPI 入口

## 启用/停用博主

编辑 `config/sources.yaml`：

```yaml
sources:
  weibo:
    enabled: true
    accounts:
      数码闲聊站: "6048569942"
      # 钟文泽: "1906286443"
```

YAML 支持注释。由于 `docker-compose.yml` 已挂载 `./config:/app/config`，改完后下次调用 `/run` 会自动生效，不需要重建镜像。

## 环境变量

复制 `.env.example` 为 `.env` 后填写：

- `RSSHUB_HOST`
- `SERVICE_API_KEY`
- `LLM_BASE_URL`
- `LLM_API_KEY`
- `LLM_MODEL`

可选：

- 飞书 webhook: `FEISHU_WEBHOOK_URL`
- Resend 邮件: `RESEND_API_KEY`, `EMAIL_FROM`, `MAIL_TO`
- SMTP 邮件: `SMTP_*`

## 启动

```bash
docker compose up -d --build
```

## 接口

- `GET /health`
- `POST /run`

`/run` 响应中包含：

- `report_markdown`
- `feishu_card`
- `posts_by_author`
- `email_sent`
