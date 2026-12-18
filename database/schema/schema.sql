
-- AutoInfra PostgreSQL Schema
-- PostgreSQL 16

CREATE TABLE IF NOT EXISTS factories (
    factory_id UUID PRIMARY KEY,
    factory_name VARCHAR(150) NOT NULL,
    location VARCHAR(255),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS machines (
    machine_id VARCHAR(100) PRIMARY KEY,
    factory_id UUID NOT NULL REFERENCES factories(factory_id),
    machine_name VARCHAR(150) NOT NULL,
    machine_type VARCHAR(100),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS components (
    component_id VARCHAR(100) PRIMARY KEY,
    machine_id VARCHAR(100) NOT NULL REFERENCES machines(machine_id),
    component_name VARCHAR(150) NOT NULL,
    component_type VARCHAR(100)
);

CREATE TABLE IF NOT EXISTS sensors (
    sensor_id VARCHAR(100) PRIMARY KEY,
    sensor_name VARCHAR(150),
    sensor_type VARCHAR(100),
    unit VARCHAR(30)
);

CREATE TABLE IF NOT EXISTS sensor_mappings (
    mapping_id UUID PRIMARY KEY,
    sensor_id VARCHAR(100) NOT NULL REFERENCES sensors(sensor_id),
    component_id VARCHAR(100) NOT NULL REFERENCES components(component_id),
    UNIQUE (sensor_id, component_id)
);

CREATE TABLE IF NOT EXISTS anomaly_events (
    event_id UUID PRIMARY KEY,
    machine_id VARCHAR(100) NOT NULL REFERENCES machines(machine_id),
    component_id VARCHAR(100) NOT NULL REFERENCES components(component_id),
    sensor_id VARCHAR(100) NOT NULL REFERENCES sensors(sensor_id),
    event_timestamp TIMESTAMPTZ NOT NULL,
    reconstruction_error DOUBLE PRECISION NOT NULL,
    anomaly_threshold DOUBLE PRECISION NOT NULL,
    anomaly_status VARCHAR(30) NOT NULL,
    clipping_flag BOOLEAN NOT NULL DEFAULT FALSE,
    model_version VARCHAR(100) NOT NULL,
    feature_errors JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT valid_anomaly_status
        CHECK (anomaly_status IN ('NORMAL', 'POTENTIAL_ANOMALY')),
    CONSTRAINT unique_anomaly_event
        UNIQUE (machine_id, component_id, event_timestamp, model_version)
);

CREATE TABLE IF NOT EXISTS maintenance_records (
    maintenance_id UUID PRIMARY KEY,
    machine_id VARCHAR(100) NOT NULL REFERENCES machines(machine_id),
    component_id VARCHAR(100) REFERENCES components(component_id),
    maintenance_type VARCHAR(100) NOT NULL,
    description TEXT,
    performed_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS technical_documents (
    document_id UUID PRIMARY KEY,
    document_title VARCHAR(255) NOT NULL,
    document_code VARCHAR(100) UNIQUE,
    file_path TEXT,
    uploaded_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS document_chunks (
    chunk_id UUID PRIMARY KEY,
    document_id UUID NOT NULL REFERENCES technical_documents(document_id)
        ON DELETE CASCADE,
    section_title VARCHAR(255),
    page_number INTEGER,
    content TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Indexes for common dashboard queries
CREATE INDEX IF NOT EXISTS idx_machines_factory
    ON machines(factory_id);

CREATE INDEX IF NOT EXISTS idx_components_machine
    ON components(machine_id);

CREATE INDEX IF NOT EXISTS idx_sensor_mappings_component
    ON sensor_mappings(component_id);

CREATE INDEX IF NOT EXISTS idx_anomaly_machine_timestamp
    ON anomaly_events(machine_id, event_timestamp DESC);

CREATE INDEX IF NOT EXISTS idx_anomaly_status
    ON anomaly_events(anomaly_status);

CREATE INDEX IF NOT EXISTS idx_maintenance_machine
    ON maintenance_records(machine_id);

CREATE INDEX IF NOT EXISTS idx_document_chunks_document
    ON document_chunks(document_id);

-- ---------------------------------------------------------------------------
-- Authentication (Alembic migration f4a9c2d71e08). Passwords are Argon2id hashes only.
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS users (
    user_id        UUID PRIMARY KEY,
    full_name      VARCHAR(150) NOT NULL,
    email          VARCHAR(254) NOT NULL,
    password_hash  VARCHAR(255) NOT NULL,
    role           VARCHAR(20)  NOT NULL,
    is_active      BOOLEAN      NOT NULL DEFAULT TRUE,
    token_version  INTEGER      NOT NULL DEFAULT 0,
    last_login_at  TIMESTAMPTZ,
    created_at     TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    updated_at     TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_users_email UNIQUE (email),
    CONSTRAINT ck_users_email_lower CHECK (email = lower(email)),
    CONSTRAINT ck_users_role CHECK (role IN ('ADMIN', 'ENGINEER', 'TECHNICIAN'))
);
CREATE INDEX IF NOT EXISTS ix_users_role ON users(role);

CREATE TABLE IF NOT EXISTS user_asset_assignments (
    assignment_id  UUID PRIMARY KEY,
    user_id        UUID NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    component_id   VARCHAR(100) NOT NULL REFERENCES components(component_id) ON DELETE CASCADE,
    created_at     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_user_asset UNIQUE (user_id, component_id)
);
CREATE INDEX IF NOT EXISTS ix_user_asset_assignments_user_id ON user_asset_assignments(user_id);

CREATE TABLE IF NOT EXISTS revoked_tokens (
    jti        VARCHAR(64) PRIMARY KEY,
    user_id    UUID NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    expires_at TIMESTAMPTZ NOT NULL,
    revoked_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS ix_revoked_tokens_expires_at ON revoked_tokens(expires_at);

CREATE TABLE IF NOT EXISTS app_settings (
    key        VARCHAR(100) PRIMARY KEY,
    value      JSONB NOT NULL,
    updated_by UUID REFERENCES users(user_id) ON DELETE SET NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

ALTER TABLE maintenance_records ADD COLUMN IF NOT EXISTS performed_by UUID REFERENCES users(user_id) ON DELETE SET NULL;
