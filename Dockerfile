# syntax=docker/dockerfile:1

##########  Etapa de build  ##########
FROM node:22-alpine AS build
WORKDIR /app

# pnpm vía corepack (usa la versión fijada en package.json -> packageManager)
RUN corepack enable

# Instalar dependencias primero (capa cacheable mientras no cambien los manifiestos)
COPY package.json pnpm-lock.yaml pnpm-workspace.yaml ./
RUN pnpm install --frozen-lockfile

# Copiar el resto y compilar el SPA -> /app/dist
COPY . .
RUN pnpm build

##########  Etapa de runtime  ##########
FROM nginx:1.27-alpine AS runtime

# Config de nginx: routing de SPA + puerto dinámico (Railway define $PORT)
COPY nginx.conf /etc/nginx/templates/default.conf.template

# Estáticos compilados
COPY --from=build /app/dist /usr/share/nginx/html

# Fallback para `docker run` local; en Railway se sobrescribe con su PORT
ENV PORT=8080
EXPOSE 8080

# El entrypoint de la imagen nginx procesa la plantilla (envsubst) y luego arranca
CMD ["nginx", "-g", "daemon off;"]
