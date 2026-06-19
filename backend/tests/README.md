# Tests for StoryCheck Bot

This directory contains comprehensive tests for the StoryCheck Bot API and payment processing functionality.

## Test Structure

### `conftest.py`
Contains shared test fixtures and configuration:
- **Mock database functions** - Simulates database operations without actual DB calls
- **Test client setup** - Provides FastAPI test client for API testing
- **Environment configuration** - Sets up test environment variables
- **Mock bot and connection manager** - Simulates Telegram bot and WebSocket connections

### `test_api_endpoints.py`
Tests for core API endpoints:
- `/api/start`: User initialization and registration
- `/api/getstory`: Story retrieval functionality
- `/api/subscription/price`: Subscription pricing based on language
- `/api/subscription/price/user`: User-specific pricing based on IP geolocation
- `/api/user/notify`: Notification settings management
- Input validation and error handling
- Rate limiting functionality

### `test_payment_processing.py`
Tests for payment system integration:
- `/api/payment/robokassa/create`: Creating Robokassa payments
- `/api/payment/stripe/create-payment-intent`: Creating Stripe PaymentIntents
- `/api/payment/webhook`: Processing payment webhooks from Robokassa, Stripe, and Telegram
- Payment validation and error scenarios
- Webhook signature verification
- User subscription activation after successful payment

### `test_story_viewer.py`
Tests for Instagram story viewing functionality:
- Story metadata retrieval
- Media URL processing
- Error handling for invalid usernames
- Rate limiting for story requests

### `test_subscription_management.py`
Tests for subscription management:
- Subscription status checking
- Trial period handling
- Subscription expiration notifications
- User subscription history

### `test_websocket.py`
Tests for WebSocket functionality:
- Payment status notifications
- Real-time updates during payment processing
- Connection management and cleanup

## Running Tests

### Prerequisites
```bash
pip install pytest pytest-asyncio
```

### Run all tests
```bash
pytest
```

### Run specific test file
```bash
pytest tests/test_payment_processing.py
```

### Run with verbose output
```bash
pytest -v
```

### Run with coverage
```bash
pytest --cov=. --cov-report=term-missing --cov-report=html
```

### Integration tests (need Postgres + Redis)

Unit tests run with no infrastructure (the default `-m "not integration"` filter, set in
`pyproject.toml`). The integration suite is opt-in and needs a real database/cache. Spin up
ephemeral instances with the repo-root compose file, point the env at them **before** import,
then run the `integration` marker:

```bash
docker compose -f ../docker-compose.test.yml up -d        # Postgres :55432, Redis :56379
HOST=localhost PORT=55432 USER=test PASSWORD=test DATABASE=test \
  REDIS_URL=localhost REDIS_PORT=56379 REDIS_PASSWORD=test_password \
  API_TOKEN='123456789:AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA' \
  SITE_URL='https://test.example.com' STARS_PRICE=100 \
  pytest -m integration
docker compose -f ../docker-compose.test.yml down -v
```

The env must be set before `main`/`app` is imported because the async engine and Settings are
built at import time (see `app/core/config.py`, `app/db/session.py`).

## Test Configuration

### Environment Variables
The tests use mock environment variables set in `conftest.py`:
- `ROBOKASSA_MERCHANT_LOGIN`: Mock Robokassa merchant login
- `ROBOKASSA_PASSWORD_1`: Mock Robokassa password for payment creation
- `ROBOKASSA_PASSWORD_2`: Mock Robokassa password for webhook verification
- `STRIPE_SECRET_KEY`: Mock Stripe secret key
- `STRIPE_PUBLISHABLE_KEY`: Mock Stripe publishable key
- `STRIPE_WEBHOOK_SECRET`: Mock Stripe webhook secret
- `API_TOKEN`: Mock Telegram bot token
- Database connection parameters for test database

### Mock Objects
Tests extensively use mocking to isolate functionality:
- **Database operations**: All database calls are mocked to avoid actual DB interactions
- **External APIs**: Robokassa, Stripe, and Telegram API calls are mocked
- **WebSocket connections**: Connection management is mocked for testing
- **Time-dependent functions**: Date/time operations are mocked for consistent testing

## Key Test Scenarios

### Payment Processing
1. **Successful payment creation** - Tests both Robokassa and Stripe payment creation
2. **Active subscription handling** - Ensures users with active subscriptions get appropriate responses
3. **Webhook processing** - Verifies correct handling of payment completion webhooks
4. **Signature verification** - Tests security measures for webhook authenticity
5. **Error scenarios** - Invalid data, network failures, configuration issues

### API Validation
1. **Input validation** - Tests parameter validation and error responses
2. **Rate limiting** - Ensures API rate limits are enforced
3. **Authentication** - Tests user identification and authorization
4. **Error handling** - Proper error responses for various failure scenarios

### Subscription Management
1. **Trial activation** - Tests trial subscription activation after payment
2. **Subscription checking** - Verifies subscription status validation
3. **Expiration handling** - Tests behavior when subscriptions expire
4. **Notification system** - Tests user notifications for subscription events

## Adding New Tests

When adding new functionality, ensure to:

1. **Add corresponding tests** in the appropriate test file
2. **Mock external dependencies** to ensure test isolation
3. **Test both success and failure scenarios**
4. **Include input validation tests** for new endpoints
5. **Update this README** with information about new test coverage

## Payment System Testing

### Robokassa Integration
- Tests payment parameter generation and signature calculation
- Webhook processing with proper IP validation
- Form data parsing and user subscription activation

### Stripe Integration
- Tests PaymentIntent creation with proper metadata
- Webhook signature verification using Stripe's security model
- Event processing for payment completion
- Error handling for Stripe API failures

### Common Payment Flows
- User subscription status checking before payment creation
- Subscription activation after successful payment
- WebSocket notification system for real-time payment updates
- Database persistence of payment records
