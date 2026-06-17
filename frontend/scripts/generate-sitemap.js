const fs = require('fs');
const path = require('path');

// Определяем домен на основе переменной окружения
const DOMAIN = process.env.REACT_APP_SITE || 'https://example.com';
const LANGUAGES = ['en', 'ru', 'es', 'it', 'ar'];

// Определяем страницы и их приоритеты
const PAGES = [
    { path: '/', priority: '1.0', changefreq: 'daily' },
    { path: '/contacts', priority: '0.8', changefreq: 'monthly' },
    { path: '/terms', priority: '0.6', changefreq: 'monthly' },
    { path: '/privacy', priority: '0.6', changefreq: 'monthly' },
    { path: '/success', priority: '0.5', changefreq: 'daily' },
    { path: '/payment', priority: '0.6', changefreq: 'daily' }
];

function generateSitemap() {
    const currentDate = new Date().toISOString().split('T')[0];

    // Определяем, какой файл sitemap генерировать на основе домена
    let sitemapFileName = 'sitemap.xml'; // По умолчанию для production

    if (DOMAIN.includes('test.')) {
        sitemapFileName = 'sitemap.test.xml';
    } else if (DOMAIN.includes('dev.') || DOMAIN.includes('localhost')) {
        sitemapFileName = 'sitemap.dev.xml';
    }

    let sitemap = `<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"
        xmlns:xhtml="http://www.w3.org/1999/xhtml">
`;

    // Генерируем URL для каждой страницы с альтернативными языками
    PAGES.forEach(page => {
        // Основной URL (русский как основной)
        sitemap += `  <url>
    <loc>${DOMAIN}${page.path}</loc>
    <lastmod>${currentDate}</lastmod>
    <changefreq>${page.changefreq}</changefreq>
    <priority>${page.priority}</priority>
`;

        // Добавляем hreflang альтернативы
        LANGUAGES.forEach(lang => {
            const href = lang === 'ru' ? `${DOMAIN}${page.path}` : `${DOMAIN}${page.path}?lang=${lang}`;
            sitemap += `    <xhtml:link rel="alternate" hreflang="${lang}" href="${href}" />
`;
        });

        sitemap += `  </url>
`;
    });

    sitemap += `</urlset>`;

    // Записываем sitemap в public папку
    const publicDir = path.join(__dirname, '..', 'public');
    if (!fs.existsSync(publicDir)) {
        fs.mkdirSync(publicDir, { recursive: true });
    }

    fs.writeFileSync(path.join(publicDir, sitemapFileName), sitemap);
    console.log(`✅ Sitemap generated successfully at public/${sitemapFileName}`);

    // Если это dev или test окружение, также создаем копию в sitemap.xml для локальной разработки
    if (sitemapFileName !== 'sitemap.xml') {
        fs.writeFileSync(path.join(publicDir, 'sitemap.xml'), sitemap);
        console.log('✅ Also created a copy at public/sitemap.xml for local development');
    }
}

// Запускаем генерацию
generateSitemap();

module.exports = generateSitemap; 
