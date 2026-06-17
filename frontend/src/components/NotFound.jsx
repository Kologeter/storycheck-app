import { useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import SeoTags from './SeoTags';

const NotFound = ({ status = 404 }) => {
  const navigate = useNavigate();
  const { t } = useTranslation();

  useEffect(() => {
    // Set HTTP status code
    if (status === 404) {
      document.title = t('notFound.title');
    }
  }, [status, t]);

  return (
    <>
      <SeoTags
        title={t('notFound.title')}
        description={t('notFound.description')}
        articleMeta={false}
      />
      <div className="not-found">
        <h1>{t('notFound.header')}</h1>
        <h2>{t('notFound.subheader')}</h2>
        <p>{t('notFound.message')}</p>
        <button onClick={() => navigate('/')}>
          {t('notFound.button')}
        </button>
      </div>
      <style jsx>{`
        .not-found {
          display: flex;
          flex-direction: column;
          align-items: center;
          justify-content: center;
          min-height: 60vh;
          text-align: center;
          padding: 2rem;
        }
        h1 {
          font-size: 6rem;
          margin: 0;
          color: #e74c3c;
        }
        h2 {
          font-size: 2rem;
          margin: 1rem 0;
        }
        p {
          color: #666;
          margin-bottom: 2rem;
        }
        button {
          padding: 0.8rem 1.5rem;
          font-size: 1rem;
          background: #3498db;
          color: white;
          border: none;
          border-radius: 4px;
          cursor: pointer;
          transition: background 0.3s;
        }
        button:hover {
          background: #2980b9;
        }
      `}</style>
    </>
  );
};

export default NotFound; 
