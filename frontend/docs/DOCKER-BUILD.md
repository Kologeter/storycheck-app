# Docker Build Guide

## Проблемы сборки и их решения

### 1. ESLint предупреждения

**Проблема:** Неиспользуемые импорты вызывают предупреждения ESLint
**Решение:** Удалены неиспользуемые импорты из:
- `src/App.jsx` - Row, Col, Title, Text
- `src/components/Contacts.jsx` - HomeOutlined
- `src/components/Home.jsx` - showSubscribeModal функция

### 2. React-snap ошибки в Docker

**Проблема:** react-snap не может запустить Chrome в Docker контейнере
```
Error: Failed to launch chrome! spawn /node_modules/react-snap/node_modules/puppeteer/.local-chromium/linux-686378/chrome-linux/chrome ENOENT
```

**Решения:**

#### Вариант 1: Быстрая сборка без react-snap (рекомендуется для Docker)
```bash
# Используйте обычный Dockerfile с build:docker
docker build -t storycheck-app .
```

#### Вариант 2: Полная сборка с react-snap
```bash
# Используйте Dockerfile.full с установкой Chrome
docker build -f Dockerfile.full -t storycheck-app-full .
```

## Доступные скрипты сборки

### `npm run build`
- Обычная сборка для локальной разработки
- Включает react-snap для пререндеринга
- Требует Chrome/Chromium

### `npm run build:docker`
- Оптимизированная сборка для Docker
- Без react-snap (избегает проблем с Chrome)
- Включает генерацию sitemap
- Быстрая сборка

## Конфигурация react-snap

Добавлены параметры для работы в Docker:
```json
{
  "puppeteerArgs": [
    "--no-sandbox",
    "--disable-setuid-sandbox",
    "--disable-dev-shm-usage",
    "--disable-accelerated-2d-canvas",
    "--no-first-run",
    "--no-zygote",
    "--single-process",
    "--disable-gpu"
  ]
}
```

## Рекомендации

### Для продакшена
- Используйте `Dockerfile` с `build:docker` для быстрой сборки
- SEO-теги и мета-данные работают без react-snap
- Sitemap генерируется автоматически

### Для максимального SEO
- Используйте `Dockerfile.full` с полным react-snap
- Требует больше времени на сборку
- Генерирует статические HTML файлы

## Команды Docker

```bash
# Быстрая сборка (рекомендуется)
docker build -t storycheck-app .

# Полная сборка с react-snap
docker build -f Dockerfile.full -t storycheck-app-full .

# Запуск контейнера
docker run -p 6000:6000 storycheck-app
```

## Оптимизация

- Добавлен `.dockerignore` для исключения ненужных файлов
- Используется multi-stage build для уменьшения размера образа
- Nginx для статической раздачи файлов 
