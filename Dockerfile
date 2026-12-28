FROM debian:bookworm-slim

ARG AUKAI_CORE_REPO=https://github.com/whitesnowland/aukai-core.git
ARG AUKAI_CORE_REF=v0.1.0

ENV DEBIAN_FRONTEND=noninteractive \
    AUKAI_DATA_DIR=/home/aukai/assistant \
    AUKAI_INIT_SCRIPT=/opt/aukai/scripts/init-assistant.sh \
    AUKAI_RUNTIME_SKILLS_DIR=/opt/aukai/runtime-skills \
    AUKAI_PORT=47821

RUN apt-get update \
  && apt-get install -y --no-install-recommends \
    bash \
    ca-certificates \
    curl \
    git \
    python3 \
  && rm -rf /var/lib/apt/lists/*

# Instala o Antigravity CLI (agy) e expoe em /usr/local/bin para nao ser
# encoberto pela montagem do volume nomeado em /home/aukai.
RUN curl -fsSL https://antigravity.google/cli/install.sh | bash \
  && if [ -x /root/.local/bin/agy ] && [ ! -e /usr/local/bin/agy ]; then \
       mv /root/.local/bin/agy /usr/local/bin/agy; \
     fi \
  && chmod 755 /usr/local/bin/agy \
  && agy --version

RUN useradd --create-home --shell /bin/bash --uid 1000 aukai \
  && mkdir -p /opt/aukai/scripts /opt/aukai/server /home/aukai/assistant \
  && chown -R aukai:aukai /home/aukai

# Consome o nucleo agnostico aukai-core pela referencia configurada (tag ou branch)
RUN git clone --depth 1 --branch "${AUKAI_CORE_REF}" "${AUKAI_CORE_REPO}" /tmp/aukai-core \
  && cp -R /tmp/aukai-core/assistant /opt/aukai/assistant \
  && cp /tmp/aukai-core/scripts/init-assistant.sh /opt/aukai/scripts/init-assistant.sh \
  && rm -rf /tmp/aukai-core

COPY skills/ /opt/aukai/runtime-skills/
COPY server/ /opt/aukai/server/
COPY scripts/aukai-server.sh /usr/local/bin/aukai-server
COPY entrypoint.sh /usr/local/bin/aukai-entrypoint.sh

RUN chmod 755 \
    /opt/aukai/scripts/init-assistant.sh \
    /usr/local/bin/aukai-server \
    /usr/local/bin/aukai-entrypoint.sh

USER aukai
WORKDIR /home/aukai/assistant

ENTRYPOINT ["/usr/local/bin/aukai-entrypoint.sh"]
CMD ["agy"]
