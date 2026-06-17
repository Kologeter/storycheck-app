import React, { useState, useEffect, useCallback, useRef } from 'react';
import {
    Layout,
    Menu,
    Input,
    Button,
    Typography,
    Divider,
    Row,
    Col,
    Card,
    message,
    Skeleton,
    Avatar,
    Switch,
    Dropdown,
    Modal,
    Watermark
} from 'antd';
import { SearchOutlined, DownOutlined, CloseOutlined, DownloadOutlined } from '@ant-design/icons';
import { useTranslation, Trans } from 'react-i18next';
import { Helmet } from 'react-helmet-async';
import TelegramIcon from '../assets/svg/telegram-svgrepo-com.svg';
import { SITE_BASE, BOT_URL } from '../config';

// Утилиты
import logger from '../utils/logger';
import { trackUserSearch, trackStoryView, trackDownload } from '../utils/tgAnalytics';

const { Content } = Layout;
const { Title, Text, Link } = Typography;
const site = SITE_BASE;

// CSS стили для тонкой анимации текста уведомлений
const shimmerStyles = `
@keyframes smoothShimmer {
    0% {
        background-position: -200% 50%;
        opacity: 0.8;
    }
    50% {
        opacity: 1;
    }
    100% {
        background-position: 200% 50%;
        opacity: 0.8;
    }
}

.notification-text {
    background: linear-gradient(
        90deg,
        var(--tg-theme-text-color) 0%,
        var(--tg-theme-text-color) 30%,
        var(--tg-theme-link-color) 40%,
        var(--tg-theme-button-color) 50%,
        var(--tg-theme-link-color) 60%,
        var(--tg-theme-text-color) 70%,
        var(--tg-theme-text-color) 100%
    );
    background-size: 400% 100%;
    background-clip: text;
    -webkit-background-clip: text;
    -webkit-text-fill-color: transparent;
    animation: smoothShimmer 8s ease-in-out infinite;
    font-weight: 500;
    transition: all 0.6s cubic-bezier(0.4, 0, 0.2, 1);
    will-change: background-position, opacity;
}

.notification-text:hover {
    animation-play-state: paused;
}
`;

// Добавляем стили в head документа
if (typeof document !== 'undefined' && !document.getElementById('shimmer-styles')) {
    const style = document.createElement('style');
    style.id = 'shimmer-styles';
    style.textContent = shimmerStyles;
    document.head.appendChild(style);
}

// Функция для извлечения username из строки (URL или обычного ника)
function getUsernameFromSearch(search) {
    try {
        const url = new URL(search);
        const parts = url.pathname.split('/').filter(Boolean);
        if (parts.length > 0) {
            return parts[0];
        }
        return search;
    } catch (error) {
        return search;
    }
}

function UserProfile({ userInfo, highlights, userId }) {
    const { t } = useTranslation();
    const [detailItems, setDetailItems] = useState([]);
    const [showAllHighlights, setShowAllHighlights] = useState(false);
    
    // Log detailItems changes
    useEffect(() => {
        console.log('🔄 detailItems updated:', detailItems);
    }, [detailItems]);

    const handleReq = async (currentUserId, highlight_id, username) => {
        console.log('🚀 handleReq called with:', { currentUserId, highlight_id, username });
        
        // Проверяем, что currentUserId валиден
        if (!currentUserId) {
            console.error('❌ currentUserId is missing or invalid:', currentUserId);
            return;
        }
        
        try {
            const requestBody = {
                user_id: currentUserId,
                highlight_id: highlight_id,
                username: username
            };
            
            console.log('📤 Sending request with:', requestBody);
            
            console.log('📤 Sending request to /api/detail endpoint...');
            
            // Track retries
            let retryCount = 0;
            const maxRetries = 3;
            let response;
            
            while (retryCount < maxRetries) {
                try {
                    response = await fetch(`${site}/api/detail`, {
                        method: 'POST',
                        headers: {
                            'Content-Type': 'application/json'
                        },
                        body: JSON.stringify(requestBody),
                        // Add a timeout to prevent long-hanging requests
                        signal: AbortSignal.timeout(15000) // 15 seconds timeout
                    });
                    
                    if (response.ok) {
                        console.log('✅ Detail request successful on attempt', retryCount + 1);
                        break; // Exit the retry loop if successful
                    } else {
                        const errorText = await response.text();
                        console.error(`❌ Server response error (attempt ${retryCount + 1}/${maxRetries}):`, response.status, errorText);
                        
                        // If we've reached max retries, throw the error
                        if (retryCount === maxRetries - 1) {
                            throw new Error(`HTTP ${response.status}: ${errorText}`);
                        }
                        
                        // Wait before retrying (exponential backoff)
                        const backoffTime = Math.min(1000 * Math.pow(2, retryCount), 5000);
                        console.log(`⏱️ Retrying in ${backoffTime}ms...`);
                        await new Promise(resolve => setTimeout(resolve, backoffTime));
                    }
                } catch (fetchError) {
                    console.error(`❌ Fetch error (attempt ${retryCount + 1}/${maxRetries}):`, fetchError);
                    
                    // If we've reached max retries, re-throw the error
                    if (retryCount === maxRetries - 1) {
                        throw fetchError;
                    }
                    
                    // Wait before retrying
                    const backoffTime = Math.min(1000 * Math.pow(2, retryCount), 5000);
                    console.log(`⏱️ Retrying in ${backoffTime}ms...`);
                    await new Promise(resolve => setTimeout(resolve, backoffTime));
                }
                
                retryCount++;
            }
            
            // At this point, either response is defined and ok, or we've thrown an error
            
            console.log('✅ Response received with status:', response.status);
            
            let data;
            let items = [];
            
            try {
                const rawResponse = await response.text();
                console.log('📦 Raw response preview:', rawResponse.substring(0, 200) + (rawResponse.length > 200 ? '...' : ''));
                
                try {
                    data = JSON.parse(rawResponse);
                    console.log('🔍 Parsed response data structure:', Object.keys(data));
                    
                    // Check if data contains 'items' array directly or within a response structure
                    items = data.items || (data.response && data.response.items) || [];
                    
                    if (items && items.length > 0) {
                        console.log(`📊 Found ${items.length} items in the response`);
                        logger.log(t('error.receivedDetails'), items);
                        setDetailItems(items);
                    } else {
                        console.warn('⚠️ No items found in response:', data);
                        // Still set empty array to clear any previous items
                        setDetailItems([]);
                        
                        // Show a user-friendly message
                        if (window.antd && window.antd.message) {
                            window.antd.message.info({
                                content: <span>{t('userProfile.noHighlightsAvailable')}</span>,
                                duration: 3
                            });
                        }
                    }
                } catch (parseError) {
                    console.error('❌ Failed to parse JSON response:', parseError);
                    console.error('❌ Raw response causing parse error:', rawResponse);
                    
                    // Set empty array to clear any previous items
                    setDetailItems([]);
                    
                    // Show user-friendly error
                    if (window.antd && window.antd.message) {
                        window.antd.message.error({
                            content: <span>{t('error.serverResponseInvalid')}</span>,
                            duration: 3
                        });
                    }
                    
                    throw parseError;
                }
            } catch (error) {
                console.error('❌ Processing response failed:', error);
                logger.error(t('error.processingResponseFailed'), error);
                
                // Set empty array to clear any previous items
                setDetailItems([]);
                
                // Rethrow for the outer catch block
                throw error;
            }
        } catch (error) {
            console.error('❌ Request failed:', error);
            logger.error(t('error.requestError'), error);
            
            // Clear any previous items
            setDetailItems([]);
            
            // Show user-friendly error message based on error type
            let errorMessage = t('error.requestError');
            
            if (error.name === 'AbortError' || error.name === 'TimeoutError') {
                errorMessage = t('error.requestTimeout');
            } else if (error.message && error.message.includes('500')) {
                errorMessage = t('error.serverError');
            } else if (error.message && error.message.includes('404')) {
                errorMessage = t('error.highlightsNotFound');
            } else if (error.message && error.message.includes('429')) {
                errorMessage = t('error.tooManyRequests');
            }
            
            // Show the error message to the user
            if (window.antd && window.antd.message) {
                window.antd.message.error({
                    content: <span>{errorMessage}</span>,
                    duration: 4
                });
            }
        }
    };

    // Определяем, какие элементы показывать: все или только первые 3
    const displayedHighlights =
        showAllHighlights || highlights.length <= 3
            ? highlights
            : highlights.slice(0, 3);

    return (
        <div
            style={{
                padding: '20px',
                borderRadius: '8px',
                textAlign: 'center',
                maxWidth: 400,
                margin: '0 auto'
            }}
        >
            <Avatar
                size={100}
                src={userInfo.profile_pic_url}
                style={{ marginBottom: '16px' }}
            />

            <Title
                level={3}
                style={{ margin: 0, color: 'var(--tg-theme-text-color)' }}
            >
                {userInfo.full_name}
            </Title>
            <Text
                type="secondary"
                style={{ color: 'var(--tg-theme-hint-color)' }}
            >
                @{userInfo.username}
            </Text>

            <Row justify="space-around" style={{ marginTop: '16px' }}>
                <Col>
                    <Title
                        level={4}
                        style={{ margin: 0, color: 'var(--tg-theme-text-color)' }}
                    >
                        {userInfo.posts}
                    </Title>
                    <Text style={{ color: 'var(--tg-theme-hint-color)' }}>
                        {t('userProfile.posts')}
                    </Text>
                </Col>
                <Col>
                    <Title
                        level={4}
                        style={{ margin: 0, color: 'var(--tg-theme-text-color)' }}
                    >
                        {userInfo.followers >= 1000
                            ? (userInfo.followers / 1000).toFixed(1) + 'K'
                            : userInfo.followers}
                    </Title>
                    <Text style={{ color: 'var(--tg-theme-hint-color)' }}>
                        {t('userProfile.followers')}
                    </Text>
                </Col>
                <Col>
                    <Title
                        level={4}
                        style={{ margin: 0, color: 'var(--tg-theme-text-color)' }}
                    >
                        {userInfo.following}
                    </Title>
                    <Text style={{ color: 'var(--tg-theme-hint-color)' }}>
                        {t('userProfile.following')}
                    </Text>
                </Col>
            </Row>

            {highlights && highlights.length > 0 && (
                <>
                    <Divider />
                    <Row gutter={[16, 16]} justify="center">
                        {displayedHighlights.map((item) => (
                            <Col key={item.node.id}>
                                <div style={{ textAlign: 'center' }}>
                                    <Watermark
                                        content="StoryCheck.su"
                                        font={{
                                            fontSize: 10,
                                            fontWeight: 'bold',
                                            color: 'rgba(255, 255, 255, 0.3)'
                                        }}
                                        gap={[50, 50]}
                                        offset={[6, 6]}
                                        style={{ borderRadius: '8px' }}
                                    >
                                        <Avatar
                                            shape="square"
                                            size={64}
                                            src={item.node.cover_media.thumbnail_src}
                                            onClick={() => {
                                                console.log('🔍 Using userId from state:', userId);
                                                console.log('🔍 userInfo for reference:', userInfo);
                                                console.log('🔍 Current userId value:', userId, typeof userId);
                                                handleReq(userId, item.node.id, userInfo.username);
                                            }}
                                            style={{ marginBottom: '8px', cursor: 'pointer' }}
                                        />
                                    </Watermark>
                                    <div
                                        style={{
                                            fontSize: '0.85rem',
                                            fontWeight: 500,
                                            color: 'var(--tg-theme-text-color)'
                                        }}
                                    >
                                        {item.node.title}
                                    </div>
                                </div>
                            </Col>
                        ))}
                        {/* Если элементов больше 3 и список свернут, показываем кнопку "More" */}
                        {!showAllHighlights && highlights.length > 3 && (
                            <Col key="more">
                                <div style={{ textAlign: 'center', marginTop: '16px' }}>
                                    <Button onClick={() => setShowAllHighlights(true)}>
                                        {t('userProfile.moreButton')}
                                    </Button>
                                </div>
                            </Col>
                        )}
                    </Row>
                </>
            )}

            {detailItems && detailItems.length > 0 && (
                <>
                    <Divider />
                    <Title level={4} style={{ color: 'var(--tg-theme-text-color)' }}>
                        {t('userProfile.highlightsTitle')}
                    </Title>
                    <Row gutter={[16, 16]} justify="center">
                        {detailItems.map((item) => (
                            <Col key={item.id}>
                                <Card
                                    hoverable
                                    cover={
                                        <Watermark
                                            content="StoryCheck.su"
                                            font={{
                                                fontSize: 12,
                                                fontWeight: 'bold',
                                                color: 'rgba(255, 255, 255, 0.4)'
                                            }}
                                            gap={[80, 80]}
                                            offset={[8, 8]}
                                            style={{ borderRadius: '8px' }}
                                        >
                                            {item.media_type === 'video' ? (
                                                <video
                                                    controls
                                                    style={{
                                                        borderRadius: '8px',
                                                        width: '100%'
                                                    }}
                                                >
                                                    <source src={item.source} type="video/mp4" />
                                                    {t('userProfile.videoNotSupported')}
                                                </video>
                                            ) : (
                                                <img
                                                    alt={`Media ${item.id}`}
                                                    src={
                                                        item.thumbnail && item.thumbnail !== "https://cdn.example.com/null" && item.thumbnail !== "https://cdn.storyviewer.com/null"
                                                            ? item.thumbnail
                                                            : item.source
                                                    }
                                                    style={{
                                                        borderRadius: '8px',
                                                        width: '100%'
                                                    }}
                                                />
                                            )}
                                        </Watermark>
                                    }
                                >
                                    <Card.Meta
                                        description={item.taken_at || ''}
                                        style={{ color: 'var(--tg-theme-hint-color)' }}
                                    />
                                </Card>
                            </Col>
                        ))}
                    </Row>
                </>
            )}
        </div>
    );
}

