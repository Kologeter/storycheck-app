// Centralized frontend configuration.
//
// All values are sourced from build-time environment variables (REACT_APP_*).
// No secrets or personal data are committed here — provide real values via a
// local .env file (see .env.example) or Docker build args.

const env = process.env;

// Public base URL of the site (used for canonical links, API calls, SEO).
export const SITE_BASE =
  env.REACT_APP_SITE ||
  (typeof window !== 'undefined' ? window.location.origin : '');

// Stripe publishable key (frontend-safe, configured via env).
export const STRIPE_PUBLISHABLE_KEY = env.REACT_APP_STRIPE_PUBLISHABLE_KEY || '';

// TG Analytics tokens (https://tganalytics.xyz).
export const TG_ANALYTICS_TOKEN = env.REACT_APP_TG_ANALYTICS_TOKEN || '';
export const TG_ANALYTICS_API_TOKEN = env.REACT_APP_TG_ANALYTICS_API_TOKEN || '';

// Support / contact details shown in the UI.
export const SUPPORT_EMAIL = env.REACT_APP_SUPPORT_EMAIL || 'support@example.com';
export const SUPPORT_TELEGRAM =
  env.REACT_APP_SUPPORT_TELEGRAM || 'https://t.me/your_support';

// Public Telegram bot URL (the mini-app entry point).
export const BOT_URL = env.REACT_APP_BOT_URL || 'https://t.me/your_bot';

// TON receiving wallet address for payments (public, but deployment-specific).
export const TON_RECIPIENT = env.REACT_APP_TON_RECIPIENT || '';
