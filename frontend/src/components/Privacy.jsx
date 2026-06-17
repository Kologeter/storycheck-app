import React from 'react';
import { Typography, Card, List } from 'antd';
import { useTranslation } from 'react-i18next';
import { Helmet } from 'react-helmet-async';

const { Title, Paragraph } = Typography;

function Privacy() {
    const { t } = useTranslation();

    return (
        <>
            <Helmet>
                <title>{t('privacyPage.title')}</title>
                <meta name="description" content={t('privacyPage.description')} />
                <meta name="robots" content={t('meta.robots')} />
                <link rel="canonical" href="https://example.com/privacy" />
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
                            textAlign: 'center', 
                            color: 'var(--tg-theme-text-color)',
                            marginBottom: '40px'
                        }}
                    >
                        {t('privacyPage.mainTitle')}
                    </Title>

                    {/* General Provisions */}
                    <Card style={{
                        backgroundColor: 'var(--tg-theme-secondary-bg-color)',
                        border: '1px solid var(--tg-theme-hint-color)',
                        marginBottom: '24px'
                    }}>
                        <Title level={2} style={{ color: 'var(--tg-theme-text-color)' }}>
                            {t('privacyPage.sections.generalProvisions.title')}
                        </Title>
                        <Paragraph style={{ color: 'var(--tg-theme-hint-color)' }}>
                            {t('privacyPage.sections.generalProvisions.content', { companyName: t('footer.company.name') })}
                        </Paragraph>
                    </Card>

                    {/* Collected Information */}
                    <Card style={{
                        backgroundColor: 'var(--tg-theme-secondary-bg-color)',
                        border: '1px solid var(--tg-theme-hint-color)',
                        marginBottom: '24px'
                    }}>
                        <Title level={2} style={{ color: 'var(--tg-theme-text-color)' }}>
                            {t('privacyPage.sections.collectedInfo.title')}
                        </Title>
                        <List
                            size="large"
                            dataSource={t('privacyPage.sections.collectedInfo.items', { returnObjects: true })}
                            renderItem={item => (
                                <List.Item style={{ color: 'var(--tg-theme-hint-color)' }}>
                                    • {item}
                                </List.Item>
                            )}
                        />
                    </Card>

                    {/* Data Processing Purposes */}
                    <Card style={{
                        backgroundColor: 'var(--tg-theme-secondary-bg-color)',
                        border: '1px solid var(--tg-theme-hint-color)',
                        marginBottom: '24px'
                    }}>
                        <Title level={2} style={{ color: 'var(--tg-theme-text-color)' }}>
                            {t('privacyPage.sections.processingPurposes.title')}
                        </Title>
                        <List
                            size="large"
                            dataSource={t('privacyPage.sections.processingPurposes.items', { returnObjects: true })}
                            renderItem={item => (
                                <List.Item style={{ color: 'var(--tg-theme-hint-color)' }}>
                                    • {item}
                                </List.Item>
                            )}
                        />
                    </Card>

                    {/* Data Protection */}
                    <Card style={{
                        backgroundColor: 'var(--tg-theme-secondary-bg-color)',
                        border: '1px solid var(--tg-theme-hint-color)',
                        marginBottom: '24px'
                    }}>
                        <Title level={2} style={{ color: 'var(--tg-theme-text-color)' }}>
                            {t('privacyPage.sections.dataProtection.title')}
                        </Title>
                        <Paragraph style={{ color: 'var(--tg-theme-hint-color)' }}>
                            {t('privacyPage.sections.dataProtection.content')}
                        </Paragraph>
                    </Card>

                    {/* User Rights */}
                    <Card style={{
                        backgroundColor: 'var(--tg-theme-secondary-bg-color)',
                        border: '1px solid var(--tg-theme-hint-color)',
                        marginBottom: '24px'
                    }}>
                        <Title level={2} style={{ color: 'var(--tg-theme-text-color)' }}>
                            {t('privacyPage.sections.userRights.title')}
                        </Title>
                        <List
                            size="large"
                            dataSource={t('privacyPage.sections.userRights.items', { returnObjects: true })}
                            renderItem={item => (
                                <List.Item style={{ color: 'var(--tg-theme-hint-color)' }}>
                                    • {item}
                                </List.Item>
                            )}
                        />
                    </Card>

                    {/* Contacts */}
                    <Card style={{
                        backgroundColor: 'var(--tg-theme-secondary-bg-color)',
                        border: '1px solid var(--tg-theme-hint-color)'
                    }}>
                        <Title level={2} style={{ color: 'var(--tg-theme-text-color)' }}>
                            {t('privacyPage.sections.contacts.title')}
                        </Title>
                        <Paragraph style={{ color: 'var(--tg-theme-hint-color)' }}>
                            {t('privacyPage.sections.contacts.content')}
                        </Paragraph>
                        <List
                            size="small"
                            dataSource={t('privacyPage.sections.contacts.items', { returnObjects: true }).map(item => 
                                item.replace('{email}', t('contacts.email'))
                            )}
                            renderItem={item => (
                                <List.Item style={{ color: 'var(--tg-theme-hint-color)' }}>
                                    {item}
                                </List.Item>
                            )}
                        />
                    </Card>
                </div>
            </div>
        </>
    );
}

export default Privacy; 
