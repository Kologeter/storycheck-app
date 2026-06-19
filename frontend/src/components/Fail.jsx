import React, { useEffect } from 'react';
import { Helmet } from 'react-helmet-async';
import { useTranslation } from 'react-i18next';
import { SUPPORT_EMAIL, BOT_URL } from '../config';

// CSS для анимаций в стиле Telegram mini app
const animationStyles = `
@keyframes fadeIn {
  from { opacity: 0; transform: translateY(20px); }
  to { opacity: 1; transform: translateY(0); }
}

@keyframes shake {
  0%, 20%, 50%, 80%, 100% { transform: translateX(0); }
  10%, 30%, 70%, 90% { transform: translateX(-5px); }
  40%, 60% { transform: translateX(5px); }
}

@keyframes slideIn {
  from { opacity: 0; transform: translateX(-20px); }
  to { opacity: 1; transform: translateX(0); }
}

.fade-in {
  animation: fadeIn 0.6s ease-out forwards;
}

.shake {
  animation: shake 0.6s ease-in-out;
}

.slide-in {
  animation: slideIn 0.4s ease-out forwards;
}

.delay-100 {
  animation-delay: 0.1s;
}

.delay-200 {
  animation-delay: 0.2s;
}

.delay-300 {
  animation-delay: 0.3s;
}

.delay-400 {
  animation-delay: 0.4s;
}

.tg-card {
  background: var(--tg-theme-bg-color, #ffffff);
  border-radius: 12px;
  padding: 20px;
  margin: 8px;
  box-shadow: none;
  border: none;
  transition: all 0.2s ease;
}

.tg-card:hover {
  background: var(--tg-theme-secondary-bg-color, #f1f1f1);
}

.tg-button-primary {
  background: var(--tg-theme-button-color, #2481cc);
  color: var(--tg-theme-button-text-color, #ffffff);
  border: none;
  border-radius: 8px;
  padding: 12px 24px;
  font-size: 16px;
  font-weight: 500;
  cursor: pointer;
  transition: all 0.2s ease;
  text-decoration: none;
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  min-height: 48px;
}

.tg-button-primary:hover {
  opacity: 0.8;
  transform: scale(0.98);
}

.tg-button-secondary {
  background: var(--tg-theme-secondary-bg-color, #f1f1f1);
  color: var(--tg-theme-text-color, #000000);
  border: 1px solid var(--tg-theme-hint-color, #999999);
  border-radius: 8px;
  padding: 12px 24px;
  font-size: 16px;
  font-weight: 500;
  cursor: pointer;
  transition: all 0.2s ease;
  text-decoration: none;
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  min-height: 48px;
}

.tg-button-secondary:hover {
  background: var(--tg-theme-hint-color, #999999);
  color: var(--tg-theme-bg-color, #ffffff);
}

.fail-icon-container {
  width: 80px;
  height: 80px;
  margin: 0 auto 20px;
  border-radius: 40px;
  display: flex;
  align-items: center;
  justify-content: center;
  background: linear-gradient(135deg, #FF6B6B, #FF5252);
}

.tg-text-primary {
  color: var(--tg-theme-text-color, #000000);
  margin: 0;
}

.tg-text-secondary {
  color: var(--tg-theme-hint-color, #999999);
  margin: 0;
}

.tg-text-link {
  color: var(--tg-theme-link-color, #2481cc);
  text-decoration: none;
}

.tg-text-link:hover {
  text-decoration: underline;
}

.tg-warning-block {
  background: linear-gradient(135deg, #FFF3CD, #FFF8DC);
  border-radius: 8px;
  padding: 16px;
  margin: 16px 0;
  border-left: 4px solid #FFB74D;
  border: 1px solid #FFE082;
}

.tg-container {
  max-width: 400px;
  margin: 0 auto;
  padding: 20px 16px;
  background: var(--tg-theme-bg-color, #ffffff);
  min-height: 100vh;
}

@media (max-width: 480px) {
  .tg-container {
    padding: 16px 12px;
  }
  
  .tg-card {
    margin: 4px 0;
    padding: 16px;
  }
}
`;

