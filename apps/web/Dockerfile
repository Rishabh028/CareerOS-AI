FROM public.ecr.aws/docker/library/node:22-alpine AS builder

WORKDIR /app/apps/web
ARG VITE_API_BASE_URL=http://localhost:8000/api/v1
ENV VITE_API_BASE_URL=${VITE_API_BASE_URL}

COPY apps/web/package.json ./
RUN npm install

COPY apps/web /app/apps/web
RUN npm run build

FROM public.ecr.aws/docker/library/nginx:alpine
COPY apps/web/nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=builder /app/apps/web/dist /usr/share/nginx/html

EXPOSE 5173
CMD ["nginx", "-g", "daemon off;"]
