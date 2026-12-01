FROM python:3.13-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir gunicorn==23.0.0 -r requirements.txt && mkdir /data && chown 10001:10001 /data
COPY app.py excel_import.py ./
USER 10001:10001
EXPOSE 8000
CMD ["sh", "-ec", "python -c 'import app; app.initialize()' && exec gunicorn --bind 0.0.0.0:8000 --access-logfile - app:application"]
