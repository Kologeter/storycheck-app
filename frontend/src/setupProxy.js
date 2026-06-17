const { createProxyMiddleware } = require('http-proxy-middleware');

// Dev-server proxy for the backend API.
// Override the target via REACT_APP_API_PROXY (defaults to the local backend).
const target = process.env.REACT_APP_API_PROXY || 'http://localhost:5001';

module.exports = function(app) {
    app.use(
        '/api/data',
        createProxyMiddleware({
            target,
            changeOrigin: true,
        })
    );
};
