const webpack = require('webpack');

module.exports = {
  webpack: {
    configure: (webpackConfig) => {
      // Оптимизация для Docker сборки
      if (process.env.CI) {
        // Отключаем source maps в CI/Docker
        webpackConfig.devtool = false;
        
        // Оптимизируем разделение кода
        webpackConfig.optimization = {
          ...webpackConfig.optimization,
          splitChunks: {
            chunks: 'all',
            cacheGroups: {
              vendor: {
                test: /[\\/]node_modules[\\/]/,
                name: 'vendors',
                chunks: 'all',
                maxSize: 244000, // Ограничиваем размер чанков
              }
            }
          }
        };
        
        // Ограничиваем количество воркеров
        webpackConfig.parallelism = 1;
      }

      // Добавляем polyfills для Node.js модулей
      webpackConfig.resolve.fallback = {
        ...webpackConfig.resolve.fallback,
        "buffer": require.resolve("buffer"),
        "crypto": require.resolve("crypto-browserify"),
        "stream": require.resolve("stream-browserify"),
        "util": require.resolve("util"),
        "assert": require.resolve("assert"),
        "http": require.resolve("stream-http"),
        "https": require.resolve("https-browserify"),
        "os": require.resolve("os-browserify/browser"),
        "url": require.resolve("url"),
        "process": require.resolve("process"),
        "fs": false,
        "net": false,
        "tls": false
      };

      // Добавляем плагин для предоставления глобальных переменных
      webpackConfig.plugins = [
        ...webpackConfig.plugins,
        new webpack.ProvidePlugin({
          Buffer: ['buffer', 'Buffer'],
          process: 'process',
        }),
      ];

      return webpackConfig;
    },
  },
};
