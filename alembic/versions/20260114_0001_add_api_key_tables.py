"""Add API key management tables for multi-provider support

Revision ID: 20260114_0001
Revises: None
Create Date: 2026-01-14

This migration adds tables for:
- API keys (internal authentication)
- Provider API keys (external LLM providers)
- Key usage logs (tracking)
- Budget alerts
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID, JSONB

# revision identifiers
revision: str = '20260114_0001'
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Create enum types
    op.execute("CREATE TYPE providertype AS ENUM ('openai', 'anthropic', 'azure_openai', 'vllm', 'custom')")

    # Create api_keys table (internal authentication)
    op.create_table(
        'api_keys',
        sa.Column('id', UUID(as_uuid=True), primary_key=True, server_default=sa.text('gen_random_uuid()')),
        sa.Column('key_hash', sa.String(64), unique=True, nullable=False),
        sa.Column('name', sa.String(100), nullable=False),
        sa.Column('description', sa.Text),
        sa.Column('user_id', sa.String(64)),
        sa.Column('organization_id', sa.String(64)),
        sa.Column('key_type', sa.String(20), server_default='internal'),
        sa.Column('provider', sa.Enum('openai', 'anthropic', 'azure_openai', 'vllm', 'custom', name='providertype')),
        sa.Column('is_active', sa.Boolean, server_default='true'),
        sa.Column('is_admin', sa.Boolean, server_default='false'),
        sa.Column('rate_limit_rpm', sa.Integer, server_default='100'),
        sa.Column('rate_limit_tpm', sa.Integer, server_default='100000'),
        sa.Column('is_rate_limited', sa.Boolean, server_default='false'),
        sa.Column('rate_limited_until', sa.DateTime),
        sa.Column('monthly_budget', sa.Float),
        sa.Column('daily_limit', sa.Float),
        sa.Column('current_month_spend', sa.Float, server_default='0.0'),
        sa.Column('current_day_spend', sa.Float, server_default='0.0'),
        sa.Column('tier_override', sa.Enum('small', 'medium', 'large', name='modeltier', create_type=False)),
        sa.Column('total_requests', sa.BigInteger, server_default='0'),
        sa.Column('total_tokens', sa.BigInteger, server_default='0'),
        sa.Column('total_cost', sa.Float, server_default='0.0'),
        sa.Column('last_used_at', sa.DateTime),
        sa.Column('created_at', sa.DateTime, server_default=sa.text('NOW()')),
        sa.Column('updated_at', sa.DateTime, server_default=sa.text('NOW()')),
        sa.Column('expires_at', sa.DateTime),
        sa.Column('metadata', JSONB, server_default='{}'),
    )

    op.create_index('ix_api_keys_key_hash', 'api_keys', ['key_hash'])
    op.create_index('ix_api_keys_user', 'api_keys', ['user_id', 'is_active'])
    op.create_index('ix_api_keys_provider', 'api_keys', ['provider', 'is_active'])
    op.create_index('ix_api_keys_type', 'api_keys', ['key_type', 'is_active'])

    # Create provider_api_keys table (external LLM provider keys)
    op.create_table(
        'provider_api_keys',
        sa.Column('id', UUID(as_uuid=True), primary_key=True, server_default=sa.text('gen_random_uuid()')),
        sa.Column('provider', sa.Enum('openai', 'anthropic', 'azure_openai', 'vllm', 'custom', name='providertype', create_type=False), nullable=False),
        sa.Column('name', sa.String(100), nullable=False),
        sa.Column('key_hash', sa.String(64), unique=True, nullable=False),
        sa.Column('endpoint_url', sa.String(500)),
        sa.Column('deployment_name', sa.String(100)),
        sa.Column('api_version', sa.String(50)),
        sa.Column('assigned_tier', sa.Enum('small', 'medium', 'large', name='modeltier', create_type=False)),
        sa.Column('assigned_model', sa.String(100)),
        sa.Column('is_active', sa.Boolean, server_default='true'),
        sa.Column('is_healthy', sa.Boolean, server_default='true'),
        sa.Column('priority', sa.Integer, server_default='1'),
        sa.Column('rate_limit_rpm', sa.Integer, server_default='500'),
        sa.Column('rate_limit_tpm', sa.Integer, server_default='100000'),
        sa.Column('is_rate_limited', sa.Boolean, server_default='false'),
        sa.Column('rate_limited_until', sa.DateTime),
        sa.Column('monthly_budget', sa.Float),
        sa.Column('daily_limit', sa.Float),
        sa.Column('current_month_spend', sa.Float, server_default='0.0'),
        sa.Column('current_day_spend', sa.Float, server_default='0.0'),
        sa.Column('current_month_tokens', sa.BigInteger, server_default='0'),
        sa.Column('total_requests', sa.BigInteger, server_default='0'),
        sa.Column('total_tokens', sa.BigInteger, server_default='0'),
        sa.Column('total_cost', sa.Float, server_default='0.0'),
        sa.Column('success_count', sa.BigInteger, server_default='0'),
        sa.Column('error_count', sa.BigInteger, server_default='0'),
        sa.Column('last_used_at', sa.DateTime),
        sa.Column('last_error_at', sa.DateTime),
        sa.Column('last_error_message', sa.Text),
        sa.Column('cost_per_1k_input', sa.Float),
        sa.Column('cost_per_1k_output', sa.Float),
        sa.Column('created_at', sa.DateTime, server_default=sa.text('NOW()')),
        sa.Column('updated_at', sa.DateTime, server_default=sa.text('NOW()')),
        sa.Column('month_reset_at', sa.DateTime, server_default=sa.text('NOW()')),
        sa.Column('day_reset_at', sa.DateTime, server_default=sa.text('NOW()')),
        sa.Column('metadata', JSONB, server_default='{}'),
    )

    op.create_index('ix_provider_keys_key_hash', 'provider_api_keys', ['key_hash'])
    op.create_index('ix_provider_keys_provider_tier', 'provider_api_keys', ['provider', 'assigned_tier', 'is_active'])
    op.create_index('ix_provider_keys_health', 'provider_api_keys', ['is_active', 'is_healthy', 'is_rate_limited'])

    # Create key_usage_logs table
    op.create_table(
        'key_usage_logs',
        sa.Column('id', UUID(as_uuid=True), primary_key=True, server_default=sa.text('gen_random_uuid()')),
        sa.Column('key_id', sa.String(64)),
        sa.Column('api_key_id', UUID(as_uuid=True), sa.ForeignKey('api_keys.id', ondelete='SET NULL')),
        sa.Column('provider_key_id', UUID(as_uuid=True), sa.ForeignKey('provider_api_keys.id', ondelete='SET NULL')),
        sa.Column('request_id', sa.String(64)),
        sa.Column('provider', sa.String(50)),
        sa.Column('model', sa.String(100)),
        sa.Column('tier', sa.String(20)),
        sa.Column('prompt_tokens', sa.Integer, server_default='0'),
        sa.Column('completion_tokens', sa.Integer, server_default='0'),
        sa.Column('total_tokens', sa.Integer, server_default='0'),
        sa.Column('cost', sa.Float, server_default='0.0'),
        sa.Column('baseline_cost', sa.Float, server_default='0.0'),
        sa.Column('savings', sa.Float, server_default='0.0'),
        sa.Column('latency_ms', sa.Float),
        sa.Column('queue_time_ms', sa.Float),
        sa.Column('success', sa.Boolean, server_default='true'),
        sa.Column('error_type', sa.String(100)),
        sa.Column('error_message', sa.Text),
        sa.Column('created_at', sa.DateTime, server_default=sa.text('NOW()'), nullable=False),
    )

    op.create_index('ix_key_usage_key_time', 'key_usage_logs', ['key_id', 'created_at'])
    op.create_index('ix_key_usage_provider_time', 'key_usage_logs', ['provider', 'created_at'])
    op.create_index('ix_key_usage_request', 'key_usage_logs', ['request_id'])

    # Create budget_alerts table
    op.create_table(
        'budget_alerts',
        sa.Column('id', UUID(as_uuid=True), primary_key=True, server_default=sa.text('gen_random_uuid()')),
        sa.Column('key_id', UUID(as_uuid=True)),
        sa.Column('key_type', sa.String(20)),
        sa.Column('threshold_percent', sa.Float, nullable=False),
        sa.Column('triggered_at', sa.DateTime, server_default=sa.text('NOW()')),
        sa.Column('acknowledged_at', sa.DateTime),
        sa.Column('acknowledged_by', sa.String(64)),
        sa.Column('budget_amount', sa.Float),
        sa.Column('spent_amount', sa.Float),
        sa.Column('notification_sent', sa.Boolean, server_default='false'),
        sa.Column('notification_channel', sa.String(50)),
    )

    op.create_index('ix_budget_alerts_key', 'budget_alerts', ['key_id', 'triggered_at'])

    # Create function for updating updated_at timestamp
    op.execute("""
        CREATE OR REPLACE FUNCTION update_updated_at_column()
        RETURNS TRIGGER AS $$
        BEGIN
            NEW.updated_at = NOW();
            RETURN NEW;
        END;
        $$ language 'plpgsql';
    """)

    # Create triggers for auto-updating timestamps
    op.execute("""
        CREATE TRIGGER update_api_keys_updated_at
        BEFORE UPDATE ON api_keys
        FOR EACH ROW
        EXECUTE FUNCTION update_updated_at_column();
    """)

    op.execute("""
        CREATE TRIGGER update_provider_api_keys_updated_at
        BEFORE UPDATE ON provider_api_keys
        FOR EACH ROW
        EXECUTE FUNCTION update_updated_at_column();
    """)


def downgrade() -> None:
    # Drop triggers
    op.execute("DROP TRIGGER IF EXISTS update_provider_api_keys_updated_at ON provider_api_keys")
    op.execute("DROP TRIGGER IF EXISTS update_api_keys_updated_at ON api_keys")
    op.execute("DROP FUNCTION IF EXISTS update_updated_at_column()")

    # Drop tables
    op.drop_table('budget_alerts')
    op.drop_table('key_usage_logs')
    op.drop_table('provider_api_keys')
    op.drop_table('api_keys')

    # Drop enum type
    op.execute("DROP TYPE IF EXISTS providertype")
