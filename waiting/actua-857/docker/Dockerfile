# Reads the budgets of an Actual server with Actual's own package: the server itself keeps only budget files and sync messages.
FROM node:22-slim@sha256:c88745c2d38bc82ba20d2bdfdb18423b1d2b8968dbcfc6dbae140044ed14b31e
WORKDIR /reader
RUN npm init -y >/dev/null && npm install --no-audit --no-fund --omit=dev @actual-app/api@26.9.0
COPY reader.js /reader/reader.js
CMD ["node", "/reader/reader.js"]
