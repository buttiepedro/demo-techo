# syntax=docker/dockerfile:1

##########  Etapa de build  ##########
FROM node:22-alpine AS build
WORKDIR /app

RUN corepack enable

COPY package.json pnpm-lock.yaml pnpm-workspace.yaml ./
RUN pnpm install --frozen-lockfile

COPY . .
RUN pnpm build

##########  Etapa de runtime  ##########
FROM nginx:1.27-alpine AS runtime

COPY nginx.conf /etc/nginx/templates/default.conf.template
COPY --from=build /app/dist /usr/share/nginx/html

ENV PORT=80 BACKEND_HOST=backend BACKEND_PORT=5000 NGINX_ENTRYPOINT_LOCAL_RESOLVERS=1
EXPOSE 80

CMD ["nginx", "-g", "daemon off;"]
