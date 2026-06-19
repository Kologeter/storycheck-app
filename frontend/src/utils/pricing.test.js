import {
  convertCurrencyForRobokassa,
  formatPrice,
  getBuyButtonText,
  getDiscountText,
  getRecommendedPaymentMethod,
  isCISRegion,
} from './pricing';

describe('formatPrice', () => {
  it('prefixes the symbol for USD/EUR/GBP', () => {
    expect(formatPrice(100, 'USD')).toBe('$100');
    expect(formatPrice(9.99, 'EUR')).toBe('€9.99');
    expect(formatPrice(5, 'GBP')).toBe('£5');
  });

  it('suffixes the symbol for RUB and SAR', () => {
    expect(formatPrice(100, 'RUB')).toBe('100₽');
    expect(formatPrice(50, 'SAR')).toBe('50 ريال');
  });

  it('falls back to the raw currency code when unknown', () => {
    expect(formatPrice(100, 'JPY')).toBe('100JPY');
  });
});

describe('localized texts', () => {
  it('returns the language discount text or English fallback', () => {
    expect(getDiscountText('ru')).toMatch(/33/);
    expect(getDiscountText('xx')).toBe(getDiscountText('en'));
  });

  it('embeds the formatted price in the buy button text', () => {
    expect(getBuyButtonText(100, 'USD', 'en')).toContain('$100');
    expect(getBuyButtonText(100, 'USD', 'zz')).toContain('$100'); // fallback to en
  });
});

describe('region & payment helpers', () => {
  it('detects CIS countries', () => {
    expect(isCISRegion('RU')).toBe(true);
    expect(isCISRegion('US')).toBe(false);
  });

  it('always recommends robokassa', () => {
    expect(getRecommendedPaymentMethod()).toBe('robokassa');
  });
});

describe('convertCurrencyForRobokassa', () => {
  it('returns the price unchanged when already a Robokassa currency', () => {
    expect(convertCurrencyForRobokassa(500, 'RUB', 'RU')).toEqual({
      price: 500,
      currency: 'RUB',
    });
  });

  it('converts to EUR for European countries via the rate table', () => {
    const out = convertCurrencyForRobokassa(100, 'USD', 'DE');
    expect(out.currency).toBe('EUR');
    expect(out.price).toBeCloseTo(92, 0); // 100 * USD_EUR(0.92)
  });

  it('falls back to USD when no rate is found', () => {
    const out = convertCurrencyForRobokassa(100, 'JPY', 'US');
    expect(out).toEqual({ price: 100, currency: 'USD' });
  });
});
