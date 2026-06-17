import React, { useEffect, useState } from 'react';
import { Modal, Spin, Alert } from 'antd';
import mammoth from 'mammoth';
import { useTranslation } from 'react-i18next';

// Public offer document. Provide your own file in public/ and/or override via env.
const OFFER_URL = process.env.REACT_APP_OFFER_URL || '/offer.docx';

function OfferModal({ open, onClose }) {
    const { t } = useTranslation();
    const [loading, setLoading] = useState(false);
    const [html, setHtml] = useState('');
    const [error, setError] = useState(null);

    useEffect(() => {
        if (!open) return;
        setLoading(true);
        setError(null);
        setHtml('');
        fetch(OFFER_URL)
            .then(res => res.arrayBuffer())
            .then(arrayBuffer =>
                mammoth.convertToHtml({ arrayBuffer }, { includeDefaultStyleMap: true })
            )
            .then(result => {
                setHtml(result.value);
                setLoading(false);
            })
            .catch(err => {
                setError(t('error.offerLoadError'));
                setLoading(false);
            });
    }, [open, t]);

    return (
        <Modal
            title={t('offerModal.title')}
            open={open}
            onCancel={onClose}
            footer={null}
            width={800}
            style={{ top: 32 }}
            bodyStyle={{ maxHeight: '70vh', overflowY: 'auto', background: 'var(--tg-theme-bg-color)' }}
        >
            {loading && <Spin style={{ display: 'block', margin: '40px auto' }} />}
            {error && <Alert type="error" message={error} showIcon style={{ margin: '24px 0' }} />}
            {!loading && !error && (
                <div
                    style={{ color: 'var(--tg-theme-text-color)' }}
                    dangerouslySetInnerHTML={{ __html: html }}
                />
            )}
        </Modal>
    );
}

export default OfferModal; 
