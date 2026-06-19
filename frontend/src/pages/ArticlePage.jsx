import React from 'react';
import { Typography, Layout } from 'antd';
import SeoTags from '../components/SeoTags';

const { Title, Paragraph } = Typography;
const { Content } = Layout;

const ArticlePage = ({ article }) => {
  const {
    title,
    description,
    content,
    publishedAt,
    modifiedAt,
    author,
    image,
    tags = [],
  } = article;

  return (
    <>
      <SeoTags
        title={`${title} | StoryCheck`}
        description={description}
        articleMeta={true}
        image={image}
        articleData={{
          title,
          description,
          image,
          publishedAt,
          modifiedAt,
          author,
          tags,
        }}
      />
      <Content className="article-page">
        <article>
          <header>
            <Title level={1}>{title}</Title>
            <div className="article-meta">
              <span>By {author}</span>
              <span>Published: {new Date(publishedAt).toLocaleDateString()}</span>
              {modifiedAt && <span>Updated: {new Date(modifiedAt).toLocaleDateString()}</span>}
            </div>
          </header>

          <div className="article-content">
            <Paragraph className="article-intro">
              <strong>Instagram Story Viewer</strong> by StoryCheck provides a seamless way to view
              and download Instagram stories anonymously.
              {content.split('\n').map((paragraph, index) => (
                <Paragraph key={index}>{paragraph}</Paragraph>
              ))}
            </Paragraph>
          </div>

          <footer className="article-footer">
            <div className="article-tags">
              {tags.map((tag) => (
                <span key={tag} className="tag">
                  #{tag}
                </span>
              ))}
            </div>
          </footer>
        </article>

        <style jsx>{`
          .article-page {
            padding: 2rem;
            max-width: 800px;
            margin: 0 auto;
          }
          .article-meta {
            color: #666;
            margin: 1rem 0 2rem;
          }
          .article-meta span {
            margin-right: 1rem;
          }
          .article-intro {
            font-size: 1.2rem;
            margin-bottom: 2rem;
          }
          .article-content {
            line-height: 1.8;
          }
          .article-footer {
            margin-top: 3rem;
            padding-top: 1rem;
            border-top: 1px solid #eee;
          }
          .article-tags {
            display: flex;
            flex-wrap: wrap;
            gap: 0.5rem;
          }
          .tag {
            background: #f0f0f0;
            padding: 0.3rem 0.8rem;
            border-radius: 20px;
            font-size: 0.9rem;
            color: #666;
          }
        `}</style>
      </Content>
    </>
  );
};

export default ArticlePage;
