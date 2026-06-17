-- Аналитические запросы для трекинга активности пользователей
-- Instagram Story Bot - User Activity Analytics

-- =============================================================================
-- БАЗОВАЯ СТАТИСТИКА
-- =============================================================================

-- 1. Общая статистика пользователей
SELECT 
    COUNT(*) as total_users,
    COUNT(last_activity) as users_with_activity,
    COUNT(*) - COUNT(last_activity) as users_without_activity,
    ROUND(COUNT(last_activity) * 100.0 / COUNT(*), 2) as activity_percentage
FROM users;

-- 2. Активность за последние периоды
SELECT 
    'Последний час' as period,
    COUNT(*) as active_users
FROM users 
WHERE last_activity >= DATE_SUB(NOW(), INTERVAL 1 HOUR)

UNION ALL

SELECT 
    'Последние 24 часа' as period,
    COUNT(*) as active_users
FROM users 
WHERE last_activity >= DATE_SUB(NOW(), INTERVAL 1 DAY)

UNION ALL

SELECT 
    'Последние 7 дней' as period,
    COUNT(*) as active_users
FROM users 
WHERE last_activity >= DATE_SUB(NOW(), INTERVAL 7 DAY)

UNION ALL

SELECT 
    'Последние 30 дней' as period,
    COUNT(*) as active_users
FROM users 
WHERE last_activity >= DATE_SUB(NOW(), INTERVAL 30 DAY);

-- =============================================================================
-- АНАЛИЗ АКТИВНОСТИ ПО ВРЕМЕНИ
-- =============================================================================

-- 3. Активность по часам сегодня
SELECT 
    HOUR(last_activity) as hour,
    COUNT(*) as active_users
FROM users 
WHERE DATE(last_activity) = CURDATE()
GROUP BY HOUR(last_activity)
ORDER BY hour;

-- 4. Активность по дням последние 30 дней
SELECT 
    DATE(last_activity) as activity_date,
    COUNT(*) as active_users,
    COUNT(DISTINCT telegram_id) as unique_users
FROM users 
WHERE last_activity >= DATE_SUB(NOW(), INTERVAL 30 DAY)
GROUP BY DATE(last_activity)
ORDER BY activity_date DESC;

-- =============================================================================
-- ПОЛЕЗНЫЕ ИНДЕКСЫ ДЛЯ ОПТИМИЗАЦИИ
-- =============================================================================

-- Создание индексов для ускорения аналитических запросов:
-- CREATE INDEX idx_users_last_activity ON users(last_activity);
-- CREATE INDEX idx_users_created_at ON users(created_at);
-- CREATE INDEX idx_users_activity_country ON users(last_activity, country_code); 