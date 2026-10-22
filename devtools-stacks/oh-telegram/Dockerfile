FROM python:3.12-slim
WORKDIR /app
# openssh-client is here for one caller: `rig_check_now()` asks the gateway (LXC 104) for an unscheduled
# llm-verify + provider-state through a forced command, because the gateway is deliberately out of reach
# of `sk-run` and has no shared filesystem with the bridge. See `rig-model-28`.
RUN apt-get update \
 && apt-get install -y --no-install-recommends openssh-client \
 && rm -rf /var/lib/apt/lists/*
# tzdata: the owner's time zone (`rigcore.common.clock`, RIG_TZ) is read through `zoneinfo`, which needs the tz tables; the pip package
# is the fallback `zoneinfo` itself reaches for, so an image without /usr/share/zoneinfo still tells time right on the day a clock moves.
RUN pip install --no-cache-dir requests tzdata
COPY bridge.py .
VOLUME /data
CMD ["python", "-u", "bridge.py"]
