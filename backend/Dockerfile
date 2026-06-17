FROM python:3.12

ENV TZ=Europe/Moscow

# Настраиваем временную зону
RUN ln -snf /usr/share/zoneinfo/$TZ /etc/localtime && echo $TZ > /etc/timezone

# Устанавливаем зависимости системы включая D-Bus для исправления ошибок
RUN apt-get update && apt-get install -y \
    wget \
    gnupg \
    ca-certificates \
    fonts-liberation \
    fonts-unifont \
    libasound2 \
    libatk-bridge2.0-0 \
    libatk1.0-0 \
    libatspi2.0-0 \
    libcairo2 \
    libcups2 \
    libdbus-1-3 \
    libdrm2 \
    libfontconfig1 \
    libgbm1 \
    libgdk-pixbuf-2.0-0 \
    libgtk-3-0 \
    libgtk-4-1 \
    libnspr4 \
    libnss3 \
    libpango-1.0-0 \
    libx11-6 \
    libxcomposite1 \
    libxdamage1 \
    libxext6 \
    libxfixes3 \
    libxrandr2 \
    libxss1 \
    libxtst6 \
    xvfb \
    dbus \
    dbus-x11 \
    && rm -rf /var/lib/apt/lists/*

# Создаем директорию для D-Bus и настраиваем права доступа
RUN mkdir -p /var/run/dbus && \
    dbus-uuidgen > /etc/machine-id && \
    ln -sf /etc/machine-id /var/lib/dbus/machine-id

# Устанавливаем переменные окружения для исправления D-Bus ошибок
ENV DBUS_SESSION_BUS_ADDRESS="unix:path=/var/run/dbus/system_bus_socket"
ENV DISPLAY=:99
ENV XVFB_WIDTH=1280
ENV XVFB_HEIGHT=720
ENV XVFB_DEPTH=24
ENV PLAYWRIGHT_BROWSERS_PATH=/ms-playwright

# Устанавливаем рабочую директорию для установки зависимостей
WORKDIR /instastorybot

# Копируем файл requirements.txt в рабочую директорию
COPY requirements.txt .

# Устанавливаем зависимости из requirements.txt
RUN pip install --no-cache-dir -r requirements.txt

# Устанавливаем Playwright браузеры
RUN playwright install chromium

# Копируем исходный код приложения
COPY . .

# Создаем скрипт запуска для инициализации D-Bus (как root)
RUN echo '#!/bin/bash\n\
# Запускаем D-Bus сервис\n\
service dbus start\n\
# Запускаем Xvfb для headless режима\n\
Xvfb :99 -screen 0 ${XVFB_WIDTH}x${XVFB_HEIGHT}x${XVFB_DEPTH} &\n\
# Запускаем основное приложение\n\
exec "$@"' > /start.sh && chmod +x /start.sh

# Устанавливаем точку входа (остаемся как root для запуска D-Bus)
ENTRYPOINT ["/start.sh"]

CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "5001"]
