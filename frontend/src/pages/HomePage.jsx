import React from 'react';
import { Typography, Layout, Row, Col, Card } from 'antd';
import SeoTags from '../components/SeoTags';

const { Title, Paragraph } = Typography;
const { Content } = Layout;

const HomePage = () => {
  return (
    <>
      <SeoTags />
      <Content className="home-page">
        <section className="hero">
          <Title level={1}>Instagram Story Viewer</Title>
          <Paragraph className="hero-description">
            <strong>Instagram Story Viewer</strong> by StoryCheck allows you to view and download Instagram stories anonymously. 
            No login required, completely free, and 100% private.
          </Paragraph>
        </section>

        <section className="how-it-works">
          <Title level={2}>How It Works</Title>
          <Row gutter={[24, 24]}>
            <Col xs={24} md={8}>
              <Card>
                <Title level={3}>1. Enter Username</Title>
                <Paragraph>Type any Instagram username to view their stories</Paragraph>
              </Card>
            </Col>
            <Col xs={24} md={8}>
              <Card>
                <Title level={3}>2. View Stories</Title>
                <Paragraph>Watch stories anonymously without being detected</Paragraph>
              </Card>
            </Col>
            <Col xs={24} md={8}>
              <Card>
                <Title level={3}>3. Download</Title>
                <Paragraph>Save stories to your device with one click</Paragraph>
              </Card>
            </Col>
          </Row>
        </section>

        <section id="faq" className="faq">
          <Title level={2}>Frequently Asked Questions</Title>
          <dl>
            <dt>How to view Instagram stories anonymously?</dt>
            <dd>
              Use StoryCheck to view Instagram stories anonymously without logging in. 
              Simply enter the username and view stories instantly.
            </dd>

            <dt>Can I download Instagram stories?</dt>
            <dd>
              Yes, StoryCheck allows you to download Instagram stories easily. 
              Just view the story and click the download button.
            </dd>

            <dt>Is it free to use StoryCheck?</dt>
            <dd>
              Yes, StoryCheck is completely free to use. 
              No registration or payment required.
            </dd>

            <dt>Do I need an Instagram account?</dt>
            <dd>
              No, you don't need an Instagram account to use StoryCheck. 
              You can view and download stories anonymously.
            </dd>
          </dl>
        </section>

        <style>{`
          .home-page {
            padding: 2rem;
            max-width: 1200px;
            margin: 0 auto;
          }
          .hero {
            text-align: center;
            margin-bottom: 4rem;
          }
          .hero-description {
            font-size: 1.2rem;
            max-width: 800px;
            margin: 1rem auto;
          }
          .how-it-works {
            margin-bottom: 4rem;
          }
          .faq {
            margin-bottom: 4rem;
          }
          .faq dl {
            max-width: 800px;
            margin: 0 auto;
          }
          .faq dt {
            font-weight: bold;
            margin-top: 1.5rem;
            margin-bottom: 0.5rem;
          }
          .faq dd {
            margin-left: 1rem;
            margin-bottom: 1rem;
          }
        `}</style>
      </Content>
    </>
  );
};

export default HomePage; 