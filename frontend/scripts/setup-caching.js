const express = require('express');
const compression = require('compression');
const helmet = require('helmet');
const path = require('path');

const app = express();

// Security headers
app.use(helmet({
  contentSecurityPolicy: {
    directives: {
      defaultSrc: ["'self'"],
      scriptSrc: ["'self'", "'unsafe-inline'", 'cdn.example.com'],
      styleSrc: ["'self'", "'unsafe-inline'", 'fonts.googleapis.com'],
      imgSrc: ["'self'", 'data:', 'cdn.example.com'],
      fontSrc: ["'self'", 'fonts.gstatic.com'],
      connectSrc: ["'self'", 'api.example.com'],
    },
  },
  crossOriginEmbedderPolicy: false,
  crossOriginResourcePolicy: { policy: "cross-origin" }
}));

// Enable compression
app.use(compression());

// Cache control middleware
const cacheControl = (req, res, next) => {
  // Static assets
  if (req.path.match(/\.(js|css|png|jpg|jpeg|gif|ico|webp)$/)) {
    res.setHeader('Cache-Control', 'public, max-age=31536000'); // 1 year
  }
  // HTML files
  else if (req.path.match(/\.html$/)) {
    res.setHeader('Cache-Control', 'public, max-age=3600'); // 1 hour
  }
  // API responses
  else if (req.path.startsWith('/api/')) {
    res.setHeader('Cache-Control', 'private, max-age=300'); // 5 minutes
  }
  // Default
  else {
    res.setHeader('Cache-Control', 'public, max-age=3600'); // 1 hour
  }
  next();
};

app.use(cacheControl);

// Serve static files
app.use(express.static(path.join(__dirname, '../build'), {
  maxAge: '1y',
  etag: true,
  lastModified: true
}));

// Handle 404s
app.use((req, res) => {
  res.status(404).sendFile(path.join(__dirname, '../build/404.html'));
});

// Error handling
app.use((err, req, res, next) => {
  console.error(err.stack);
  res.status(500).send('Something broke!');
});

const PORT = process.env.PORT || 3000;
app.listen(PORT, () => {
  console.log(`Server running on port ${PORT}`);
}); 