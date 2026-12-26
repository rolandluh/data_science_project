# Login server of the hosted app (docker-compose.yml, service "auth"). Guide: docs/security/setup.md
FROM node:24-alpine
ENV NODE_ENV=production
WORKDIR /srv/server
COPY package.json package-lock.json ./
RUN npm ci --omit=dev --ignore-scripts
COPY src/ src/
COPY public/ public/
# Run as a normal user; the folders with the accounts and their backups belong to it
RUN mkdir -p /accounts /backups && chown node:node /accounts /backups
USER node
EXPOSE 3000
CMD ["node", "src/index.js"]
