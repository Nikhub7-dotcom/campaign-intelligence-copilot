FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd -m copilot && chown copilot /app
COPY evaluate_groq.py test_accuracy.py verify_groq.py final_shop_6modata.csv main.py budget.py db.py agent.py strategy.md index.html ./
USER copilot
CMD ["sh","-c","exec uvicorn main:app --no-proxy-headers --host 0.0.0.0 --port ${PORT:-8000}"]