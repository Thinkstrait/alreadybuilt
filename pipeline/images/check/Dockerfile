# Browser that looks at a started application. Shares the application's isolated network and nothing else.
FROM mcr.microsoft.com/playwright:v1.56.0-noble
WORKDIR /opt/check
RUN --mount=type=secret,id=ca \
    if [ -s /run/secrets/ca ]; then export NODE_EXTRA_CA_CERTS=/run/secrets/ca; fi; \
    npm install --no-fund --no-audit playwright@1.56.0
COPY check.mjs .
USER pwuser
