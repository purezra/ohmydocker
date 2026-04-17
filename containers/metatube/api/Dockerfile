FROM python:3.11-slim

WORKDIR /app

# 安装依赖
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# 复制后端代码
COPY backend/ ./backend/

# HF Spaces 默认端口 7860
EXPOSE 7860

# 环境变量：指向已部署的 MetaTube
ENV METATUBE_BASE="https://metahub1-metatube1.hf.space"
ENV PYTHONUNBUFFERED=1

# 启动 FastAPI
CMD ["uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", "7860"]