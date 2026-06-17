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

-- 5. Активность по дням недели (последние 4 недели)
SELECT 
    DAYNAME(last_activity) as day_of_week,
    DAYOFWEEK(last_activity) as day_number,
    COUNT(*) as total_activities,
    COUNT(DISTINCT telegram_id) as unique_users,
    ROUND(AVG(COUNT(*)) OVER(), 2) as avg_per_day
FROM users 
WHERE last_activity >= DATE_SUB(NOW(), INTERVAL 28 DAY)
GROUP BY DAYOFWEEK(last_activity), DAYNAME(last_activity)
ORDER BY day_number;

-- =============================================================================
-- ПОЛЬЗОВАТЕЛИ И СЕГМЕНТАЦИЯ
-- =============================================================================

-- 6. Топ-10 самых активных пользователей
SELECT 
    telegram_id,
    username,
    first_name,
    last_name,
    last_activity,
    created_at,
    DATEDIFF(NOW(), created_at) as days_registered,
    CASE 
        WHEN last_activity >= DATE_SUB(NOW(), INTERVAL 1 DAY) THEN 'Очень активен'
        WHEN last_activity >= DATE_SUB(NOW(), INTERVAL 7 DAY) THEN 'Активен'
        WHEN last_activity >= DATE_SUB(NOW(), INTERVAL 30 DAY) THEN 'Умеренно активен'
        ELSE 'Неактивен'
    END as activity_status
FROM users 
WHERE last_activity IS NOT NULL
ORDER BY last_activity DESC
LIMIT 10;

-- 7. Неактивные пользователи (более 30 дней)
SELECT 
    telegram_id,
    username,
    first_name,
    last_name,
    last_activity,
    created_at,
    CASE 
        WHEN last_activity IS NULL THEN DATEDIFF(NOW(), created_at)
        ELSE DATEDIFF(NOW(), last_activity)
    END as days_inactive
FROM users 
WHERE last_activity < DATE_SUB(NOW(), INTERVAL 30 DAY)
   OR last_activity IS NULL
ORDER BY days_inactive DESC;

-- 8. Сегментация пользователей по активности
SELECT 
    activity_segment,
    COUNT(*) as user_count,
    ROUND(COUNT(*) * 100.0 / SUM(COUNT(*)) OVER(), 2) as percentage
FROM (
    SELECT 
        telegram_id,
        CASE 
            WHEN last_activity IS NULL THEN 'Никогда не активен'
            WHEN last_activity >= DATE_SUB(NOW(), INTERVAL 1 DAY) THEN 'Очень активен (24ч)'
            WHEN last_activity >= DATE_SUB(NOW(), INTERVAL 7 DAY) THEN 'Активен (7д)'
            WHEN last_activity >= DATE_SUB(NOW(), INTERVAL 30 DAY) THEN 'Умеренно активен (30д)'
            ELSE 'Неактивен (>30д)'
        END as activity_segment
    FROM users
) as segmented
GROUP BY activity_segment
ORDER BY user_count DESC;

-- =============================================================================
-- RETENTION АНАЛИЗ
-- =============================================================================

-- 9. Общий retention (пользователи которые вернулись после регистрации)
SELECT 
    COUNT(DISTINCT CASE WHEN last_activity > created_at THEN telegram_id END) as returning_users,
    COUNT(*) as total_users,
    ROUND(
        COUNT(DISTINCT CASE WHEN last_activity > created_at THEN telegram_id END) * 100.0 / COUNT(*), 
        2
    ) as retention_percentage
FROM users 
WHERE created_at >= DATE_SUB(NOW(), INTERVAL 30 DAY);

-- 10. Retention по когортам (по неделям регистрации)
SELECT 
    DATE_FORMAT(created_at, '%Y-%u') as registration_week,
    COUNT(*) as registered_users,
    COUNT(CASE WHEN last_activity > created_at THEN 1 END) as returned_users,
    ROUND(
        COUNT(CASE WHEN last_activity > created_at THEN 1 END) * 100.0 / COUNT(*),
        2
    ) as retention_rate
FROM users 
WHERE created_at >= DATE_SUB(NOW(), INTERVAL 12 WEEK)
GROUP BY DATE_FORMAT(created_at, '%Y-%u')
ORDER BY registration_week DESC;

-- 11. Day 1, Day 7, Day 30 retention
SELECT 
    'Day 1' as retention_period,
    COUNT(*) as total_users,
    COUNT(CASE WHEN last_activity >= DATE_ADD(created_at, INTERVAL 1 DAY) THEN 1 END) as retained_users,
    ROUND(
        COUNT(CASE WHEN last_activity >= DATE_ADD(created_at, INTERVAL 1 DAY) THEN 1 END) * 100.0 / COUNT(*),
        2
    ) as retention_rate
FROM users 
WHERE created_at <= DATE_SUB(NOW(), INTERVAL 1 DAY)
  AND created_at >= DATE_SUB(NOW(), INTERVAL 30 DAY)

UNION ALL

