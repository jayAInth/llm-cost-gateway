-- Initialize database for Cost-Control Router

-- Create extensions
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";
CREATE EXTENSION IF NOT EXISTS "pg_trgm";

-- Create indexes for better query performance
-- (Tables are created by SQLAlchemy, but we can prepare indexes)

-- Grant permissions
GRANT ALL PRIVILEGES ON DATABASE router_db TO router;
