import React from 'react';
import { useLocation } from 'react-router-dom';
import { Helmet } from 'react-helmet-async';
import { useTranslation } from 'react-i18next';
import { SITE_BASE } from '../config';

const DOMAIN = SITE_BASE || 'https://example.com';

const getSeoData = (pathname, t) => {
    switch (pathname) {
        case '/':
            return {
                title: t('seo.home.title'),
                description: t('seo.home.description'),
                canonical: `${DOMAIN}/`,
                ogType: 'website'
            };
        case '/contacts':
            return {
                title: t('seo.contacts.title'),
                description: t('seo.contacts.description'),
                canonical: `${DOMAIN}/contacts`,
            };
        case '/terms':
            return {
                title: t('seo.terms.title'),
                description: t('seo.terms.description'),
                canonical: `${DOMAIN}/terms`,
            };
        case '/privacy':
            return {
                title: t('seo.privacy.title'),
                description: t('seo.privacy.description'),
                canonical: `${DOMAIN}/privacy`,
            };
        case '/success':
            return {
                title: t('seo.success.title'),
                description: t('seo.success.description'),
                canonical: `${DOMAIN}/success`,
            };
        case '/404':
            return {
                title: t('seo.notFound.title'),
                description: t('seo.notFound.description'),
                canonical: `${DOMAIN}/404`,
            };
        default:
            return {
                title: t('seo.default.title'),
                description: t('seo.default.description'),
                canonical: `${DOMAIN}${pathname}`,
                ogType: 'website'
            };
    }
};

const DynamicSEO = () => {
    const { t } = useTranslation();
    const location = useLocation();

    const seoData = getSeoData(location.pathname, t);
    const languages = ['en', 'ru', 'es', 'it', 'ar'];

    return (
        <Helmet>
            {/* Basic Meta Tags */}
            <title>{seoData.title}</title>
            <meta name="description" content={seoData.description} />
            <meta name="robots" content={t('meta.robots')} />
            <link rel="canonical" href={seoData.canonical} />

            {/* Open Graph */}
            <meta property="og:type" content={seoData.ogType} />
            <meta property="og:title" content={seoData.title} />
            <meta property="og:description" content={seoData.description} />
            <meta property="og:url" content={seoData.canonical} />
            <meta property="og:site_name" content={t('seo.siteName')} />
            <meta property="og:locale" content={t('seo.locale')} />

            {/* Twitter Card */}
            <meta name="twitter:card" content="summary_large_image" />
            <meta name="twitter:title" content={seoData.title} />
            <meta name="twitter:description" content={seoData.description} />

            {/* Hreflang tags */}
            {languages.map(lang => {
                const href = lang === 'ru' 
                    ? seoData.canonical 
                    : `${seoData.canonical}?lang=${lang}`;
                return (
                    <link
                        key={lang}
                        rel="alternate"
                        hrefLang={lang}
                        href={href}
                    />
                );
            })}
            <link rel="alternate" hrefLang="x-default" href={seoData.canonical} />
        </Helmet>
    );
};

export default DynamicSEO; 