SELECT 
    'Day 7' as retention_period,
    COUNT(*) as total_users,
    COUNT(CASE WHEN last_activity >= DATE_ADD(created_at, INTERVAL 7 DAY) THEN 1 END) as retained_users,
    ROUND(
        COUNT(CASE WHEN last_activity >= DATE_ADD(created_at, INTERVAL 7 DAY) THEN 1 END) * 100.0 / COUNT(*),
        2
    ) as retention_rate
FROM users 
WHERE created_at <= DATE_SUB(NOW(), INTERVAL 7 DAY)
  AND created_at >= DATE_SUB(NOW(), INTERVAL 30 DAY)

UNION ALL

SELECT 
    'Day 30' as retention_period,
    COUNT(*) as total_users,
    COUNT(CASE WHEN last_activity >= DATE_ADD(created_at, INTERVAL 30 DAY) THEN 1 END) as retained_users,
    ROUND(
        COUNT(CASE WHEN last_activity >= DATE_ADD(created_at, INTERVAL 30 DAY) THEN 1 END) * 100.0 / COUNT(*),
        2
    ) as retention_rate
FROM users 
WHERE created_at <= DATE_SUB(NOW(), INTERVAL 30 DAY)
  AND created_at >= DATE_SUB(NOW(), INTERVAL 60 DAY);

-- =============================================================================
-- СТРАНОВАЯ И ЯЗЫКОВАЯ АНАЛИТИКА
-- =============================================================================

-- 12. Активность по странам
SELECT 
    COALESCE(country_code, 'Unknown') as country,
    COUNT(*) as total_users,
    COUNT(CASE WHEN last_activity >= DATE_SUB(NOW(), INTERVAL 7 DAY) THEN 1 END) as active_7d,
    COUNT(CASE WHEN last_activity >= DATE_SUB(NOW(), INTERVAL 30 DAY) THEN 1 END) as active_30d,
    ROUND(
        COUNT(CASE WHEN last_activity >= DATE_SUB(NOW(), INTERVAL 7 DAY) THEN 1 END) * 100.0 / COUNT(*),
        2
    ) as activity_rate_7d
FROM users 
GROUP BY country_code
ORDER BY total_users DESC;

-- 13. Активность по языкам
SELECT 
    COALESCE(language_code, 'Unknown') as language,
    COUNT(*) as total_users,
    COUNT(CASE WHEN last_activity >= DATE_SUB(NOW(), INTERVAL 7 DAY) THEN 1 END) as active_7d,
    ROUND(
        COUNT(CASE WHEN last_activity >= DATE_SUB(NOW(), INTERVAL 7 DAY) THEN 1 END) * 100.0 / COUNT(*),
        2
    ) as activity_rate_7d
FROM users 
GROUP BY language_code
ORDER BY total_users DESC;

-- =============================================================================
-- ПОДПИСКИ И АКТИВНОСТЬ
-- =============================================================================

-- 14. Активность пользователей с подписками vs без
SELECT 
    CASE 
        WHEN subscription IS NOT NULL AND subscription > NOW() THEN 'Активная подписка'
        WHEN subscription IS NOT NULL AND subscription <= NOW() THEN 'Истекшая подписка'
        ELSE 'Без подписки'
    END as subscription_status,
    COUNT(*) as total_users,
    COUNT(CASE WHEN last_activity >= DATE_SUB(NOW(), INTERVAL 7 DAY) THEN 1 END) as active_7d,
    COUNT(CASE WHEN last_activity >= DATE_SUB(NOW(), INTERVAL 30 DAY) THEN 1 END) as active_30d,
    ROUND(
        COUNT(CASE WHEN last_activity >= DATE_SUB(NOW(), INTERVAL 7 DAY) THEN 1 END) * 100.0 / COUNT(*),
        2
    ) as activity_rate_7d
FROM users 
GROUP BY 
    CASE 
        WHEN subscription IS NOT NULL AND subscription > NOW() THEN 'Активная подписка'
        WHEN subscription IS NOT NULL AND subscription <= NOW() THEN 'Истекшая подписка'
        ELSE 'Без подписки'
    END
ORDER BY total_users DESC;

-- 15. Активность пользователей с уведомлениями vs без
SELECT 
    CASE WHEN notify = 1 THEN 'Уведомления включены' ELSE 'Уведомления выключены' END as notification_status,
    COUNT(*) as total_users,
    COUNT(CASE WHEN last_activity >= DATE_SUB(NOW(), INTERVAL 7 DAY) THEN 1 END) as active_7d,
    ROUND(
        COUNT(CASE WHEN last_activity >= DATE_SUB(NOW(), INTERVAL 7 DAY) THEN 1 END) * 100.0 / COUNT(*),
        2
    ) as activity_rate_7d
FROM users 
GROUP BY notify
ORDER BY total_users DESC;

-- =============================================================================
-- ЧУРН АНАЛИЗ
-- =============================================================================

-- 16. Потенциальные churned пользователи (неактивны более 14 дней)
SELECT 
    'Churn Risk High (>30 дней)' as churn_risk,
    COUNT(*) as user_count
