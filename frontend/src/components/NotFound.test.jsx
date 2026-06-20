import '@testing-library/jest-dom';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';

const mockNavigate = jest.fn();

jest.mock('react-router-dom', () => ({
  ...jest.requireActual('react-router-dom'),
  useNavigate: () => mockNavigate,
}));

// t() returns the key so assertions don't depend on the translation bundle.
jest.mock('react-i18next', () => ({
  useTranslation: () => ({ t: (key) => key }),
}));

// SeoTags pulls in helmet/meta side effects we don't care about here.
jest.mock('./SeoTags', () => () => null);

import NotFound from './NotFound';

describe('NotFound', () => {
  beforeEach(() => mockNavigate.mockClear());

  it('renders the 404 content', () => {
    render(
      <MemoryRouter>
        <NotFound />
      </MemoryRouter>
    );
    expect(screen.getByText('notFound.header')).toBeInTheDocument();
    expect(screen.getByText('notFound.subheader')).toBeInTheDocument();
    expect(screen.getByRole('button')).toBeInTheDocument();
  });

  it('navigates home when the button is clicked', async () => {
    render(
      <MemoryRouter>
        <NotFound />
      </MemoryRouter>
    );
    await userEvent.click(screen.getByRole('button'));
    expect(mockNavigate).toHaveBeenCalledWith('/');
  });
});