function UserStories({ stories, hasSubscription = false, onShowSubscriptionModal }) {
    const { t } = useTranslation();

    // Функция для скачивания файла с использованием Telegram Mini App API
    const handleDownload = async (story) => {
        // Проверяем наличие подписки
        if (!hasSubscription) {
            // Если нет подписки, показываем модальное окно с предложением купить
            if (onShowSubscriptionModal) {
                onShowSubscriptionModal();
            }
            return;
        }

        // Отправляем событие скачивания в TG Analytics
        const contentType = story.media_type === 'video' ? 'video' : 'photo';
        const username = story.username || 'unknown';
        trackDownload(contentType, username);

        // Проверяем поддержку downloadFile API
        if (window.Telegram && window.Telegram.WebApp && window.Telegram.WebApp.downloadFile) {
            try {
                const fileName = `story_${story.id}.${story.media_type === 'video' ? 'mp4' : 'jpg'}`;
                const url = story.source;
                
                // Используем Telegram downloadFile API
                await window.Telegram.WebApp.downloadFile({ url, file_name: fileName });
            } catch (error) {
                logger.error('Error downloading via Telegram API:', error);
                // Fallback к обычному скачиванию
                fallbackDownload(story);
            }
        } else {
            // Fallback для случаев когда Telegram API недоступен
            fallbackDownload(story);
        }
    };

    // Fallback функция для обычного скачивания
    const fallbackDownload = (story) => {
        const link = document.createElement('a');
        link.href = story.source;
        link.download = `story_${story.id}.${story.media_type === 'video' ? 'mp4' : 'jpg'}`;
        link.target = '_blank';
        document.body.appendChild(link);
        link.click();
        document.body.removeChild(link);
    };

    return (
        <div style={{ marginTop: '40px' }}>
            <Title
                level={3}
                style={{ textAlign: 'center', color: 'var(--tg-theme-text-color)' }}
            >
                {t('userStories.title')}
            </Title>
            <Row gutter={[16, 16]} justify="center">
                {stories.map((story) => (
                    <Col key={story.id}>
                        <Card
                            hoverable
                            style={{
                                backgroundColor: 'var(--tg-theme-secondary-bg-color)',
                                borderColor: 'var(--tg-theme-section-separator-color)'
                            }}
                            styles={{
                                body: {
                                    backgroundColor: 'var(--tg-theme-secondary-bg-color)',
                                    padding: '16px'
                                },
                                actions: {
                                    backgroundColor: 'var(--tg-theme-secondary-bg-color)',
                                    borderTop: '1px solid var(--tg-theme-section-separator-color)'
                                }
                            }}
                            cover={
                                <Watermark
                                    content="StoryCheck.su"
                                    font={{
                                        fontSize: 14,
                                        fontWeight: 'bold',
                                        color: 'rgba(255, 255, 255, 0.5)'
                                    }}
                                    gap={[100, 100]}
                                    offset={[12, 12]}
                                    style={{ borderRadius: '8px' }}
                                >
                                    {story.media_type === 'video' ? (
                                        <video
                                            controls
                                            style={{ borderRadius: '8px', width: '100%' }}
                                        >
                                            <source src={story.source} type="video/mp4" />
                                            {t('userStories.videoNotSupported')}
                                        </video>
                                    ) : (
                                        <img
                                            alt="Story"
                                            src={story.source}
                                            style={{ borderRadius: '8px', width: '100%' }}
                                        />
                                    )}
                                </Watermark>
                            }
                            actions={[
                                <Button 
                                    key="download"
                                    type={hasSubscription ? "primary" : "default"}
                                    icon={<DownloadOutlined />}
                                    onClick={() => handleDownload(story)}
                                    style={hasSubscription ? { 
                                        backgroundColor: 'var(--tg-theme-button-color)',
                                        borderColor: 'var(--tg-theme-button-color)',
                                        color: 'var(--tg-theme-button-text-color)'
                                    } : {
                                        backgroundColor: 'var(--tg-theme-section-bg-color)',
                                        borderColor: 'var(--tg-theme-hint-color)',
                                        color: 'var(--tg-theme-text-color)',
                                        opacity: 0.7
                                    }}
                                >
                                    {hasSubscription ? t('userStories.download') : t('userStories.downloadPremium')}
                                </Button>
                            ]}
                        >
                            <Card.Meta
                                description={`${story.taken_at} ${t('userStories.ago')}`}
                                style={{ color: 'var(--tg-theme-text-color)' }}
                            />
                        </Card>
                    </Col>
                ))}
            </Row>
            <div style={{ 
                textAlign: 'center', 
                marginTop: '16px',
                color: 'var(--tg-theme-hint-color)',
                fontSize: '14px'
            }}>
                {hasSubscription ? (
                    <span>✨ {t('userStories.premiumFeature')}</span>
                ) : (
                    <span>🔒 {t('userStories.premiumFeatureRequired')}</span>
                )}
            </div>
        </div>
    );
}

