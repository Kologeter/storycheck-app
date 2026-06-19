import { Helmet } from 'react-helmet-async';
import { useLocation } from 'react-router-dom';

const SeoTags = ({
  title = 'Instagram Story Viewer — View & Download Instagram Stories Anonymously | StoryCheck',
  description = 'Watch and download any Instagram stories anonymously – fast, free IG story viewer with no login required. Try StoryCheck now!',
  articleMeta = false,
  image = 'https://cdn.example.com/og-image.webp',
  articleData = null,
}) => {
  const location = useLocation();
  const canonicalUrl = `https://example.com${location.pathname}`;
  const currentLang = location.pathname.split('/')[1] || 'en';

  return (
    <Helmet>
      {/* Basic Meta Tags */}
      <title>{title}</title>
      <meta name="description" content={description} />
      <meta
        name="keywords"
        content="instagram story viewer, anonymous Instagram viewer, IG story downloader, download Instagram stories, watch IG stories online, free Instagram story viewer, no login Instagram stories"
      />

      {/* Canonical & Hreflang */}
      <link rel="canonical" href={canonicalUrl} />
      {['en', 'ru', 'es', 'it', 'ar'].map((lang) => (
        <link
          key={lang}
          rel="alternate"
          href={`https://example.com/${lang}${location.pathname.replace(/^\/[a-z]{2}/, '')}`}
          hreflang={lang}
        />
      ))}
      <link rel="alternate" href="https://example.com/" hreflang="x-default" />

      {/* Open Graph */}
      <meta property="og:type" content={articleMeta ? 'article' : 'website'} />
      <meta property="og:title" content={title} />
      <meta property="og:description" content={description} />
      <meta property="og:url" content={canonicalUrl} />
      <meta property="og:image" content={image} />
      <meta property="og:site_name" content="StoryCheck" />
      <meta
        property="og:locale"
        content={currentLang === 'en' ? 'en_US' : `${currentLang}_${currentLang.toUpperCase()}`}
      />
      {articleMeta && articleData && (
        <>
          <meta property="article:published_time" content={articleData.publishedAt} />
          <meta property="article:modified_time" content={articleData.modifiedAt} />
          <meta property="article:author" content={articleData.author} />
          {articleData.tags &&
            articleData.tags.map((tag) => <meta key={tag} property="article:tag" content={tag} />)}
        </>
      )}

      {/* Twitter Card */}
      <meta name="twitter:card" content="summary_large_image" />
      <meta name="twitter:site" content="@StoryCheckApp" />
      <meta name="twitter:creator" content="@StoryCheckApp" />
      <meta name="twitter:title" content={title} />
      <meta name="twitter:description" content={description} />
      <meta name="twitter:image" content={image} />

      {/* Verification */}
      <meta name="google-site-verification" content="YOUR_GOOGLE_VERIFICATION_TOKEN" />
      <meta name="msvalidate.01" content="YOUR_BING_VERIFICATION_TOKEN" />

      {/* Robots */}
      <meta name="robots" content="index, follow, max-snippet:-1, max-image-preview:large" />

      {/* JSON-LD */}
      <script type="application/ld+json">
        {JSON.stringify({
          '@context': 'https://schema.org',
          '@type': 'Organization',
          name: 'StoryCheck',
          url: 'https://example.com',
          logo: 'https://cdn.example.com/logo.webp',
          sameAs: ['https://twitter.com/StoryCheckApp', 'https://facebook.com/StoryCheckApp'],
        })}
      </script>
      <script type="application/ld+json">
        {JSON.stringify({
          '@context': 'https://schema.org',
          '@type': 'WebSite',
          url: 'https://example.com',
          potentialAction: {
            '@type': 'SearchAction',
            target: 'https://example.com/search?q={search_term_string}',
            'query-input': 'required name=search_term_string',
          },
        })}
      </script>
      <script type="application/ld+json">
        {JSON.stringify({
          '@context': 'https://schema.org',
          '@type': 'WebPage',
          url: canonicalUrl,
          name: title,
          description: description,
          inLanguage: currentLang,
          isPartOf: {
            '@type': 'WebSite',
            name: 'StoryCheck',
            url: 'https://example.com',
          },
        })}
      </script>
      <script type="application/ld+json">
        {JSON.stringify({
          '@context': 'https://schema.org',
          '@type': 'FAQPage',
          mainEntity: [
            {
              '@type': 'Question',
              name: 'How to view Instagram stories anonymously?',
              acceptedAnswer: {
                '@type': 'Answer',
                text: 'Use StoryCheck to view Instagram stories anonymously without logging in. Simply enter the username and view stories instantly.',
              },
            },
            {
              '@type': 'Question',
              name: 'Can I download Instagram stories?',
              acceptedAnswer: {
                '@type': 'Answer',
                text: 'Yes, StoryCheck allows you to download Instagram stories easily. Just view the story and click the download button.',
              },
            },
            {
              '@type': 'Question',
              name: 'Is it free to use StoryCheck?',
              acceptedAnswer: {
                '@type': 'Answer',
                text: 'Yes, StoryCheck is completely free to use. No registration or payment required.',
              },
            },
            {
              '@type': 'Question',
              name: 'Do I need an Instagram account?',
              acceptedAnswer: {
                '@type': 'Answer',
                text: "No, you don't need an Instagram account to use StoryCheck. You can view and download stories anonymously.",
              },
            },
          ],
        })}
      </script>
      {articleMeta && articleData && (
        <script type="application/ld+json">
          {JSON.stringify({
            '@context': 'https://schema.org',
            '@type': 'Article',
            headline: articleData.title,
            description: articleData.description,
            image: articleData.image,
            datePublished: articleData.publishedAt,
            dateModified: articleData.modifiedAt,
            author: {
              '@type': 'Person',
              name: articleData.author,
            },
            publisher: {
              '@type': 'Organization',
              name: 'StoryCheck',
              logo: {
                '@type': 'ImageObject',
                url: 'https://cdn.example.com/logo.webp',
              },
            },
            mainEntityOfPage: {
              '@type': 'WebPage',
              '@id': canonicalUrl,
            },
          })}
        </script>
      )}
    </Helmet>
  );
};

export default SeoTags;