FROM users 
WHERE last_activity < DATE_SUB(NOW(), INTERVAL 30 DAY)
   OR (last_activity IS NULL AND created_at < DATE_SUB(NOW(), INTERVAL 30 DAY))

UNION ALL

SELECT 
    'Churn Risk Medium (14-30 дней)' as churn_risk,
    COUNT(*) as user_count
FROM users 
WHERE last_activity BETWEEN DATE_SUB(NOW(), INTERVAL 30 DAY) AND DATE_SUB(NOW(), INTERVAL 14 DAY)

UNION ALL

SELECT 
    'Churn Risk Low (7-14 дней)' as churn_risk,
    COUNT(*) as user_count
FROM users 
WHERE last_activity BETWEEN DATE_SUB(NOW(), INTERVAL 14 DAY) AND DATE_SUB(NOW(), INTERVAL 7 DAY)

UNION ALL

SELECT 
    'Active (< 7 дней)' as churn_risk,
    COUNT(*) as user_count
FROM users 
WHERE last_activity >= DATE_SUB(NOW(), INTERVAL 7 DAY);

-- =============================================================================
-- ВРЕМЯ ЖИЗНИ ПОЛЬЗОВАТЕЛЕЙ
-- =============================================================================

-- 17. Распределение времени жизни пользователей
SELECT 
    CASE 
        WHEN days_since_first_activity <= 1 THEN '0-1 день'
        WHEN days_since_first_activity <= 7 THEN '2-7 дней'
        WHEN days_since_first_activity <= 30 THEN '8-30 дней'
        WHEN days_since_first_activity <= 90 THEN '31-90 дней'
        WHEN days_since_first_activity <= 365 THEN '91-365 дней'
        ELSE '> 1 года'
    END as lifetime_segment,
    COUNT(*) as user_count,
    ROUND(COUNT(*) * 100.0 / SUM(COUNT(*)) OVER(), 2) as percentage
FROM (
    SELECT 
        telegram_id,
        DATEDIFF(
            COALESCE(last_activity, NOW()), 
            created_at
        ) as days_since_first_activity
    FROM users 
    WHERE created_at IS NOT NULL
) as lifetime_data
GROUP BY 
    CASE 
        WHEN days_since_first_activity <= 1 THEN '0-1 день'
        WHEN days_since_first_activity <= 7 THEN '2-7 дней'
        WHEN days_since_first_activity <= 30 THEN '8-30 дней'
        WHEN days_since_first_activity <= 90 THEN '31-90 дней'
        WHEN days_since_first_activity <= 365 THEN '91-365 дней'
        ELSE '> 1 года'
    END
ORDER BY user_count DESC;

-- =============================================================================
-- ПОЛЕЗНЫЕ ИНДЕКСЫ ДЛЯ ОПТИМИЗАЦИИ
-- =============================================================================

-- Создание индексов для ускорения аналитических запросов
-- Выполните эти команды для оптимизации производительности:

/*
CREATE INDEX idx_users_last_activity ON users(last_activity);
CREATE INDEX idx_users_created_at ON users(created_at);
CREATE INDEX idx_users_subscription ON users(subscription);
CREATE INDEX idx_users_notify ON users(notify);
CREATE INDEX idx_users_country_code ON users(country_code);
CREATE INDEX idx_users_language_code ON users(language_code);
CREATE INDEX idx_users_activity_country ON users(last_activity, country_code);
CREATE INDEX idx_users_activity_subscription ON users(last_activity, subscription);
*/

-- =============================================================================
-- МОНИТОРИНГ РЕАЛЬНОГО ВРЕМЕНИ
-- =============================================================================

-- 18. Активность в реальном времени (последние 5 минут)
SELECT 
    COUNT(*) as active_users_5min,
    COUNT(DISTINCT country_code) as countries_5min
FROM users 
WHERE last_activity >= DATE_SUB(NOW(), INTERVAL 5 MINUTE);

-- 19. Почасовая активность за сегодня
SELECT 
    HOUR(NOW()) as current_hour,
    COUNT(CASE WHEN HOUR(last_activity) = HOUR(NOW()) AND DATE(last_activity) = CURDATE() THEN 1 END) as current_hour_active,
    COUNT(CASE WHEN DATE(last_activity) = CURDATE() THEN 1 END) as today_total_active
FROM users;

-- 20. Еженедельная сводка
SELECT 
    WEEK(NOW()) as current_week,
    COUNT(CASE WHEN last_activity >= DATE_SUB(NOW(), INTERVAL 7 DAY) THEN 1 END) as week_active,
    COUNT(CASE WHEN created_at >= DATE_SUB(NOW(), INTERVAL 7 DAY) THEN 1 END) as week_new_users,
    COUNT(CASE 
        WHEN last_activity >= DATE_SUB(NOW(), INTERVAL 7 DAY) 
        AND created_at >= DATE_SUB(NOW(), INTERVAL 7 DAY) 
        THEN 1 
    END) as week_new_and_active
FROM users; 