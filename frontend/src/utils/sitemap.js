/**
 * Утилита для работы с файлами sitemap.xml в разных средах
 */

// Получение текущего хоста из window.location
const getCurrentHost = () => {
  if (typeof window !== 'undefined') {
    return window.location.hostname;
  }
  return '';
};

/**
 * Функция выбирает подходящий файл sitemap в зависимости от текущего хоста
 * @returns {string} Путь к файлу sitemap
 */
export const getSitemapPath = () => {
  const host = getCurrentHost();

  if (host.includes('test.')) {
    return '/sitemap.test.xml';
  } else if (host.includes('dev.') || host.includes('localhost')) {
    return '/sitemap.dev.xml';
  }

  // По умолчанию возвращаем основной sitemap
  return '/sitemap.xml';
};

/**
 * Функция обновляет канонический URL для sitemap
 */
export const updateSitemapCanonical = () => {
  if (typeof document !== 'undefined') {
    const host = getCurrentHost();
    let baseUrl = 'https://example.com';

    if (host.includes('test.')) {
      baseUrl = 'https://test.example.com';
    } else if (host.includes('dev.')) {
      baseUrl = 'https://dev.example.com';
    } else if (host.includes('localhost')) {
      baseUrl = 'http://localhost:3000';
    }

    // Обновляем или добавляем канонический линк
    let canonicalLink = document.querySelector('link[rel="canonical"]');
    if (!canonicalLink) {
      canonicalLink = document.createElement('link');
      canonicalLink.rel = 'canonical';
      document.head.appendChild(canonicalLink);
    }
    canonicalLink.href = `${baseUrl}${window.location.pathname}`;
  }
};
