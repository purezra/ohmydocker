FROM python:3.11-slim

WORKDIR /app

# 安装依赖
RUN pip install --no-cache-dir fastapi httpx uvicorn[standard]

# 复制应用文件
COPY app.py .

# 暴露端口
EXPOSE 8000

# 启动命令
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8000"]
