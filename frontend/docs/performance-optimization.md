# Performance Optimization Guide

## 1. Image Optimization

### WebP Conversion
```bash
# Install dependencies
npm install sharp --save-dev

# Run conversion script
node scripts/optimize-images.js
```

### Image Loading
- Use `loading="lazy"` for images below the fold
- Use `width` and `height` attributes to prevent layout shifts
- Use `srcset` for responsive images
- Use WebP with fallback:
```html
<picture>
  <source srcset="image.webp" type="image/webp">
  <source srcset="image.jpg" type="image/jpeg">
  <img src="image.jpg" alt="Description" loading="lazy">
</picture>
```

## 2. CSS Optimization

### Critical CSS
1. Extract critical CSS:
```bash
npm install critical --save-dev
npx critical src/index.html --base src --target critical.css
```

2. Inline critical CSS in `index.html`:
```html
<style>
  /* Critical CSS here */
</style>
<link rel="stylesheet" href="styles.css" media="print" onload="this.media='all'">
```

### CSS Minification
```bash
npm install cssnano --save-dev
```

## 3. JavaScript Optimization

### Code Splitting
```javascript
// Route-based code splitting
const HomePage = React.lazy(() => import('./pages/HomePage'));
const ArticlePage = React.lazy(() => import('./pages/ArticlePage'));

// Component-based code splitting
const HeavyComponent = React.lazy(() => import('./components/HeavyComponent'));
```

### Bundle Analysis
```bash
npm install source-map-explorer --save-dev
npx source-map-explorer build/static/js/main.*
```

## 4. Caching Strategy

### Static Assets
- Cache static assets for 1 year
- Use content hashing for cache busting
- Enable compression (gzip/brotli)

### API Responses
- Cache API responses for 5 minutes
- Use ETags for validation
- Implement stale-while-revalidate

## 5. CDN Setup

### Static Assets
1. Upload to CDN:
```bash
aws s3 sync build/ s3://cdn.example.com/ --delete
```

2. Update asset URLs:
```javascript
const CDN_URL = 'https://cdn.example.com';
const getAssetUrl = (path) => `${CDN_URL}${path}`;
```

### CDN Configuration
- Enable compression
- Set proper cache headers
- Configure CORS
- Enable HTTP/2

## 6. Performance Monitoring

### Lighthouse
- Run Lighthouse audits regularly
- Set up CI/CD integration
- Monitor Core Web Vitals

### Real User Monitoring
- Implement Web Vitals reporting
- Set up error tracking
- Monitor user experience metrics

## 7. Build Optimization

### Production Build
```bash
# Create optimized production build
npm run build

# Analyze bundle size
npm run analyze
```

### Development
- Use React.StrictMode
- Enable source maps in development
- Use fast refresh

## 8. Server Configuration

### Express.js
```javascript
// Enable compression
app.use(compression());

// Set security headers
app.use(helmet());

// Configure caching
app.use(cacheControl);
```

### Nginx
```nginx
# Enable gzip
gzip on;
gzip_types text/plain text/css application/json application/javascript text/xml application/xml application/xml+rss text/javascript;

# Set cache headers
location /static/ {
    expires 1y;
    add_header Cache-Control "public, no-transform";
}
```

## 9. Testing

### Performance Testing
```bash
# Run Lighthouse
npm run lighthouse

# Run WebPageTest
npm run webpagetest
```

### Load Testing
```bash
# Run k6 load tests
npm run load-test
```

## 10. Monitoring

### Setup Monitoring
1. Install monitoring tools:
```bash
npm install @sentry/react @sentry/tracing
```

2. Configure error tracking:
```javascript
Sentry.init({
  dsn: "YOUR_DSN",
  integrations: [new BrowserTracing()],
  tracesSampleRate: 1.0,
});
```

### Monitor Metrics
- Core Web Vitals
- Error rates
- API response times
- Cache hit rates 
