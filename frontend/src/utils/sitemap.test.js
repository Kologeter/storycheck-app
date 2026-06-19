import { getSitemapPath, updateSitemapCanonical } from './sitemap';

function setLocation(hostname, pathname = '/') {
  Object.defineProperty(window, 'location', {
    value: { hostname, pathname },
    writable: true,
    configurable: true,
  });
}

describe('getSitemapPath', () => {
  it.each([
    ['test.example.com', '/sitemap.test.xml'],
    ['dev.example.com', '/sitemap.dev.xml'],
    ['localhost', '/sitemap.dev.xml'],
    ['storycheck.app', '/sitemap.xml'],
  ])('maps host %s to %s', (host, expected) => {
    setLocation(host);
    expect(getSitemapPath()).toBe(expected);
  });
});

describe('updateSitemapCanonical', () => {
  beforeEach(() => {
    document.head.innerHTML = '';
  });

  it('creates a canonical link with the production base', () => {
    setLocation('storycheck.app', '/terms');
    updateSitemapCanonical();
    const link = document.querySelector('link[rel="canonical"]');
    expect(link).not.toBeNull();
    expect(link.href).toBe('https://example.com/terms');
  });

  it('uses the test base on a test host and reuses the existing link', () => {
    setLocation('test.example.com', '/');
    updateSitemapCanonical();
    updateSitemapCanonical(); // second call must not add a duplicate
    const links = document.querySelectorAll('link[rel="canonical"]');
    expect(links).toHaveLength(1);
    expect(links[0].href).toBe('https://test.example.com/');
  });
});
