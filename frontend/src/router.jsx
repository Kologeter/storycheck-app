import { createBrowserRouter } from 'react-router-dom';
import NotFound from './components/NotFound';
import HomePage from './pages/HomePage';
import ArticlePage from './pages/ArticlePage';
import Privacy from './components/Privacy';
import Terms from './components/Terms';
import Success from './components/Success';
import Payment from './components/Payment';

const router = createBrowserRouter([
  {
    path: '/',
    element: <HomePage />,
    errorElement: <NotFound />,
  },
  {
    path: '/ru',
    element: <HomePage />,
    errorElement: <NotFound />,
  },
  {
    path: '/es',
    element: <HomePage />,
    errorElement: <NotFound />,
  },
  {
    path: '/it',
    element: <HomePage />,
    errorElement: <NotFound />,
  },
  {
    path: '/ar',
    element: <HomePage />,
    errorElement: <NotFound />,
  },
  {
    path: '/articles',
    element: <ArticlePage />,
    errorElement: <NotFound />,
  },
  {
    path: '/ru/articles',
    element: <ArticlePage />,
    errorElement: <NotFound />,
  },
  {
    path: '/es/articles',
    element: <ArticlePage />,
    errorElement: <NotFound />,
  },
  {
    path: '/it/articles',
    element: <ArticlePage />,
    errorElement: <NotFound />,
  },
  {
    path: '/ar/articles',
    element: <ArticlePage />,
    errorElement: <NotFound />,
  },
  {
    path: '/articles/:slug',
    element: <ArticlePage />,
    errorElement: <NotFound />,
  },
  {
    path: '/:lang/articles/:slug',
    element: <ArticlePage />,
    errorElement: <NotFound />,
  },
  {
    path: '/privacy',
    element: <Privacy />,
    errorElement: <NotFound />,
  },
  {
    path: '/terms',
    element: <Terms />,
    errorElement: <NotFound />,
  },
  {
    path: '/success',
    element: <Success />,
    errorElement: <NotFound />,
  },
  {
    path: '/payment',
    element: <Payment />,
    errorElement: <NotFound />,
  },
  {
    path: '*',
    element: <NotFound />,
  },
]);

export default router;
