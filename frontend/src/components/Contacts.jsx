import React from 'react';
import { Typography, Card, Row, Col, Space, Button } from 'antd';
import { PhoneOutlined, MailOutlined } from '@ant-design/icons';
import { useTranslation } from 'react-i18next';
import { Helmet } from 'react-helmet-async';
import TelegramIcon from '../assets/svg/telegram-svgrepo-com.svg';
import { BOT_URL } from '../config';

const { Title, Text, Paragraph } = Typography;

function Contacts() {
    const { t } = useTranslation();

    return (
        <>
            <Helmet>
                <title>Contacts - Story Viewer | Get in Touch</title>
                <meta name="description" content="Contact Story Viewer support team. Get help with Instagram story viewing, technical support, and business inquiries." />
                <meta name="keywords" content="story viewer contacts, instagram story viewer support, technical support, customer service" />
                <meta name="robots" content="index, follow" />
                <link rel="canonical" href="https://example.com/contacts" />
                
                {/* Open Graph */}
                <meta property="og:type" content="website" />
                <meta property="og:title" content="Contacts - Story Viewer" />
                <meta property="og:description" content="Contact Story Viewer support team for help and inquiries." />
                <meta property="og:url" content="https://example.com/contacts" />
                
                {/* JSON-LD Structured Data for Contact Page */}
                <script type="application/ld+json">
                    {JSON.stringify({
                        "@context": "https://schema.org",
                        "@type": "ContactPage",
                        "name": "Contacts - Story Viewer",
                        "description": "Contact information for Story Viewer support",
                        "url": "https://example.com/contacts",
                        "mainEntity": {
                            "@type": "Organization",
                            "name": "Story Viewer",
                            "contactPoint": [
                                {
                                    "@type": "ContactPoint",
                                    "telephone": t('contacts.phone'),
                                    "contactType": "customer service",
                                    "availableLanguage": ["en", "ru", "es", "it", "ar"]
                                },
                                {
                                    "@type": "ContactPoint",
                                    "email": t('contacts.email'),
                                    "contactType": "technical support"
                                }
                            ]
                        }
                    })}
                </script>
                <script type="application/ld+json">
                    {JSON.stringify({
                        "@context": "https://schema.org",
                        "@type": "Organization",
                        "name": t('footer.company.name'),
                        "taxID": t('footer.company.inn'),
                        "contactPoint": {
                            "@type": "ContactPoint",
                            "telephone": t('contacts.phone'),
                            "email": t('contacts.email'),
                            "contactType": "customer service"
                        }
                    })}
                </script>
            </Helmet>
            
            <div style={{ 
                padding: '40px 20px',
                backgroundColor: 'var(--tg-theme-bg-color)',
                minHeight: '100vh'
            }}>
                <div style={{ maxWidth: 800, margin: '0 auto' }}>
                    <Title 
                        level={1}
                        style={{
                            color: 'var(--tg-theme-text-color)',
                            marginBottom: '40px',
                            textAlign: 'center'
                        }}
                    >
                        {t('contacts.title')}
                    </Title>

                    <Row gutter={[24, 24]} justify="start">
                        {/* Основная контактная информация */}
                        <Col xs={24} md={12}>
                            <Card
                                style={{
                                    backgroundColor: 'var(--tg-theme-secondary-bg-color)',
                                    border: '1px solid var(--tg-theme-hint-color)',
                                    height: '100%'
                                }}
                            >
                                <Title level={3} style={{ color: 'var(--tg-theme-text-color)', textAlign: 'left' }}>
                                    {t('contacts.main')}
                                </Title>
                                
                                <Space direction="vertical" size="large" style={{ width: '100%' }}>
                                    <div style={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
                                        <PhoneOutlined style={{ fontSize: '20px', color: 'var(--tg-theme-link-color)' }} />
                                        <div>
                                            <Text strong style={{ color: 'var(--tg-theme-text-color)' }}>
                                                {t('contacts.phoneLabel')}
                                            </Text>
                                            <br />
                                            <Text style={{ color: 'var(--tg-theme-hint-color)' }}>
                                                <a href={`tel:${t('contacts.phone')}`} style={{ color: 'var(--tg-theme-link-color)' }}>
                                                    {t('contacts.phone')}
                                                </a>
                                            </Text>
                                        </div>
                                    </div>

                                    <div style={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
                                        <MailOutlined style={{ fontSize: '20px', color: 'var(--tg-theme-link-color)' }} />
                                        <div>
                                            <Text strong style={{ color: 'var(--tg-theme-text-color)' }}>
                                                {t('contacts.emailLabel')}
                                            </Text>
                                            <br />
                                            <Text style={{ color: 'var(--tg-theme-hint-color)' }}>
                                                <a href={`mailto:${t('contacts.email')}`} style={{ color: 'var(--tg-theme-link-color)' }}>
                                                    {t('contacts.email')}
                                                </a>
                                            </Text>
                                        </div>
                                    </div>

                                    <div style={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
                                        <img 
                                            src={TelegramIcon} 
                                            alt="Telegram" 
                                            style={{ width: '20px', height: '20px' }} 
                                        />
                                        <div>
                                            <Text strong style={{ color: 'var(--tg-theme-text-color)' }}>
                                                {t('contacts.telegramLabel')}
                                            </Text>
                                            <br />
                                            <Button 
                                                type="link" 
                                                href={t('contacts.telegram')} 
                                                target="_blank"
                                                style={{ 
                                                    padding: 0, 
                                                    height: 'auto',
                                                    color: 'var(--tg-theme-link-color)'
                                                }}
                                            >
                                                {t('contacts.telegram').replace('https://t.me/', '@')}
                                            </Button>
                                        </div>
                                    </div>
                                    <div style={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
                                        <div>
                                            <Text strong style={{ color: 'var(--tg-theme-text-color)' }}>
                                                {t('footer.company.name')}
                                            </Text>
                                        </div>
                                        <div>
                                            <Text style={{ color: 'var(--tg-theme-hint-color)' }}>
                                                {t('footer.company.inn')}
                                            </Text>
                                        </div>
                                    </div>
                                </Space>
                            </Card>
                        </Col>

                        {/* Информация о компании */}
                        {/* <Col xs={24} md={12}>
                            <Card
                                style={{
                                    backgroundColor: 'var(--tg-theme-secondary-bg-color)',
                                    border: '1px solid var(--tg-theme-hint-color)',
                                    height: '100%'
                                }}
                            >
                                <Title level={3} style={{ color: 'var(--tg-theme-text-color)' }}>
                                    {t('contacts.companyTitle')}
                                </Title>
                                
                                <Space direction="vertical" size="middle" style={{ width: '100%' }}>
                                    <div>
                                        <Text strong style={{ color: 'var(--tg-theme-text-color)' }}>
                                            {t('footer.company.name')}
                                        </Text>
                                    </div>
                                    <div>
                                        <Text style={{ color: 'var(--tg-theme-hint-color)' }}>
                                            {t('footer.company.inn')}
                                        </Text>
                                    </div>
                                </Space>
                            </Card>
                        </Col> */}

                        {/* Техническая поддержка */}
                        <Col xs={24}>
                            <Card
                                style={{
                                    backgroundColor: 'var(--tg-theme-secondary-bg-color)',
                                    border: '1px solid var(--tg-theme-hint-color)'
                                }}
                            >
                                <Title level={3} style={{ color: 'var(--tg-theme-text-color)', textAlign: 'left' }}>
                                    {t('contacts.supportTitle')}
                                </Title>
                                
                                <Paragraph style={{ color: 'var(--tg-theme-hint-color)' }}>
                                    {t('footer.terms.support')}
                                </Paragraph>
                                
                                <Paragraph style={{ color: 'var(--tg-theme-hint-color)' }}>
                                    {t('footer.terms.delivery')}
                                </Paragraph>
                                
                                <Paragraph style={{ color: 'var(--tg-theme-hint-color)' }}>
                                    {t('footer.terms.refund')}
                                </Paragraph>

                                <div style={{ marginTop: '20px' }}>
                                    <Button 
                                        type="primary" 
                                        href={BOT_URL}
                                        target="_blank"
                                        icon={
                                            <img 
                                                src={TelegramIcon} 
                                                alt="Telegram" 
                                                style={{ width: '18px', height: '18px', marginTop: '6px' }} 
                                            />
                                        }
                                    >
                                        {t('contacts.supportBot')}
                                    </Button>
                                </div>
                            </Card>
                        </Col>
                    </Row>
                </div>
            </div>
        </>
    );
}

export default Contacts; 