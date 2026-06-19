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

@keyframes pulse {
  0% { transform: scale(1); }
  50% { transform: scale(1.05); }
  100% { transform: scale(1); }
}

@keyframes slideIn {
  from { opacity: 0; transform: translateX(-20px); }
  to { opacity: 1; transform: translateX(0); }
}

.fade-in {
  animation: fadeIn 0.6s ease-out forwards;
}

.pulse {
  animation: pulse 2s infinite ease-in-out;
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

.success-icon-container {
  width: 80px;
  height: 80px;
  margin: 0 auto 20px;
  border-radius: 40px;
  background: linear-gradient(135deg, #4CAF50, #45a049);
  display: flex;
  align-items: center;
  justify-content: center;
  opacity: 1;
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

.tg-info-block {
  background: var(--tg-theme-secondary-bg-color, #f1f1f1);
  border-radius: 8px;
  padding: 16px;
  margin: 16px 0;
  border-left: 4px solid var(--tg-theme-button-color, #2481cc);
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

function Success() {
  const { t } = useTranslation();

  console.log('🎉 Success component rendering...');

  // Добавляем стили анимаций в head документа
  useEffect(() => {
    console.log('🎨 Adding animation styles...');
    if (typeof document !== 'undefined' && !document.getElementById('success-animation-styles')) {
      const style = document.createElement('style');
      style.id = 'success-animation-styles';
      style.textContent = animationStyles;
      document.head.appendChild(style);
      console.log('✅ Animation styles added successfully');

      return () => {
        if (document.getElementById('success-animation-styles')) {
          document.head.removeChild(document.getElementById('success-animation-styles'));
        }
      };
    } else {
      console.log('ℹ️ Animation styles already exist');
    }
  }, []);

  // Canvas confetti effect
  useEffect(() => {
    console.log('🎊 Success component mounted, initializing confetti...');

    // Проверяем, не загружен ли уже скрипт
    if (window.confetti) {
      console.log('🎊 Confetti script already loaded, firing confetti immediately');
      fireConfetti();
      return;
    }

    // Load confetti script
    const script = document.createElement('script');
    script.src = 'https://cdn.jsdelivr.net/npm/canvas-confetti@1.5.1/dist/confetti.browser.min.js';
    script.async = true;

    script.onload = () => {
      console.log('🎊 Confetti script loaded successfully');
      fireConfetti();
    };

    script.onerror = () => {
      console.error('❌ Failed to load confetti script');
    };

    // Функция для запуска confetti
    function fireConfetti() {
      if (!window.confetti) {
        console.error('❌ Confetti not available');
        return;
      }

      console.log('🎊 Firing confetti animation');

      // Fire confetti when script is loaded
      const duration = 5000;
      const animationEnd = Date.now() + duration;
      const defaults = {
        startVelocity: 30,
        spread: 360,
        ticks: 60,
        zIndex: 0,
        colors: ['#FF6B6B', '#4ECDC4', '#FFE66D', '#1A535C', '#FF9F1C'],
      };

      function randomInRange(min, max) {
        return Math.random() * (max - min) + min;
      }

      const interval = setInterval(function () {
        const timeLeft = animationEnd - Date.now();

        if (timeLeft <= 0) {
          console.log('🎊 Confetti animation completed');
          return clearInterval(interval);
        }

        const particleCount = 50 * (timeLeft / duration);

        window.confetti(
          Object.assign({}, defaults, {
            particleCount,
            origin: { x: randomInRange(0.1, 0.3), y: Math.random() - 0.2 },
          })
        );
        window.confetti(
          Object.assign({}, defaults, {
            particleCount,
            origin: { x: randomInRange(0.7, 0.9), y: Math.random() - 0.2 },
          })
        );
      }, 250);
    }

    document.body.appendChild(script);

    // Cleanup
    return () => {
      if (document.body.contains(script)) {
        document.body.removeChild(script);
      }
    };
  }, []);

  return (
    <div className="tg-container">
      <Helmet>
        <title>{t('successPage.title')}</title>
        <meta name="description" content={t('successPage.description')} />
        <meta name="robots" content={t('meta.robots')} />
        <link rel="canonical" href="https://example.com/success" />
      </Helmet>

      <div className="tg-card fade-in" style={{ textAlign: 'center' }}>
        {/* Success Icon */}
        <div className="success-icon-container pulse">
          <svg
            width="40"
            height="40"
            fill="none"
            stroke="#ffffff"
            viewBox="0 0 24 24"
            xmlns="http://www.w3.org/2000/svg"
          >
            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth="3" d="M5 13l4 4L19 7" />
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
          {t('successPage.heading')}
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
          {t('successPage.message')}
        </p>

        {/* Info Block */}
        <div className="tg-info-block slide-in delay-200">
          <p className="tg-text-primary" style={{ fontSize: '15px', fontWeight: '500' }}>
            {t('successPage.activationInfo')}
          </p>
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
                d="M19 12H5M5 12L12 19M5 12L12 5"
                stroke="currentColor"
                strokeWidth="2"
                strokeLinecap="round"
                strokeLinejoin="round"
              />
            </svg>
            {t('successPage.backToHome')}
          </a>

          <a
            href={BOT_URL}
            className="tg-button-secondary slide-in delay-300"
            target="_blank"
            rel="noopener noreferrer"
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
                d="M22 2L11 13M22 2L15 22L11 13M22 2L2 9L11 13"
                stroke="currentColor"
                strokeWidth="2"
                strokeLinecap="round"
                strokeLinejoin="round"
              />
            </svg>
            {t('successPage.openTelegram')}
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
              d="M12 16V12M12 8H12.01M22 12C22 17.5228 17.5228 22 12 22C6.47715 22 2 17.5228 2 12C2 6.47715 6.47715 2 12 2C17.5228 2 22 6.47715 22 12Z"
              stroke="var(--tg-theme-hint-color, #999999)"
              strokeWidth="2"
              strokeLinecap="round"
              strokeLinejoin="round"
            />
          </svg>
          <span className="tg-text-secondary" style={{ fontSize: '14px' }}>
            {t('successPage.supportInfo')}
            <a
              href={`mailto:${SUPPORT_EMAIL}`}
              className="tg-text-link"
              style={{ marginLeft: '4px' }}
            >
              {t('successPage.contactSupport')}
            </a>
          </span>
        </div>
      </div>
    </div>
  );
}

export default Success;
