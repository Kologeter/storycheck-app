import React from 'react';
import { TonConnectButton } from '@tonconnect/ui-react';

const TonConnectButtonComponent = () => {
    return (
        <div style={{ 
            display: 'flex', 
            alignItems: 'center',
            justifyContent: 'center'
        }}>
            <TonConnectButton 
                style={{
                    '--tc-bg-color': 'var(--tg-theme-button-color)',
                    '--tc-text-color': 'var(--tg-theme-button-text-color)',
                    '--tc-border-color': 'var(--tg-theme-button-color)',
                    '--tc-border-radius': '10px',
                    '--tc-font-size': '13px',
                    '--tc-font-weight': '500',
                    '--tc-padding': '6px 12px',
                    '--tc-hover-bg-color': 'var(--tg-theme-button-color)',
                    '--tc-hover-text-color': 'var(--tg-theme-button-text-color)',
                    '--tc-active-bg-color': 'var(--tg-theme-button-color)',
                    '--tc-active-text-color': 'var(--tg-theme-button-text-color)',
                    '--tc-disabled-bg-color': 'var(--tg-theme-hint-color)',
                    '--tc-disabled-text-color': 'var(--tg-theme-bg-color)',
                    '--tc-shadow': '0 2px 8px rgba(0, 0, 0, 0.1)',
                    '--tc-hover-shadow': '0 4px 12px rgba(0, 0, 0, 0.15)',
                    minWidth: '100px',
                    height: '32px',
                    maxWidth: '140px'
                }}
            />
        </div>
    );
};

export default TonConnectButtonComponent; 