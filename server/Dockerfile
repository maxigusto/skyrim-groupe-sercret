FROM python:3.12-slim
WORKDIR /app
COPY server/relay_server.py /app/relay_server.py
ENV HOST=0.0.0.0
ENV PORT=8770
EXPOSE 8770
CMD ["python", "-u", "/app/relay_server.py"]
