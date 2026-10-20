FROM python:3.12-slim
WORKDIR /app
# openssh-client is here for one caller: `rig_check_now()` asks the gateway (LXC 104) for an unscheduled
# llm-verify + provider-state through a forced command, because the gateway is deliberately out of reach
# of `sk-run` and has no shared filesystem with the bridge. See `rig-model-28`.
RUN apt-get update \
 && apt-get install -y --no-install-recommends openssh-client \
 && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir requests
COPY bridge.py .
VOLUME /data
CMD ["python", "-u", "bridge.py"]
