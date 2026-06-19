import React from 'react';
import { Typography, Card } from 'antd';
import { useTranslation } from 'react-i18next';
import { Helmet } from 'react-helmet-async';

const { Title, Paragraph } = Typography;

function Terms() {
  const { t } = useTranslation();

  return (
    <>
      <Helmet>
        <title>{t('termsPage.title')}</title>
        <meta name="description" content={t('termsPage.description')} />
        <meta name="robots" content={t('meta.robots')} />
        <link rel="canonical" href="https://example.com/terms" />
      </Helmet>
      <div
        style={{
          padding: '40px 20px',
          backgroundColor: 'var(--tg-theme-bg-color)',
          minHeight: '100vh',
        }}
      >
        <div style={{ maxWidth: 900, margin: '0 auto' }}>
          <Title
            level={1}
            style={{
              textAlign: 'center',
              color: 'var(--tg-theme-text-color)',
              marginBottom: '40px',
            }}
          >
            {t('termsPage.mainTitle')}
          </Title>

          {/* 1. General Provisions */}
          <Card
            style={{
              backgroundColor: 'var(--tg-theme-secondary-bg-color)',
              border: '1px solid var(--tg-theme-hint-color)',
              marginBottom: '24px',
            }}
          >
            <Title level={3} style={{ color: 'var(--tg-theme-text-color)' }}>
              {t('termsPage.sections.generalProvisions.title')}
            </Title>
            <Paragraph style={{ color: 'var(--tg-theme-hint-color)', whiteSpace: 'pre-line' }}>
              {t('termsPage.sections.generalProvisions.content')}
            </Paragraph>
          </Card>

          {/* 2. Description and Pricing of Services */}
          <Card
            style={{
              backgroundColor: 'var(--tg-theme-secondary-bg-color)',
              border: '1px solid var(--tg-theme-hint-color)',
              marginBottom: '24px',
            }}
          >
            <Title level={3} style={{ color: 'var(--tg-theme-text-color)' }}>
              {t('termsPage.sections.servicesDescription.title')}
            </Title>
            <Paragraph
              style={{ color: 'var(--tg-theme-text-color)', fontWeight: 500, marginBottom: 8 }}
            >
              {t('termsPage.sections.servicesDescription.freeServicesTitle')}
            </Paragraph>
            <ul style={{ color: 'var(--tg-theme-hint-color)', marginBottom: 16 }}>
              {t('termsPage.sections.servicesDescription.freeServicesList', {
                returnObjects: true,
              }).map((item, index) => (
                <li key={index}>{item}</li>
              ))}
            </ul>
            <Paragraph
              style={{ color: 'var(--tg-theme-text-color)', fontWeight: 500, marginBottom: 8 }}
            >
              {t('termsPage.sections.servicesDescription.paidServicesTitle')}
            </Paragraph>
            <ul style={{ color: 'var(--tg-theme-hint-color)' }}>
              {t('termsPage.sections.servicesDescription.paidServicesList', {
                returnObjects: true,
              }).map((item, index) => (
                <li key={index}>{item}</li>
              ))}
            </ul>
            <Paragraph
              style={{ color: 'var(--tg-theme-text-color)', fontWeight: 500, marginBottom: 8 }}
            >
              {t('termsPage.sections.servicesDescription.pricingTitle')}
            </Paragraph>
            <ul style={{ color: 'var(--tg-theme-hint-color)' }}>
              {t('termsPage.sections.servicesDescription.pricingList', { returnObjects: true }).map(
                (item, index) => (
                  <li key={index}>{item}</li>
                )
              )}
            </ul>
          </Card>

          {/* 3. Order Placement and Service Delivery */}
          <Card
            style={{
              backgroundColor: 'var(--tg-theme-secondary-bg-color)',
              border: '1px solid var(--tg-theme-hint-color)',
              marginBottom: '24px',
            }}
          >
            <Title level={3} style={{ color: 'var(--tg-theme-text-color)' }}>
              {t('termsPage.sections.orderPlacement.title')}
            </Title>
            <Paragraph style={{ color: 'var(--tg-theme-hint-color)', whiteSpace: 'pre-line' }}>
              {t('termsPage.sections.orderPlacement.content')}
            </Paragraph>
          </Card>

          {/* 4. Rights and Obligations of the Parties */}
          <Card
            style={{
              backgroundColor: 'var(--tg-theme-secondary-bg-color)',
              border: '1px solid var(--tg-theme-hint-color)',
              marginBottom: '24px',
            }}
          >
            <Title level={3} style={{ color: 'var(--tg-theme-text-color)' }}>
              {t('termsPage.sections.rightsObligations.title')}
            </Title>
            <Paragraph style={{ color: 'var(--tg-theme-hint-color)', whiteSpace: 'pre-line' }}>
              {t('termsPage.sections.rightsObligations.content')}
            </Paragraph>
          </Card>

          {/* 5. Service Pricing and Payment Procedure */}
          <Card
            style={{
              backgroundColor: 'var(--tg-theme-secondary-bg-color)',
              border: '1px solid var(--tg-theme-hint-color)',
              marginBottom: '24px',
            }}
          >
            <Title level={3} style={{ color: 'var(--tg-theme-text-color)' }}>
              {t('termsPage.sections.pricing.title')}
            </Title>
            <Paragraph style={{ color: 'var(--tg-theme-hint-color)', whiteSpace: 'pre-line' }}>
              {t('termsPage.sections.pricing.content')}
            </Paragraph>
          </Card>

          {/* 6. Delivery of Goods and Digital Content */}
          <Card
            style={{
              backgroundColor: 'var(--tg-theme-secondary-bg-color)',
              border: '1px solid var(--tg-theme-hint-color)',
              marginBottom: '24px',
            }}
          >
            <Title level={3} style={{ color: 'var(--tg-theme-text-color)' }}>
              {t('termsPage.sections.delivery.title')}
            </Title>
            <Paragraph style={{ color: 'var(--tg-theme-hint-color)', whiteSpace: 'pre-line' }}>
              {t('termsPage.sections.delivery.content')}
            </Paragraph>
          </Card>

          {/* 7. Refund and Cancellation Policy */}
          <Card
            style={{
              backgroundColor: 'var(--tg-theme-secondary-bg-color)',
              border: '1px solid var(--tg-theme-hint-color)',
              marginBottom: '24px',
            }}
          >
            <Title level={3} style={{ color: 'var(--tg-theme-text-color)' }}>
              {t('termsPage.sections.refund.title')}
            </Title>
            <Paragraph style={{ color: 'var(--tg-theme-hint-color)', whiteSpace: 'pre-line' }}>
              {t('termsPage.sections.refund.content')}
            </Paragraph>
          </Card>

          {/* 8. Liability, Force Majeure, Confidentiality, Final Provisions */}
          <Card
            style={{
              backgroundColor: 'var(--tg-theme-secondary-bg-color)',
              border: '1px solid var(--tg-theme-hint-color)',
              marginBottom: '24px',
            }}
          >
            <Title level={3} style={{ color: 'var(--tg-theme-text-color)' }}>
              {t('termsPage.sections.liability.title')}
            </Title>
            <Paragraph style={{ color: 'var(--tg-theme-hint-color)', whiteSpace: 'pre-line' }}>
              {t('termsPage.sections.liability.content')}
            </Paragraph>
          </Card>

          {/* 9. Link to Full Text */}
          <Card
            style={{
              backgroundColor: 'var(--tg-theme-secondary-bg-color)',
              border: '1px solid var(--tg-theme-hint-color)',
            }}
          >
            <Paragraph
              style={{ color: 'var(--tg-theme-link-color)', textAlign: 'center', fontWeight: 500 }}
            >
              {t('termsPage.sections.fullText.content')}
            </Paragraph>
          </Card>
        </div>
      </div>
    </>
  );
}

export default Terms;