function Home({ setIsSubscribeModalVisible }) {
    const { t, i18n } = useTranslation();
    const [query, setQuery] = useState('');
    const [loading, setLoading] = useState(false);
    const [result, setResult] = useState(null);
    const [currentUserId, setCurrentUserId] = useState(null); // Добавляем стейт для user_id
    const [telegramId, setTelegramId] = useState(0);
    const [telegramUsername, setTelegramUsername] = useState(null);
    const [telegramFirstName, setTelegramFirstName] = useState(null);
    const [telegramLastName, setTelegramLastName] = useState(null);
    const [telegramLanguageCode, setTelegramLanguageCode] = useState(null);
    const [searchedUsernames, setSearchedUsernames] = useState([]);
    const [notify, setNotify] = useState(false);
    const [userHasSubscription, setUserHasSubscription] = useState(false);
    const [isTelegramModalVisible, setIsTelegramModalVisible] = useState(false);
    const [isSubscriptionStoppedModalVisible, setIsSubscriptionStoppedModalVisible] = useState(false);
    const [isSubscriptionRequiredModalVisible, setIsSubscriptionRequiredModalVisible] = useState(false);
    const [isTrialActiveModalVisible, setIsTrialActiveModalVisible] = useState(false);
    const [isTermsModalVisible, setIsTermsModalVisible] = useState(false);
    const [isPrivacyModalVisible, setIsPrivacyModalVisible] = useState(false);
    const [isDownloadSubscriptionModalVisible, setIsDownloadSubscriptionModalVisible] = useState(false);

    // Добавляем флаги для предотвращения повторных запросов
    const [isFetchingUsers, setIsFetchingUsers] = useState(false);
    const [isInitialized, setIsInitialized] = useState(false);
    const [isTelegramReady, setIsTelegramReady] = useState(false);
    const lastUserFetch = useRef(0);
    const USER_FETCH_COOLDOWN = 10000; // 10 секунд между загрузками пользователей

    // Custom message functions that use Telegram theme colors
    const customMessage = {
        success: (content) => {
            message.success({
                content: <span style={{ color: 'var(--tg-theme-button-color)' }}>{content}</span>,
                style: {
                    backgroundColor: 'var(--tg-theme-bg-color)',
                    border: '1px solid var(--tg-theme-button-color)',
                    borderRadius: '8px',
                    boxShadow: '0 2px 8px rgba(0, 0, 0, 0.15)'
                }
            });
        },
        error: (content) => {
            message.error({
                content: <span style={{ color: 'var(--tg-theme-destructive-text-color, #ff3b30)' }}>{content}</span>,
                style: {
                    backgroundColor: 'var(--tg-theme-bg-color)',
                    border: '1px solid var(--tg-theme-destructive-text-color, #ff3b30)',
                    borderRadius: '8px',
                    boxShadow: '0 2px 8px rgba(0, 0, 0, 0.15)'
                }
            });
        }
    };

    // Configure message component (ТОЛЬКО ОДИН РАЗ!)
    useEffect(() => {
        message.config({
            top: 64,
            duration: 3,
            maxCount: 3
        });
    }, []);

    // Инициализация Telegram WebApp (ТОЛЬКО ОДИН РАЗ!)
    useEffect(() => {
        if (isInitialized) {
            logger.log('🚫 Telegram WebApp уже инициализирован, пропускаем...');
            return;
        }

        logger.log('🔄 Инициализируем Telegram WebApp...');
        
        // Более совместимый подход без использования optional chaining
        let tg = null;
        if (window.Telegram && window.Telegram.WebApp) {
            tg = window.Telegram.WebApp;
        }
        if (!tg) {
            logger.error('❌ Telegram WebApp не найден');
            return;
        }

        let userId = null;
        if (tg.initDataUnsafe && tg.initDataUnsafe.user && tg.initDataUnsafe.user.id) {
            userId = tg.initDataUnsafe.user.id;
        }
        if (!userId) {
            logger.error('❌ User ID не найден в Telegram WebApp');
            return;
        }

        let telegramUsername = null;
        let telegramFirstName = null;
        let telegramLastName = null;
        let telegramLanguageCode = null;

        if (tg.initDataUnsafe && tg.initDataUnsafe.user) {
            telegramUsername = tg.initDataUnsafe.user.username;
            telegramFirstName = tg.initDataUnsafe.user.first_name;
            telegramLastName = tg.initDataUnsafe.user.last_name;
            telegramLanguageCode = tg.initDataUnsafe.user.language_code;
        }

        logger.log('✅ Telegram данные получены:', {
            userId, 
            telegramUsername, 
            telegramFirstName, 
            telegramLastName,
            telegramLanguageCode
        });

        setTelegramId(userId);
        setTelegramUsername(telegramUsername);
        setTelegramFirstName(telegramFirstName);
        setTelegramLastName(telegramLastName);
        setTelegramLanguageCode(telegramLanguageCode);

        // Вызываем tg.ready() ТОЛЬКО ОДИН РАЗ
        if (!isTelegramReady) {
            logger.log('📱 Вызываем tg.ready()...');
            tg.ready();
            setIsTelegramReady(true);
        }

        setIsInitialized(true);
        logger.log('✅ Telegram WebApp инициализирован');

    // eslint-disable-next-line react-hooks/exhaustive-deps
    }, []); // БЕЗ ЗАВИСИМОСТЕЙ! Выполняется только один раз

    // Функция для получения последних искомых пользователей с бекенда (с улучшенной защитой)
    const fetchRecentUsers = useCallback(async (force = false) => {
        // Проверяем кулдаун
        const now = Date.now();
        if (!force && now - lastUserFetch.current < USER_FETCH_COOLDOWN) {
            logger.log('🔄 Пропускаем загрузку пользователей (кулдаун)');
            return;
        }

        if (isFetchingUsers) {
            logger.log('🔄 Загрузка пользователей уже выполняется');
            return;
        }

        if (!telegramId) {
            logger.log('🔄 telegramId не готов, пропускаем загрузку');
            return;
        }

        setIsFetchingUsers(true);
        lastUserFetch.current = now;

        logger.log('🚀 Инициализация пользователя...', {
            telegramId,
            telegramUsername,
            telegramFirstName,
            telegramLastName,
            telegramLanguageCode
        });

        try {
            const response = await fetch(`${site}/api/start`, {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json'
                },
                body: JSON.stringify({
                    user_id: telegramId,
                    username: telegramUsername,
                    first_name: telegramFirstName,
                    last_name: telegramLastName,
                    language_code: telegramLanguageCode
                })
            });

            if (!response.ok) {
                throw new Error(`HTTP ${response.status}`);
            }

            const { usernames, notify: notifyFromBackend, has_subscription, had_subscription } = await response.json();
            setSearchedUsernames(usernames || []);
            setNotify(notifyFromBackend);
            
            // Обновляем информацию о подписке пользователя при инициализации
            if (has_subscription !== undefined) {
                logger.log('🔑 Статус подписки при инициализации:', has_subscription);
                setUserHasSubscription(has_subscription);
            } else if (had_subscription !== undefined) {
                logger.log('🔑 Статус подписки при инициализации (fallback):', had_subscription);
                setUserHasSubscription(had_subscription);
            }

            logger.log('✅ Пользователь успешно инициализирован');
        } catch (error) {
            logger.error('❌ Ошибка инициализации пользователя:', error);
        } finally {
            setIsFetchingUsers(false);
        }
    }, [
        telegramId,
        telegramUsername,
        telegramFirstName,
        telegramLastName,
        telegramLanguageCode,
        isFetchingUsers
    ]);

    // Автоматическая инициализация пользователя при получении telegramId
    useEffect(() => {
        if (telegramId && !isFetchingUsers) {
            logger.log('🔄 telegramId готов, запускаем инициализацию пользователя...');
            
            // Проверяем язык только при самой первой загрузке
            const savedLanguage = localStorage.getItem('user-language');
            const isManualLanguage = localStorage.getItem('user-language-manual') === 'true';
            
            if (!isManualLanguage) {
                logger.log('🌍 Определяем язык по IP (пользователь не выбирал вручную)');
                detectLanguageByIP().then(() => {
                    fetchRecentUsers(true); // Принудительно
                });
            } else {
                logger.log('🔄 Используем сохраненный ручной выбор языка:', savedLanguage);
                fetchRecentUsers(true); // Принудительно
            }
        }
    // eslint-disable-next-line react-hooks/exhaustive-deps
    }, [telegramId]); // ТОЛЬКО telegramId в зависимостях!

    // Функция для определения языка по браузеру (fallback)
    const detectLanguageByBrowser = () => {
        const browserLang = navigator.language || navigator.languages?.[0] || 'en';
        const langCode = browserLang.split('-')[0].toLowerCase();
        
        // Проверяем, поддерживается ли язык
        const supportedLangs = ['ru', 'en', 'es', 'it', 'ar'];
        return supportedLangs.includes(langCode) ? langCode : 'en';
    };

    // Функция для определения языка по стране
    const getLanguageByCountry = (countryCode) => {
        const countryToLanguage = {
            // Русский
            'RU': 'ru', 'BY': 'ru', 'KZ': 'ru', 'KG': 'ru', 'UA': 'ru', 'UZ': 'ru',
            'TJ': 'ru', 'TM': 'ru', 'AM': 'ru', 'AZ': 'ru', 'GE': 'ru', 'MD': 'ru',
            
            // Испанский
            'ES': 'es', 'AR': 'es', 'MX': 'es', 'CO': 'es', 'PE': 'es', 'VE': 'es',
            'CL': 'es', 'EC': 'es', 'GT': 'es', 'CU': 'es', 'BO': 'es', 'DO': 'es',
            'HN': 'es', 'PY': 'es', 'SV': 'es', 'NI': 'es', 'CR': 'es', 'PA': 'es',
            'UY': 'es', 'PR': 'es',
            
            // Итальянский
            'IT': 'it', 'SM': 'it', 'VA': 'it',
            
            // Арабский
            'SA': 'ar', 'AE': 'ar', 'EG': 'ar', 'JO': 'ar', 'LB': 'ar', 'SY': 'ar',
            'IQ': 'ar', 'KW': 'ar', 'QA': 'ar', 'BH': 'ar', 'OM': 'ar', 'YE': 'ar',
            'LY': 'ar', 'TN': 'ar', 'MA': 'ar', 'DZ': 'ar', 'SD': 'ar', 'SO': 'ar',
            'DJ': 'ar', 'KM': 'ar', 'MR': 'ar', 'PS': 'ar'
        };
        
        return countryToLanguage[countryCode] || 'en';
    };

    // Функция для определения языка по IP адресу
    const detectLanguageByIP = useCallback(async () => {
        // Проверяем кэш
        const cachedLanguage = localStorage.getItem('detected-language-cache');
        const cacheTimestamp = localStorage.getItem('detected-language-cache-time');
        const CACHE_DURATION = 24 * 60 * 60 * 1000; // 24 часа
        
        if (cachedLanguage && cacheTimestamp) {
            const cacheAge = Date.now() - parseInt(cacheTimestamp);
            if (cacheAge < CACHE_DURATION) {
                logger.log('🔄 Используем кэшированный язык:', cachedLanguage);
                if (cachedLanguage !== i18n.language) {
                    i18n.changeLanguage(cachedLanguage);
                }
                return cachedLanguage;
            }
        }

        try {
            // Сначала пробуем наш API
            const response = await fetch(`${site}/api/detect-language`, {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json'
                },
                body: JSON.stringify({
                    user_id: telegramId || 2992
                })
            });

            if (response.ok) {
                const data = await response.json();
                logger.log('🌍 Язык определен по собственному API:', data);
                
                if (data.language && data.language !== i18n.language) {
                    logger.log(`🔄 Смена языка с ${i18n.language} на ${data.language} (автоопределение по IP)`);
                    i18n.changeLanguage(data.language);
                    // Сохраняем только автоматически определенный язык (не переопределяем ручной выбор)
                    if (!localStorage.getItem('user-language-manual')) {
                        localStorage.setItem('user-language', data.language);
                    }
                }
                
                // Кэшируем результат
                localStorage.setItem('detected-language-cache', data.language);
                localStorage.setItem('detected-language-cache-time', Date.now().toString());
                
                return data.language;
            } else {
                throw new Error('API недоступен');
            }
        } catch (error) {
            logger.warn('⚠️ Собственный API недоступен, пробуем внешний сервис:', error.message);
            
            // Fallback на внешний IP API
            try {
                const controller = new AbortController();
                const timeoutId = setTimeout(() => controller.abort(), 5000); // 5 секунд timeout
                
                // Пробуем несколько IP API сервисов
                const ipServices = [
                    {
                        url: 'https://api.ipify.org?format=json',
                        parser: async (response) => {
                            const data = await response.json();
                            // Для ipify нужен дополнительный запрос для получения страны
                            const geoResponse = await fetch(`https://ipapi.co/${data.ip}/json/`, {
                                method: 'GET',
                                signal: controller.signal
                            });
                            if (geoResponse.ok) {
                                return await geoResponse.json();
                            }
                            throw new Error('Geo API недоступен');
                        }
                    },
                    {
                        url: 'https://ipapi.co/json/',
                        parser: async (response) => await response.json()
                    },
                    {
                        url: 'https://freeipapi.com/api/json/',
                        parser: async (response) => {
                            const data = await response.json();
                            return {
                                ip: data.ipAddress,
                                country_code: data.countryCode,
                                country: data.countryName
                            };
                        }
                    }
                ];

                let ipData = null;
                let lastError = null;

                for (const service of ipServices) {
                    try {
                        logger.log(`🌍 Пробуем IP API: ${service.url}`);
                        
                        const ipResponse = await fetch(service.url, {
                            method: 'GET',
                            headers: {
                                'Accept': 'application/json',
                                'Cache-Control': 'no-cache'
                            },
                            signal: controller.signal
                        });
                        
                        if (ipResponse.ok) {
                            ipData = await service.parser(ipResponse);
                            logger.log(`✅ Успешно получены данные от ${service.url}:`, ipData);
                            break;
                        } else {
                            logger.warn(`⚠️ ${service.url} вернул статус ${ipResponse.status}`);
                            lastError = new Error(`HTTP ${ipResponse.status}`);
                        }
                    } catch (serviceError) {
                        logger.warn(`⚠️ Ошибка ${service.url}:`, serviceError.message);
                        lastError = serviceError;
                        continue;
                    }
                }
                
                clearTimeout(timeoutId);
                
                if (ipData && ipData.country_code) {
                    const country = ipData.country_code;
                    const detectedLanguage = getLanguageByCountry(country);
                    
                    logger.log(`🌍 IP ${ipData.ip} -> Страна ${country} -> Язык ${detectedLanguage}`);
                    
                    if (detectedLanguage && detectedLanguage !== i18n.language) {
                        logger.log(`🔄 Смена языка с ${i18n.language} на ${detectedLanguage} (по внешнему IP API)`);
                        i18n.changeLanguage(detectedLanguage);
                        // Сохраняем только автоматически определенный язык
                        if (!localStorage.getItem('user-language-manual')) {
                            localStorage.setItem('user-language', detectedLanguage);
                        }
                    }
                    
                    // Кэшируем результат
                    localStorage.setItem('detected-language-cache', detectedLanguage);
                    localStorage.setItem('detected-language-cache-time', Date.now().toString());
                    
                    return detectedLanguage;
                } else {
                    throw lastError || new Error('Все IP API сервисы недоступны');
                }
            } catch (ipError) {
                logger.error('❌ Ошибка определения языка по внешнему IP API:', ipError);
                
                // Последний fallback - браузерный язык
                const browserLang = detectLanguageByBrowser();
                logger.log(`🔄 Используем браузерный язык: ${browserLang}`);
                
                if (browserLang !== i18n.language) {
                    i18n.changeLanguage(browserLang);
                    // Сохраняем браузерный язык как последний fallback
                    if (!localStorage.getItem('user-language-manual')) {
                        localStorage.setItem('user-language', browserLang);
                    }
                }
                
                return browserLang;
            }
        }
    // eslint-disable-next-line react-hooks/exhaustive-deps
    }, [telegramId]); // Убираем i18n и site из зависимостей чтобы избежать циклов

    // Функция для сброса настроек языка (для тестирования)
    const resetLanguageSettings = useCallback(() => {
        logger.log('🔄 Сброс настроек языка для тестирования');
        localStorage.removeItem('user-language');
        localStorage.removeItem('user-language-manual');
        // Перезагружаем страницу для применения изменений
        window.location.reload();
    }, []);

    // Добавляем функцию в window для доступа из консоли разработчика
    useEffect(() => {
        if (process.env.NODE_ENV === 'development') {
            window.resetLanguageSettings = resetLanguageSettings;
            logger.log('🔧 Функция resetLanguageSettings() доступна в консоли разработчика');
        }
    }, [resetLanguageSettings]);

    const onChangeCheckBar = async (checked) => {
        // Более совместимый подход без использования optional chaining
        let tg = null;
        if (window.Telegram && window.Telegram.WebApp) {
            tg = window.Telegram.WebApp;
        }

        let userId = null;
        if (tg && tg.initDataUnsafe && tg.initDataUnsafe.user) {
            userId = tg.initDataUnsafe.user.id;
        }

        if (checked && (!tg || !userId)) {
            setIsTelegramModalVisible(true);
            setNotify(false);
            return;
        }

        try {
            const response = await fetch(`${site}/api/user/notify`, {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json'
                },
                body: JSON.stringify({ user_id: tg.initDataUnsafe.user.id, notify: checked })
            });
            if (!response.ok) {
                throw new Error(`HTTP ${response.status}`);
            }

            const responseData = await response.json();

            // Обновляем информацию о подписке
            if (responseData.has_subscription !== undefined) {
                setUserHasSubscription(responseData.has_subscription);
                logger.log('🔑 Статус подписки обновлен в onChangeCheckBar:', responseData.has_subscription);
            } else if (responseData.had_subscription !== undefined) {
                setUserHasSubscription(responseData.had_subscription);
                logger.log('🔑 Статус подписки обновлен в onChangeCheckBar (fallback):', responseData.had_subscription);
            }

            // Обрабатываем ответ в зависимости от статуса подписки
            if (checked) {
                // Пользователь включает уведомления
                if (responseData.status === 'trial_active') {
                    // Если у пользователя активный пробный период - включаем уведомления и показываем дружелюбное сообщение
                    setNotify(true);
                    setIsTrialActiveModalVisible(true);
                } else if (responseData.status === 'trial_expired') {
                    // Если у пользователя истек пробный период - оставляем ползунок неактивным и предлагаем купить подписку
                    setNotify(false);
                    setIsSubscriptionRequiredModalVisible(true);
                } else if (responseData.has_subscription || responseData.had_subscription) {
                    // Если у пользователя была подписка - просто включаем уведомления
                    setNotify(true);
                } else {
                    // Если у пользователя не было подписки - оставляем ползунок неактивным и показываем модальное окно с предложением купить
                    setNotify(false);
                    setIsSubscriptionRequiredModalVisible(true);
                }
            } else {
                // Пользователь выключает уведомления
                setNotify(false);
                if (responseData.has_subscription || responseData.had_subscription) {
                    // Если у пользователя была подписка - показываем модальное окно об остановке
                    setIsSubscriptionStoppedModalVisible(true);
                }
            }
        } catch (error) {
            customMessage.error(t('error.fetchData'));
        }
    };

    // Функция для поиска по введённому имени пользователя
    const handleSearch = async () => {
        if (!query) {
            customMessage.error(t('error.enterUsername'));
            return;
        }
        const username = getUsernameFromSearch(query);
        setLoading(true);
        setResult(null);
        setCurrentUserId(null); // Сбрасываем userId при новом поиске

        try {
            const response = await fetch(`${site}/api/getstory`, {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json'
                },
                body: JSON.stringify({ user_id: telegramId || '2992', searched_username: username })
            });
            if (!response.ok) {
                throw new Error(`HTTP ${response.status}`);
            }
            const data = await response.json();
            
            // Логируем user_id из ответа
            console.log('🔍 Response data from handleSearch:', data);
            console.log('🔍 user_id from handleSearch response:', data.user_id);
            console.log('🔍 user_id from user_info:', data.user_info?.user_id);
            console.log('🔍 typeof user_info.user_id:', typeof data.user_info?.user_id);
            
            // При получении ответа проверяем наличие user_info
            if (data.user_info === null) {
                customMessage.error(t('error.noData'));
            }
            
            // Сохраняем user_id в стейт
            if (data.user_info?.user_id) {
                setCurrentUserId(data.user_info.user_id);
                console.log('💾 Saved user_id to state:', data.user_info.user_id);
            }
            
            // Логируем структуру user_info для диагностики
            if (data.user_info) {
                logger.log('user_info structure:', data.user_info);
                logger.log('user_info.id:', data.user_info.id);
                logger.log('typeof user_info.id:', typeof data.user_info.id);
            }
            
            setResult(data);
            
            // Отправляем событие поиска пользователя в TG Analytics
            const searchSuccess = data.user_info !== null;
            trackUserSearch(username, searchSuccess);
            
            // Если поиск успешен и есть истории, отправляем событие просмотра историй
            if (searchSuccess && data.stories && Array.isArray(data.stories)) {
                trackStoryView(username, data.stories.length);
            }
            
            // Обновляем информацию о подписке пользователя
            if (data.has_subscription !== undefined) {
                setUserHasSubscription(data.has_subscription);
                logger.log('🔑 Статус подписки обновлен в handleSearch:', data.has_subscription);
            } else if (data.had_subscription !== undefined) {
                setUserHasSubscription(data.had_subscription);
                logger.log('🔑 Статус подписки обновлен в handleSearch (fallback):', data.had_subscription);
            }
            logger.log(data);
        } catch (error) {
            logger.error(t('error.requestError'), error);
            customMessage.error(t('error.fetchData'));
        }
        setLoading(false);
    };

    // Функция для обработки выбора пользователя из recentSearch
    const handleRecentSearch = async (selectedUsername) => {
        // Обновляем значение инпута (опционально)
        setQuery(selectedUsername);
        setLoading(true);
        setResult(null);
        setCurrentUserId(null); // Сбрасываем userId при новом поиске

        try {
            const response = await fetch(`${site}/api/getstory`, {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json'
                },
                body: JSON.stringify({ user_id: telegramId || '2992', searched_username: selectedUsername })
            });
            if (!response.ok) {
                throw new Error(`HTTP ${response.status}`);
            }
            const data = await response.json();
            
            // Логируем user_id из ответа
            console.log('🔍 Response data:', data);
            console.log('🔍 user_id from getstory response:', data.user_id);
            console.log('🔍 user_id from user_info:', data.user_info?.user_id);
            console.log('🔍 typeof user_info.user_id:', typeof data.user_info?.user_id);
            
            if (data.user_info === null) {
                customMessage.error(t('error.noData'));
            }
            
            // Сохраняем user_id в стейт
            if (data.user_info?.user_id) {
                setCurrentUserId(data.user_info.user_id);
                console.log('💾 Saved user_id to state from recent search:', data.user_info.user_id);
            }
            
            // Логируем структуру user_info для диагностики
            if (data.user_info) {
                logger.log('user_info structure from getstory:', data.user_info);
                logger.log('user_info.id from getstory:', data.user_info.id);
                logger.log('typeof user_info.id from getstory:', typeof data.user_info.id);
            }
            
            setResult(data);
            // Обновляем информацию о подписке пользователя
            if (data.has_subscription !== undefined) {
                setUserHasSubscription(data.has_subscription);
                logger.log('🔑 Статус подписки обновлен в handleRecentSearch:', data.has_subscription);
            } else if (data.had_subscription !== undefined) {
                setUserHasSubscription(data.had_subscription);
                logger.log('🔑 Статус подписки обновлен в handleRecentSearch (fallback):', data.had_subscription);
            }
            logger.log(data);
        } catch (error) {
            logger.error(t('error.requestError'), error);
            customMessage.error(t('error.fetchData'));
        }
        setLoading(false);
    };

    const handleDeleteRecentUser = async (usernameToDelete) => {
        // Более совместимый подход без использования optional chaining
        let tg = null;
        if (window.Telegram && window.Telegram.WebApp) {
            tg = window.Telegram.WebApp;
        }

        let userId = null;
        if (tg && tg.initDataUnsafe && tg.initDataUnsafe.user) {
            userId = tg.initDataUnsafe.user.id;
        }

        if (!tg || !userId) {
            setIsTelegramModalVisible(true);
            return;
        }
        try {
            const response = await fetch(`${site}/api/delete_username`, {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json'
                },
                body: JSON.stringify({ user_id: tg.initDataUnsafe.user.id, username: usernameToDelete })
            });
            if (!response.ok) {
                throw new Error(`HTTP ${response.status}`);
            }
            // После успешного удаления обновляем список
            setSearchedUsernames((prev) => (prev || []).filter((u) => u !== usernameToDelete));
        } catch (error) {
            customMessage.error(t('error.fetchData'));
        }
    };

    // Создаём меню для выпадающего списка последних искомых пользователей
    // Более совместимый подход без использования optional chaining
    let tg = null;
    if (window.Telegram && window.Telegram.WebApp) {
        tg = window.Telegram.WebApp;
    }
    const usernameColor = tg ? 'var(--tg-theme-text-color)' : '#000';
    const recentSearchMenu = (
        <Menu>
            {(searchedUsernames || []).filter(Boolean).map((username, index) => (
                <Menu.Item key={index} style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
                    <span onClick={() => handleRecentSearch(username)} style={{ flex: 1, color: usernameColor, cursor: 'pointer' }}>{username}</span>
                    <CloseOutlined
                        onClick={(e) => {
                            e.stopPropagation();
                            handleDeleteRecentUser(username);
                        }}
                        style={{ color: 'red', marginLeft: 8, fontSize: 14, cursor: 'pointer' }}
                        title={t('recentSearch.delete') || 'Delete'}
                    />
                </Menu.Item>
            ))}
        </Menu>
    );

    return (
        <>
            <Helmet>
                <title>{t('home.title')} | Story Viewer</title>
                <meta name="description" content="View and download Instagram stories anonymously with Story Viewer. Free, fast, and secure Instagram story viewer. No login required." />
                <meta name="keywords" content="instagram story viewer, anonymous instagram viewer, ig story downloader, download instagram stories, watch ig stories online, free instagram story viewer" />
                <meta name="robots" content="index, follow" />
                {/* <link rel="canonical" href="https://example.com/" /> */}

                {/* Open Graph */}
                <meta property="og:type" content="website" />
                <meta property="og:title" content={`${t('home.title')} | Story Viewer`} />
                <meta property="og:description" content="View and download Instagram stories anonymously. Free, fast, and secure." />
                <meta property="og:url" content="https://example.com/" />

                {/* JSON-LD FAQ Structured Data */}
                <script type="application/ld+json">
                    {JSON.stringify({
                        "@context": "https://schema.org",
                        "@type": "FAQPage",
                        "mainEntity": [
                            {
                                "@type": "Question",
                                "name": t('faq.items.0.question'),
                                "acceptedAnswer": {
                                    "@type": "Answer",
                                    "text": t('faq.items.0.answer')
                                }
                            },
                            {
                                "@type": "Question", 
                                "name": t('faq.items.1.question'),
                                "acceptedAnswer": {
                                    "@type": "Answer",
                                    "text": t('faq.items.1.answer')
                                }
                            },
                            {
                                "@type": "Question",
                                "name": t('faq.items.2.question'),
                                "acceptedAnswer": {
                                    "@type": "Answer",
                                    "text": t('faq.items.2.answer')
                                }
                            },
                            {
                                "@type": "Question",
                                "name": t('faq.items.3.question'),
                                "acceptedAnswer": {
                                    "@type": "Answer",
                                    "text": t('faq.items.3.answer')
                                }
                            }
                        ]
                    })}
                </script>
            </Helmet>

            <Content className="content">
                <div className="site-layout-content">
                    <Row justify="center" style={{ marginBottom: '40px' }}>
                        <Col xs={24} sm={18} md={12} lg={8} style={{ textAlign: 'center' }}>
                            <Title
                                level={1}
                                style={{ color: 'var(--tg-theme-text-color)' }}
                            >
                                {t('home.title')}
                            </Title>
                            <Row justify="center" gutter={8}>
                                <Col flex="auto">
                                    <Input
                                        size="large"
                                        className="custom-input"
                                        placeholder={t('home.inputPlaceholder')}
                                        prefix={<SearchOutlined />}
                                        value={query}
                                        onChange={(e) => setQuery(e.target.value)}
                                        style={{
                                            backgroundColor: 'var(--tg-theme-bg-color)',
                                            color: 'var(--tg-theme-text-color)'
                                        }}
                                    />
                                </Col>
                                <Col>
                                    <Button
                                        type="primary"
                                        size="large"
                                        onClick={handleSearch}
                                        loading={loading}
                                    >
                                        {t('home.searchButton')}
                                    </Button>
                                </Col>
                            </Row>
                            <Text
                                type="secondary"
                                style={{
                                    display: 'block',
                                    marginTop: '8px',
                                    color: 'var(--tg-theme-hint-color)'
                                }}
                            >
                                <Trans
                                    i18nKey="home.agreement"
                                    components={{
                                        terms: <Link href="/terms" style={{ color: 'var(--tg-theme-link-color)' }} />,
                                        privacy: <Link href="/privacy" style={{ color: 'var(--tg-theme-link-color)' }} />
                                    }}
                                />
                                {' '}
                                <span
                                    style={{ color: 'var(--tg-theme-link-color)', cursor: 'pointer' }}
                                    onClick={() => setIsSubscribeModalVisible(true)}
                                >
                                    {t('footer.subscription')}
                                </span>
                            </Text>
                            <Text
                                type="secondary"
                                style={{
                                    display: 'block',
                                    marginTop: '8px',
                                    color: 'var(--tg-theme-hint-color)'
                                }}
                            >
                                {/*{t('home.freeService')}*/}
                            </Text>
                        </Col>
                    </Row>
                    <div
                        style={{ 
                            marginTop: '20px', 
                            display: 'flex', 
                            alignItems: 'center', 
                            justifyContent: 'center'
                        }}
                    >
                        <div style={{
                            display: 'flex',
                            alignItems: 'center',
                            gap: '12px'
                        }}>
                            <div style={{
                                display: 'inline-block',
                                border: '2px solid var(--tg-theme-link-color)',
                                borderRadius: '20px',
                                boxShadow: '0 0 12px rgba(64, 169, 255, 0.6), 0 0 24px rgba(64, 169, 255, 0.3)',
                                padding: '2px'
                            }}>
                        <Switch 
                            checked={notify} 
                            onChange={onChangeCheckBar}
                            style={{
                                        border: 'none',
                                        boxShadow: 'none'
                                    }}
                                />
                            </div>
                            <span className="notification-text" style={{
                                color: 'var(--tg-theme-text-color)',
                                fontWeight: '500'
                            }}>
                            {t('notify')}
                        </span>
                        </div>
                    </div>

                    {/* Блок с информацией о последних искомых пользователях - заменен на Dropdown */}
                    <div
                        style={{
                            marginTop: '20px',
                            textAlign: 'center',
                            // backgroundColor: 'var(--tg-theme-section-bg-color)',
                        }}
                    >
                        {searchedUsernames && searchedUsernames.length > 0 ? (
                            <Dropdown
                                dropdownRender={() => recentSearchMenu} // Рендерим кастомное меню
                                trigger={['click']}
                                dropdownClassName="custom-dropdown"
                                dropdownStyle={{ background: 'var(--tg-theme-section-bg-color)' }}
                            >
                                <Button>
                                    {t('recentSearch.title')} <DownOutlined />
                                </Button>
                            </Dropdown>
                        ) : (
                            <Text>
                                {t('recentSearch.noData')}
                            </Text>
                        )}
                    </div>

                    <div style={{ marginTop: '40px', textAlign: 'center' }}>
                        {loading ? (
                            <>
                                {userHasSubscription ? (
                                    <div 
                                        style={{ 
                                            marginBottom: '15px',
                                            padding: '12px 20px',
                                            backgroundColor: 'var(--tg-theme-button-color)',
                                            color: 'var(--tg-theme-button-text-color)',
                                            borderRadius: '12px',
                                            fontWeight: 'bold',
                                            display: 'inline-block',
                                            boxShadow: '0 4px 12px rgba(0,0,0,0.15)',
                                            animation: 'pulse 2s ease-in-out infinite',
                                            border: `2px solid var(--tg-theme-button-color)`
                                        }}
                                        className="premium-loading-indicator"
                                    >
                                        ⚡ {t('notifyMessages.speedLoadingActive')}
                                        <div style={{ 
                                            fontSize: '12px', 
                                            opacity: 0.9, 
                                            marginTop: '4px',
                                            fontWeight: 'normal'
                                        }}>
                                            {t('notifyMessages.premiumActive')}
                                        </div>
                                    </div>
                                ) : (
                                <div 
                                    onClick={() => setIsSubscriptionRequiredModalVisible(true)} 
                                    style={{ 
                                        cursor: 'pointer', 
                                        marginBottom: '15px',
                                        color: 'var(--tg-theme-link-color)',
                                        fontWeight: 'bold'
                                    }}
                                    className="notification-text"
                                >
                                    ⚡ {t('notifyMessages.speedUpLoading')}
                                </div>
                                )}
                                <Skeleton
                                    active
                                    avatar
                                    paragraph={{ rows: 4 }}
                                    style={{ maxWidth: 400, margin: '0 auto' }}
                                />
                            </>
                        ) : result ? (
                            result.user_info ? (
                                <>
                                    <UserProfile
                                        userInfo={result.user_info}
                                        highlights={result.highlights || []}
                                        userId={currentUserId}
                                    />
                                    {result.stories && result.stories.length > 0 && (
                                                                                        <UserStories 
                            stories={result.stories} 
                            hasSubscription={userHasSubscription}
                            onShowSubscriptionModal={() => setIsDownloadSubscriptionModalVisible(true)}
                        />
                                    )}
                                </>
                            ) : (
                                <Text>No data</Text>
                            )
                        ) : null}
                    </div>
                </div>

                <Divider orientation="center" style={{ color: 'var(--tg-theme-text-color)', backgroundColor: 'var(--tg-theme-bg-color)' }}>
                    {t('faq.title')}
                </Divider>

                <Row
                    justify="center"
                    gutter={[16, 16]}
                    style={{ padding: '24px', backgroundColor: 'var(--tg-theme-section-bg-color)' }}
                >
                    <Col xs={24} sm={12} md={8}>
                        <Card
                            style={{
                                backgroundColor: 'var(--tg-theme-section-bg-color)'
                            }}
                            styles={{
                                header: {
                                    whiteSpace: 'normal',
                                    overflow: 'visible',
                                    textOverflow: 'clip',
                                    wordBreak: 'break-word',
                                    color: 'var(--tg-theme-text-color)'
                                }
                            }}
                            borderless
                            title={t('faq.items.0.question')}
                        >
                            <p style={{ color: 'var(--tg-theme-hint-color)' }}>
                                {t('faq.items.0.answer')}
                            </p>
                        </Card>
                    </Col>
                    <Col xs={24} sm={12} md={8}>
                        <Card
                            style={{
                                backgroundColor: 'var(--tg-theme-section-bg-color)'
                            }}
                            styles={{
                                header: {
                                    whiteSpace: 'normal',
                                    overflow: 'visible',
                                    textOverflow: 'clip',
                                    wordBreak: 'break-word',
                                    color: 'var(--tg-theme-text-color)'
                                }
                            }}
                            borderless
                            title={t('faq.items.1.question')}
                        >
                            <p style={{ color: 'var(--tg-theme-hint-color)' }}>
                                {t('faq.items.1.answer')}
                            </p>
                        </Card>
                    </Col>
                    <Col xs={24} sm={12} md={8}>
                        <Card
                            style={{
                                backgroundColor: 'var(--tg-theme-section-bg-color)'
                            }}
                            styles={{
                                header: {
                                    whiteSpace: 'normal',
                                    overflow: 'visible',
                                    textOverflow: 'clip',
                                    wordBreak: 'break-word',
                                    color: 'var(--tg-theme-text-color)'
                                }
                            }}
                            borderless
                            title={t('faq.items.2.question')}
                        >
                            <p style={{ color: 'var(--tg-theme-hint-color)' }}>
                                {t('faq.items.2.answer')}
                            </p>
                        </Card>
                    </Col>
                    <Col xs={24} sm={12} md={8}>
                        <Card
                            style={{
                                backgroundColor: 'var(--tg-theme-section-bg-color)'
                            }}
                            styles={{
                                header: {
                                    whiteSpace: 'normal',
                                    overflow: 'visible',
                                    textOverflow: 'clip',
                                    wordBreak: 'break-word',
                                    color: 'var(--tg-theme-text-color)'
                                }
                            }}
                            borderless
                            title={t('faq.items.3.question')}
                        >
                            <p style={{ color: 'var(--tg-theme-hint-color)' }}>
                                {t('faq.items.3.answer')}
                            </p>
                        </Card>
                    </Col>
                </Row>

                <Modal
                    title={t('telegramModal.title') || 'Внимание'}
                    open={isTelegramModalVisible}
                    onCancel={() => setIsTelegramModalVisible(false)}
                    centered
                    footer={
                        <div style={{ display: 'flex', justifyContent: 'center', marginTop: 10 }}>
                            <Button
                                key="tgBot"
                                type="primary"
                                href={BOT_URL}
                                target="_blank"
                            >
                                <img
                                    src={TelegramIcon}
                                    alt="Telegram"
                                    style={{ width: 20, height: 20, marginRight: 2, verticalAlign: 'middle' }}
                                />
                                {t('telegramModal.goToBot') || 'Перейти в Telegram Bot'}
                            </Button>
                        </div>
                    }
                    style={{ color: 'var(--tg-theme-text-color)' }}
                >
                    <p>{t('telegramModal.description') || 'Для получения уведомлений о новых историях, пожалуйста, перейдите в Telegram Bot.'}</p>
                </Modal>

                {/* Модальное окно: подписка остановлена */}
                <Modal
                    title={
                        <div style={{ textAlign: 'center' }}>
                            <div style={{ fontSize: '48px', marginBottom: '8px' }}>⏹️</div>
                            <h3 style={{ color: 'var(--tg-theme-text-color)', margin: 0 }}>
                                {t('notifyMessages.subscriptionStoppedTitle')}
                            </h3>
                        </div>
                    }
                    open={isSubscriptionStoppedModalVisible}
                    onCancel={() => setIsSubscriptionStoppedModalVisible(false)}
                    centered
                    width={400}
                    footer={
                        <div style={{ display: 'flex', justifyContent: 'center', marginTop: '20px' }}>
                            <Button
                                type="primary"
                                onClick={() => setIsSubscriptionStoppedModalVisible(false)}
                                style={{
                                    backgroundColor: 'var(--tg-theme-button-color)',
                                    borderColor: 'var(--tg-theme-button-color)',
                                    color: 'var(--tg-theme-button-text-color)'
                                }}
                            >
                                {t('notifyMessages.understood')}
                            </Button>
                        </div>
                    }
                    style={{ color: 'var(--tg-theme-text-color)' }}
                >
                    <div style={{ textAlign: 'center', padding: '40px 0 20px 0' }}>
                        <p style={{ color: 'var(--tg-theme-text-color)', fontSize: '16px', marginBottom: '16px' }}>
                            {t('notifyMessages.subscriptionStoppedDescription')}
                        </p>
                    </div>
                </Modal>

                {/* Модальное окно: требуется подписка */}
                <Modal
                    title={
                        <div style={{ textAlign: 'center' }}>
                            <h2 style={{ color: 'var(--tg-theme-text-color)', margin: 0, fontSize: '24px' }}>
                                🔔 {t('notifyMessages.subscriptionRequiredTitle')}
                            </h2>
                            <p style={{ color: 'var(--tg-theme-hint-color)', margin: '8px 0 0 0', fontSize: '14px' }}>
                                {t('notifyMessages.buySubscriptionDescription')}
                            </p>
                        </div>
                    }
                    open={isSubscriptionRequiredModalVisible}
                    onCancel={() => setIsSubscriptionRequiredModalVisible(false)}
                    centered
                    width={600}
                    footer={null}
                    style={{ color: 'var(--tg-theme-text-color)' }}
                >
                    <div style={{ padding: '20px 0' }}>
                        {/* Главное предложение */}
                        <div style={{
                            backgroundColor: 'var(--tg-theme-button-color)',
                            color: 'var(--tg-theme-button-text-color)',
                            padding: '20px',
                            borderRadius: '12px',
                            textAlign: 'center',
                            marginBottom: '24px'
                        }}>
                            <h3 style={{ margin: '0 0 8px 0', fontSize: '20px' }}>
                                ⚡ {t('notifyMessages.speedUpLoading')}
                            </h3>
                            <p style={{ margin: '0', fontSize: '16px', opacity: 0.9 }}>
                                {t('notifyMessages.buySubscriptionDescription')}
                            </p>
                        </div>

                        {/* Преимущества Premium */}
                        <div style={{ marginBottom: '24px' }}>
                            <h3 style={{ color: 'var(--tg-theme-text-color)', marginBottom: '16px', fontSize: '18px' }}>
                                ✨ {t('subscription.premium.featuresTitle')}
                            </h3>

                            <div style={{ display: 'grid', gap: '12px' }}>
                                <div style={{ display: 'flex', alignItems: 'center', gap: '12px', padding: '12px', backgroundColor: 'var(--tg-theme-secondary-bg-color)', borderRadius: '8px' }}>
                                    <span style={{ fontSize: '24px' }}>⚡</span>
                                    <div>
                                        <strong style={{ color: 'var(--tg-theme-text-color)' }}>{t('subscription.premium.features.speedLoading.title')}</strong>
                                        <p style={{ color: 'var(--tg-theme-hint-color)', margin: '4px 0 0 0', fontSize: '14px' }}>
                                            {t('subscription.premium.features.speedLoading.description')}
                                        </p>
                                    </div>
                                </div>

                                <div style={{ display: 'flex', alignItems: 'center', gap: '12px', padding: '12px', backgroundColor: 'var(--tg-theme-secondary-bg-color)', borderRadius: '8px' }}>
                                    <span style={{ fontSize: '24px' }}>🔔</span>
                                    <div>
                                        <strong style={{ color: 'var(--tg-theme-text-color)' }}>{t('subscription.premium.features.notifications.title')}</strong>
                                        <p style={{ color: 'var(--tg-theme-hint-color)', margin: '4px 0 0 0', fontSize: '14px' }}>
                                            {t('subscription.premium.features.notifications.description')}
                                        </p>
                                    </div>
                                </div>

                                <div style={{ display: 'flex', alignItems: 'center', gap: '12px', padding: '12px', backgroundColor: 'var(--tg-theme-secondary-bg-color)', borderRadius: '8px' }}>
                                    <span style={{ fontSize: '24px' }}>👻</span>
                                    <div>
                                        <strong style={{ color: 'var(--tg-theme-text-color)' }}>{t('subscription.premium.features.anonymity.title')}</strong>
                                        <p style={{ color: 'var(--tg-theme-hint-color)', margin: '4px 0 0 0', fontSize: '14px' }}>
                                            {t('subscription.premium.features.anonymity.description')}
                                        </p>
                                    </div>
                                </div>

                                <div style={{ display: 'flex', alignItems: 'center', gap: '12px', padding: '12px', backgroundColor: 'var(--tg-theme-secondary-bg-color)', borderRadius: '8px' }}>
                                    <span style={{ fontSize: '24px' }}>💾</span>
                                    <div>
                                        <strong style={{ color: 'var(--tg-theme-text-color)' }}>{t('subscription.premium.features.download.title')}</strong>
                                        <p style={{ color: 'var(--tg-theme-hint-color)', margin: '4px 0 0 0', fontSize: '14px' }}>
                                            {t('subscription.premium.features.download.description')}
                                        </p>
                                    </div>
                                </div>

                                <div style={{ display: 'flex', alignItems: 'center', gap: '12px', padding: '12px', backgroundColor: 'var(--tg-theme-secondary-bg-color)', borderRadius: '8px' }}>
                                    <span style={{ fontSize: '24px' }}>🎯</span>
                                    <div>
                                        <strong style={{ color: 'var(--tg-theme-text-color)' }}>{t('subscription.premium.features.support.title')}</strong>
                                        <p style={{ color: 'var(--tg-theme-hint-color)', margin: '4px 0 0 0', fontSize: '14px' }}>
                                            {t('subscription.premium.features.support.description')}
                                        </p>
                                    </div>
                                </div>
                            </div>
                        </div>

                        {/* Социальные доказательства */}
                        <div style={{
                            backgroundColor: 'var(--tg-theme-secondary-bg-color)',
                            padding: '16px',
                            borderRadius: '8px',
                            marginBottom: '24px',
                            borderLeft: '4px solid var(--tg-theme-button-color)'
                        }}>
                            <p style={{ color: 'var(--tg-theme-text-color)', margin: '0 0 8px 0', fontWeight: 'bold' }}>
                                👥 {t('subscription.premium.social.title')}
                            </p>
                            <p style={{ color: 'var(--tg-theme-hint-color)', margin: '0', fontSize: '14px' }}>
                                {t('subscription.premium.social.testimonial')}
                            </p>
                        </div>

                        {/* Кнопки действий */}
                        <div style={{ display: 'flex', gap: '12px', flexDirection: 'column' }}>
                            <Button
                                type="primary"
                                onClick={() => {
                                    setIsSubscriptionRequiredModalVisible(false);
                                    if (typeof setIsSubscribeModalVisible === 'function') {
                                        setIsSubscribeModalVisible(true);
                                    }
                                }}
                                size="large"
                                style={{
                                    height: '50px',
                                    fontSize: '18px',
                                    fontWeight: 'bold',
                                    backgroundColor: 'var(--tg-theme-button-color)',
                                    borderColor: 'var(--tg-theme-button-color)',
                                    color: 'var(--tg-theme-button-text-color)',
                                    boxShadow: '0 4px 12px rgba(0,0,0,0.15)'
                                }}
                            >
                                🚀 {t('notifyMessages.buySubscriptionAction')}
                            </Button>

                            <Button 
                                type="default" 
                                onClick={() => setIsSubscriptionRequiredModalVisible(false)}
                                size="large"
                                style={{ height: '40px' }}
                            >
                                {t('notifyMessages.close')}
                            </Button>
                        </div>
                    </div>
                </Modal>

                {/* Модальное окно: активный пробный период */}
                <Modal
                    title={
                        <div style={{ textAlign: 'center' }}>
                            <div style={{ fontSize: '48px', marginBottom: '8px' }}>🎉</div>
                            <h3 style={{ color: 'var(--tg-theme-text-color)', margin: 0 }}>
                                {t('notifyMessages.trialActiveTitle')}
                            </h3>
                        </div>
                    }
                    open={isTrialActiveModalVisible}
                    onCancel={() => setIsTrialActiveModalVisible(false)}
                    centered
                    width={450}
                    footer={
                        <div style={{ display: 'flex', justifyContent: 'center', marginTop: '20px' }}>
                            <Button
                                type="primary"
                                onClick={() => setIsTrialActiveModalVisible(false)}
                                style={{
                                    backgroundColor: 'var(--tg-theme-button-color)',
                                    borderColor: 'var(--tg-theme-button-color)',
                                    color: 'var(--tg-theme-button-text-color)'
                                }}
                            >
                                {t('notifyMessages.understood')}
                            </Button>
                        </div>
                    }
                    style={{ color: 'var(--tg-theme-text-color)' }}
                >
                    <div style={{ textAlign: 'center', padding: '20px 0' }}>
                        <p style={{ color: 'var(--tg-theme-text-color)', fontSize: '16px', marginBottom: '16px' }}>
                            {t('notifyMessages.trialActiveDescription')}
                        </p>
                        <div style={{ 
                            backgroundColor: 'var(--tg-theme-secondary-bg-color)', 
                            padding: '16px', 
                            borderRadius: '8px',
                            marginTop: '16px'
                        }}>
                            <p style={{ color: 'var(--tg-theme-hint-color)', margin: 0, fontSize: '14px' }}>
                                {t('notifyMessages.trialActiveNote')}
                            </p>
                        </div>
                    </div>
                </Modal>

                {/* Модальное окно с условиями использования */}
                <Modal
                    title={t('links.termsOfService')}
                    open={isTermsModalVisible}
                    onCancel={() => setIsTermsModalVisible(false)}
                    centered
                    footer={[
                        <Button key="close" onClick={() => setIsTermsModalVisible(false)}>
                            {t('subscription.close')}
                        </Button>
                    ]}
                >
                    <div>
                        <p>{t('termsModal.section1Title')}</p>
                        <p>{t('termsModal.section1_1')}</p>
                        <p>{t('termsModal.section1_2')}</p>

                        <p>{t('termsModal.section2Title')}</p>
                        <p>{t('termsModal.section2_1')}</p>
                        <p>{t('termsModal.section2_2')}</p>

                        <p>{t('termsModal.section3Title')}</p>
                        <p>{t('termsModal.section3_1')}</p>
                        <p>{t('termsModal.section3_2')}</p>
                    </div>
                </Modal>

                {/* Модальное окно с политикой конфиденциальности */}
                <Modal
                    title={t('links.privacyPolicy')}
                    open={isPrivacyModalVisible}
                    onCancel={() => setIsPrivacyModalVisible(false)}
                    centered
                    footer={[
                        <Button key="close" onClick={() => setIsPrivacyModalVisible(false)}>
                            {t('subscription.close')}
                        </Button>
                    ]}
                >
                    <div>
                        <p>{t('privacyModal.section1Title')}</p>
                        <p>{t('privacyModal.section1_1')}</p>
                        <p>{t('privacyModal.section1_2')}</p>

                        <p>{t('privacyModal.section2Title')}</p>
                        <p>{t('privacyModal.section2_1')}</p>
                        <p>{t('privacyModal.section2_2')}</p>

                        <p>{t('privacyModal.section3Title')}</p>
                        <p>{t('privacyModal.section3_1')}</p>
                        <p>{t('privacyModal.section3_2')}</p>
                    </div>
                </Modal>

                {/* Модальное окно: требуется подписка для скачивания */}
                <Modal
                    title={
                        <div style={{ textAlign: 'center' }}>
                            <h2 style={{ color: 'var(--tg-theme-text-color)', margin: 0, fontSize: '24px' }}>
                                📥 {t('downloadModal.title')}
                            </h2>
                            <p style={{ color: 'var(--tg-theme-hint-color)', margin: '8px 0 0 0', fontSize: '14px' }}>
                                {t('downloadModal.subtitle')}
                            </p>
                        </div>
                    }
                    open={isDownloadSubscriptionModalVisible}
                    onCancel={() => setIsDownloadSubscriptionModalVisible(false)}
                    centered
                    width={600}
                    footer={null}
                    style={{ color: 'var(--tg-theme-text-color)' }}
                >
                    <div style={{ padding: '20px 0' }}>
                        {/* Главное предложение */}
                        <div style={{
                            backgroundColor: 'var(--tg-theme-button-color)',
                            color: 'var(--tg-theme-button-text-color)',
                            padding: '20px',
                            borderRadius: '12px',
                            textAlign: 'center',
                            marginBottom: '24px'
                        }}>
                            <h3 style={{ margin: '0 0 8px 0', fontSize: '20px' }}>
                                📥 {t('downloadModal.subtitle')}
                            </h3>
                            <p style={{ margin: '0', fontSize: '16px', opacity: 0.9 }}>
                                {t('downloadModal.description')}
                            </p>
                        </div>

                        {/* Преимущества Premium */}
                        <div style={{ marginBottom: '24px' }}>
                            <h3 style={{ color: 'var(--tg-theme-text-color)', marginBottom: '16px', fontSize: '18px' }}>
                                ✨ {t('downloadModal.benefitsTitle')}
                            </h3>

                            <div style={{ display: 'grid', gap: '12px' }}>
                                <div style={{ display: 'flex', alignItems: 'center', gap: '12px', padding: '12px', backgroundColor: 'var(--tg-theme-secondary-bg-color)', borderRadius: '8px' }}>
                                    <span style={{ fontSize: '24px' }}>📥</span>
                                    <div>
                                        <strong style={{ color: 'var(--tg-theme-text-color)' }}>{t('subscription.premium.features.download.title')}</strong>
                                        <p style={{ color: 'var(--tg-theme-hint-color)', margin: '4px 0 0 0', fontSize: '14px' }}>
                                            {t('downloadModal.benefit1')}
                                        </p>
                                    </div>
                                </div>

                                <div style={{ display: 'flex', alignItems: 'center', gap: '12px', padding: '12px', backgroundColor: 'var(--tg-theme-secondary-bg-color)', borderRadius: '8px' }}>
                                    <span style={{ fontSize: '24px' }}>🔔</span>
                                    <div>
                                        <strong style={{ color: 'var(--tg-theme-text-color)' }}>{t('subscription.premium.features.notifications.title')}</strong>
                                        <p style={{ color: 'var(--tg-theme-hint-color)', margin: '4px 0 0 0', fontSize: '14px' }}>
                                            {t('downloadModal.benefit2')}
                                        </p>
                                    </div>
                                </div>

                                <div style={{ display: 'flex', alignItems: 'center', gap: '12px', padding: '12px', backgroundColor: 'var(--tg-theme-secondary-bg-color)', borderRadius: '8px' }}>
                                    <span style={{ fontSize: '24px' }}>👻</span>
                                    <div>
                                        <strong style={{ color: 'var(--tg-theme-text-color)' }}>{t('subscription.premium.features.anonymity.title')}</strong>
                                        <p style={{ color: 'var(--tg-theme-hint-color)', margin: '4px 0 0 0', fontSize: '14px' }}>
                                            {t('downloadModal.benefit3')}
                                        </p>
                                    </div>
                                </div>

                                <div style={{ display: 'flex', alignItems: 'center', gap: '12px', padding: '12px', backgroundColor: 'var(--tg-theme-secondary-bg-color)', borderRadius: '8px' }}>
                                    <span style={{ fontSize: '24px' }}>⚡</span>
                                    <div>
                                        <strong style={{ color: 'var(--tg-theme-text-color)' }}>{t('subscription.premium.features.speedLoading.title')}</strong>
                                        <p style={{ color: 'var(--tg-theme-hint-color)', margin: '4px 0 0 0', fontSize: '14px' }}>
                                            {t('downloadModal.benefit4')}
                                        </p>
                                    </div>
                                </div>

                                <div style={{ display: 'flex', alignItems: 'center', gap: '12px', padding: '12px', backgroundColor: 'var(--tg-theme-secondary-bg-color)', borderRadius: '8px' }}>
                                    <span style={{ fontSize: '24px' }}>🎯</span>
                                    <div>
                                        <strong style={{ color: 'var(--tg-theme-text-color)' }}>{t('subscription.premium.features.support.title')}</strong>
                                        <p style={{ color: 'var(--tg-theme-hint-color)', margin: '4px 0 0 0', fontSize: '14px' }}>
                                            {t('downloadModal.benefit5')}
                                        </p>
                                    </div>
                                </div>
                            </div>
                        </div>

                        {/* Цена и гарантии */}
                        <div style={{
                            backgroundColor: 'var(--tg-theme-secondary-bg-color)',
                            padding: '16px',
                            borderRadius: '8px',
                            marginBottom: '24px',
                            borderLeft: '4px solid var(--tg-theme-button-color)'
                        }}>
                            <p style={{ color: 'var(--tg-theme-text-color)', margin: '0 0 8px 0', fontWeight: 'bold' }}>
                                💰 {t('downloadModal.priceInfo')}
                            </p>
                            <p style={{ color: 'var(--tg-theme-hint-color)', margin: '0', fontSize: '14px' }}>
                                {t('downloadModal.guarantees')}
                            </p>
                        </div>

                        {/* Кнопки действий */}
                        <div style={{ display: 'flex', gap: '12px', flexDirection: 'column' }}>
                            <Button
                                type="primary"
                                onClick={() => {
                                    setIsDownloadSubscriptionModalVisible(false);
                                    if (typeof setIsSubscribeModalVisible === 'function') {
                                        setIsSubscribeModalVisible(true);
                                    }
                                }}
                                size="large"
                                style={{
                                    height: '50px',
                                    fontSize: '18px',
                                    fontWeight: 'bold',
                                    backgroundColor: 'var(--tg-theme-button-color)',
                                    borderColor: 'var(--tg-theme-button-color)',
                                    color: 'var(--tg-theme-button-text-color)',
                                    boxShadow: '0 4px 12px rgba(0,0,0,0.15)'
                                }}
                            >
                                🚀 {t('downloadModal.subscribeBuy')}
                            </Button>

                            <Button 
                                type="default" 
                                onClick={() => setIsDownloadSubscriptionModalVisible(false)}
                                size="large"
                                style={{ height: '40px' }}
                            >
                                {t('downloadModal.close')}
                            </Button>
                        </div>

                        {/* Дополнительная информация */}
                        <div style={{ textAlign: 'center', marginTop: '16px' }}>
                            <p style={{ color: 'var(--tg-theme-hint-color)', fontSize: '12px', margin: '0' }}>
                                {t('downloadModal.activationInfo')}
                            </p>
                        </div>
                    </div>
                </Modal>
            </Content>
        </>
    );
}

export default Home;
