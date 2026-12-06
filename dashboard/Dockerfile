FROM node:22-alpine AS build
WORKDIR /app
COPY package*.json ./
RUN npm ci
COPY . .
# next.config.js bakes the proxy target in at build time
ARG OPS_URL=http://ops-brain:9000
ENV OPS_URL=$OPS_URL
RUN npx next build

FROM node:22-alpine
WORKDIR /app
ENV NODE_ENV=production
COPY --from=build /app ./
CMD ["npx", "next", "start", "-p", "3000"]