function Fail() {
  const { t } = useTranslation();

  // Добавляем стили анимаций в head документа
  useEffect(() => {
    if (typeof document !== 'undefined' && !document.getElementById('fail-animation-styles')) {
      const style = document.createElement('style');
      style.id = 'fail-animation-styles';
      style.textContent = animationStyles;
      document.head.appendChild(style);

      return () => {
        if (document.getElementById('fail-animation-styles')) {
          document.head.removeChild(document.getElementById('fail-animation-styles'));
        }
      };
    }
  }, []);

  return (
    <div className="tg-container">
      <Helmet>
        <title>{t('failPage.title')}</title>
        <meta name="description" content={t('failPage.description')} />
        <meta name="robots" content={t('meta.robots')} />
        <link rel="canonical" href="https://example.com/fail" />
      </Helmet>

      <div className="tg-card fade-in" style={{ textAlign: 'center' }}>
        {/* Fail Icon */}
        <div className="fail-icon-container shake">
          <svg
            width="40"
            height="40"
            fill="none"
            stroke="#ffffff"
            viewBox="0 0 24 24"
            xmlns="http://www.w3.org/2000/svg"
          >
            <path
              strokeLinecap="round"
              strokeLinejoin="round"
              strokeWidth="3"
              d="M6 18L18 6M6 6l12 12"
            />
          </svg>
        </div>

        {/* Title */}
        <h1
          className="tg-text-primary slide-in"
          style={{
            fontSize: '24px',
            fontWeight: '600',
            marginBottom: '12px',
          }}
        >
          {t('failPage.heading')}
        </h1>

        {/* Subtitle */}
        <p
          className="tg-text-secondary slide-in delay-100"
          style={{
            fontSize: '16px',
            lineHeight: '1.4',
            marginBottom: '24px',
          }}
        >
          {t('failPage.message')}
        </p>

        {/* Warning Block */}
        <div className="tg-warning-block slide-in delay-200">
          <p
            className="tg-text-primary"
            style={{ fontSize: '15px', fontWeight: '500', marginBottom: '8px' }}
          >
            💡 {t('failPage.possibleReasons')}
          </p>
          <ul
            style={{
              textAlign: 'left',
              color: 'var(--tg-theme-text-color)',
              fontSize: '14px',
              margin: '0',
              paddingLeft: '20px',
            }}
          >
            <li>{t('failPage.reason1')}</li>
            <li>{t('failPage.reason2')}</li>
            <li>{t('failPage.reason3')}</li>
            <li>{t('failPage.reason4')}</li>
          </ul>
        </div>

        {/* Action Buttons */}
        <div style={{ display: 'flex', flexDirection: 'column', gap: '12px', marginTop: '24px' }}>
          <a
            href="/"
            className="tg-button-primary slide-in delay-300"
            style={{ textDecoration: 'none' }}
          >
            <svg
              width="20"
              height="20"
              viewBox="0 0 24 24"
              fill="none"
              xmlns="http://www.w3.org/2000/svg"
            >
              <path
                d="M4 12L8 8M4 12L8 16M4 12H20"
                stroke="currentColor"
                strokeWidth="2"
                strokeLinecap="round"
                strokeLinejoin="round"
              />
            </svg>
            {t('failPage.tryAgain')}
          </a>

          <a
            href="/"
            className="tg-button-secondary slide-in delay-300"
            style={{ textDecoration: 'none' }}
          >
            <svg
              width="20"
              height="20"
              viewBox="0 0 24 24"
              fill="none"
              xmlns="http://www.w3.org/2000/svg"
            >
              <path
                d="M19 12H5M5 12L12 19M5 12L12 5"
                stroke="currentColor"
                strokeWidth="2"
                strokeLinecap="round"
                strokeLinejoin="round"
              />
            </svg>
            {t('failPage.backToHome')}
          </a>
        </div>
      </div>

      {/* Support Info */}
      <div
        className="slide-in delay-400"
        style={{
          textAlign: 'center',
          marginTop: '24px',
          padding: '0 16px',
        }}
      >
        <div
          style={{
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            gap: '8px',
            flexWrap: 'wrap',
          }}
        >
          <svg
            width="16"
            height="16"
            viewBox="0 0 24 24"
            fill="none"
            xmlns="http://www.w3.org/2000/svg"
          >
            <path
              d="M8 12H16M8 16H16M8 8H16M6 20H18C19.1046 20 20 19.1046 20 18V6C20 4.89543 19.1046 4 18 4H6C4.89543 4 4 4.89543 4 6V18C4 19.1046 4.89543 20 6 20Z"
              stroke="var(--tg-theme-hint-color, #999999)"
              strokeWidth="2"
              strokeLinecap="round"
              strokeLinejoin="round"
            />
          </svg>
          <span className="tg-text-secondary" style={{ fontSize: '14px' }}>
            {t('failPage.supportInfo')}
            <a
              href={`mailto:${SUPPORT_EMAIL}`}
              className="tg-text-link"
              style={{ marginLeft: '4px' }}
            >
              {t('failPage.contactSupport')}
            </a>
          </span>
        </div>
      </div>

      {/* Additional Help */}
      <div
        className="slide-in delay-400"
        style={{
          textAlign: 'center',
          marginTop: '16px',
          padding: '16px',
          backgroundColor: 'var(--tg-theme-secondary-bg-color)',
          borderRadius: '8px',
          border: '1px solid var(--tg-theme-hint-color)',
        }}
      >
        <p className="tg-text-secondary" style={{ fontSize: '14px', margin: '0 0 8px 0' }}>
          {t('failPage.helpTitle')}
        </p>
        <a
          href={BOT_URL}
          className="tg-text-link"
          target="_blank"
          rel="noopener noreferrer"
          style={{ fontSize: '14px', fontWeight: '500' }}
        >
          📱 {t('failPage.telegramSupport')}
        </a>
      </div>
    </div>
  );
}

export default Fail;
