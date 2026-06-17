# Используем более стабильный базовый образ
FROM node:20 AS build

# Устанавливаем рабочую директорию
WORKDIR /app

# Устанавливаем переменные окружения для Node.js
# Увеличиваем лимит памяти для Node.js до 4GB
ENV NODE_OPTIONS="--max-old-space-size=4096"
ENV CI=true

# Параметры сборки (будут прокинуты из GitHub Secrets через docker build args)
ARG REACT_APP_SITE
ARG REACT_APP_STRIPE_PUBLISHABLE_KEY
ARG REACT_APP_ENV
ARG REACT_APP_TG_ANALYTICS_TOKEN
ARG REACT_APP_TG_ANALYTICS_API_TOKEN
ARG REACT_APP_TG_ANALYTICS_APP_NAME
ARG REACT_APP_BOT_URL
ARG REACT_APP_SUPPORT_EMAIL
ARG REACT_APP_SUPPORT_TELEGRAM

# Экспортируем их в окружение сборки (React читает REACT_APP_* на этапе build)
ENV REACT_APP_SITE=${REACT_APP_SITE}
ENV REACT_APP_STRIPE_PUBLISHABLE_KEY=${REACT_APP_STRIPE_PUBLISHABLE_KEY}
ENV REACT_APP_ENV=${REACT_APP_ENV}
ENV REACT_APP_TG_ANALYTICS_TOKEN=${REACT_APP_TG_ANALYTICS_TOKEN}
ENV REACT_APP_TG_ANALYTICS_API_TOKEN=${REACT_APP_TG_ANALYTICS_API_TOKEN}
ENV REACT_APP_TG_ANALYTICS_APP_NAME=${REACT_APP_TG_ANALYTICS_APP_NAME}
ENV REACT_APP_BOT_URL=${REACT_APP_BOT_URL}
ENV REACT_APP_SUPPORT_EMAIL=${REACT_APP_SUPPORT_EMAIL}
ENV REACT_APP_SUPPORT_TELEGRAM=${REACT_APP_SUPPORT_TELEGRAM}

# Копируем файлы package.json для установки зависимостей
COPY package.json package-lock.json ./

# Устанавливаем зависимости, используя кэш npm
# Используем npm install для Docker, чтобы автоматически обновить lock файл
RUN npm install --legacy-peer-deps

# Копируем остальные файлы приложения
COPY . .

# Собираем приложение для production
# Используем build:docker для избежания проблем с react-snap в контейнере
RUN npm run build:docker

# Второй этап: используем Nginx для раздачи статики
FROM nginx:1.25-alpine

# Копируем собранные файлы из первого этапа
COPY --from=build /app/build /usr/share/nginx/html

# Копируем конфигурацию Nginx
COPY nginx.conf /etc/nginx/conf.d/default.conf

# Открываем порт
EXPOSE 6000

# Запускаем Nginx
CMD ["nginx", "-g", "daemon off;"]
