-- Migration: Create ton_transactions table
-- Description: Creates table for storing TON payment transactions and related data

-- Create ton_transactions table
CREATE TABLE IF NOT EXISTS ton_transactions (
    id SERIAL PRIMARY KEY,
    payment_id VARCHAR(255) UNIQUE NOT NULL,
    user_id BIGINT NOT NULL,
    transaction_hash VARCHAR(255),
    wallet_address VARCHAR(255),
    amount_ton DECIMAL(18,9),
    amount_usd DECIMAL(10,2),
    status VARCHAR(20) DEFAULT 'pending',
    boc_data TEXT,
    block_id VARCHAR(255),
    fee VARCHAR(255),
    timestamp BIGINT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    confirmed_at TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Create indexes for optimal performance
CREATE INDEX IF NOT EXISTS idx_ton_payment_id ON ton_transactions(payment_id);
CREATE INDEX IF NOT EXISTS idx_ton_user_id ON ton_transactions(user_id);
CREATE INDEX IF NOT EXISTS idx_ton_status ON ton_transactions(status);
CREATE INDEX IF NOT EXISTS idx_ton_transaction_hash ON ton_transactions(transaction_hash);
CREATE INDEX IF NOT EXISTS idx_ton_created_at ON ton_transactions(created_at);
CREATE INDEX IF NOT EXISTS idx_ton_confirmed_at ON ton_transactions(confirmed_at);

-- Add comments for documentation
COMMENT ON TABLE ton_transactions IS 'Stores TON blockchain payment transactions';
COMMENT ON COLUMN ton_transactions.payment_id IS 'Unique payment identifier from frontend';
COMMENT ON COLUMN ton_transactions.user_id IS 'Telegram user ID';
COMMENT ON COLUMN ton_transactions.transaction_hash IS 'Transaction hash or BOC data';
COMMENT ON COLUMN ton_transactions.wallet_address IS 'Sender wallet address';
COMMENT ON COLUMN ton_transactions.amount_ton IS 'Amount in TON cryptocurrency';
COMMENT ON COLUMN ton_transactions.amount_usd IS 'Amount in USD for reference';
COMMENT ON COLUMN ton_transactions.status IS 'Transaction status: pending, confirmed, failed';
COMMENT ON COLUMN ton_transactions.boc_data IS 'Base64 encoded BOC (Bag of Cells) data';
COMMENT ON COLUMN ton_transactions.block_id IS 'Blockchain block ID where transaction was included';
COMMENT ON COLUMN ton_transactions.fee IS 'Transaction fee';
COMMENT ON COLUMN ton_transactions.timestamp IS 'Transaction timestamp from blockchain';
COMMENT ON COLUMN ton_transactions.created_at IS 'Record creation timestamp';
COMMENT ON COLUMN ton_transactions.confirmed_at IS 'Transaction confirmation timestamp';
COMMENT ON COLUMN ton_transactions.updated_at IS 'Last update timestamp';

-- Create trigger for automatic updated_at updates
CREATE OR REPLACE FUNCTION update_ton_transactions_updated_at()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = CURRENT_TIMESTAMP;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trigger_ton_transactions_updated_at
    BEFORE UPDATE ON ton_transactions
    FOR EACH ROW
    EXECUTE FUNCTION update_ton_transactions_updated_at();

-- Insert sample data for testing (optional)
-- INSERT INTO ton_transactions (payment_id, user_id, transaction_hash, wallet_address, amount_ton, amount_usd, status, boc_data, timestamp)
-- VALUES ('payment_test_123', 123456789, 'test_hash_123', 'UQDtest...', 1.500000000, 2.99, 'pending', 'test_boc_data', 1697564800);

-- Show created table structure
SELECT 
    column_name,
    data_type,
    is_nullable,
    column_default,
    character_maximum_length
FROM information_schema.columns 
WHERE table_name = 'ton_transactions' 
ORDER BY ordinal_position;

-- Show created indexes
SELECT 
    indexname,
    indexdef
FROM pg_indexes 
WHERE tablename = 'ton_transactions'; 