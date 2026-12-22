-- Additive user-management schema. Apply explicitly after reviewing a backup.
SET LOCAL search_path TO fuel_app, pg_catalog;

CREATE TABLE profiles (
    user_id UUID PRIMARY KEY REFERENCES auth.users(id) ON DELETE RESTRICT,
    email TEXT NOT NULL,
    email_verified_at TIMESTAMPTZ,
    username VARCHAR(30),
    full_name VARCHAR(120),
    status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active','locked')),
    terms_accepted_at TIMESTAMPTZ,
    terms_version TEXT,
    privacy_version TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT profile_username_format CHECK (username IS NULL OR username ~ '^[a-z0-9._]{4,30}$'),
    CONSTRAINT profile_terms_complete CHECK (
        (terms_accepted_at IS NULL AND terms_version IS NULL AND privacy_version IS NULL) OR
        (terms_accepted_at IS NOT NULL AND terms_version IS NOT NULL AND privacy_version IS NOT NULL)
    )
);
CREATE UNIQUE INDEX profile_username_unique ON profiles(lower(username)) WHERE username IS NOT NULL;
CREATE INDEX profiles_status_created ON profiles(status, created_at DESC);
CREATE INDEX profiles_email_lower ON profiles(lower(email));

-- Legacy users are backfilled without inventing username or consent history.
INSERT INTO profiles(user_id, email, email_verified_at, full_name)
SELECT id, lower(email), email_confirmed_at, NULLIF(btrim(raw_user_meta_data->>'full_name'),'')
FROM auth.users WHERE email IS NOT NULL
ON CONFLICT(user_id) DO NOTHING;

CREATE TABLE reserved_usernames (
    username TEXT PRIMARY KEY CHECK (username=lower(username) AND username ~ '^[a-z0-9._]{4,30}$'),
    reason TEXT NOT NULL DEFAULT 'system',
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
INSERT INTO reserved_usernames(username) VALUES
 ('admin'),('administrator'),('api'),('auth'),('fuel'),('help'),('login'),('logout'),
 ('null'),('root'),('security'),('settings'),('signup'),('support'),('system'),('user'),('users');

CREATE TABLE user_roles (
    user_id UUID NOT NULL REFERENCES auth.users(id) ON DELETE RESTRICT,
    role TEXT NOT NULL CHECK (role IN ('user','admin')),
    granted_by UUID REFERENCES auth.users(id) ON DELETE SET NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY(user_id, role)
);
CREATE INDEX user_roles_role ON user_roles(role, user_id);

-- Preserve legacy Auth identities and give each an ordinary user role.
-- This never grants admin and keeps the original Auth UUID as the profile key.
INSERT INTO user_roles(user_id,role)
SELECT user_id,'user' FROM profiles
ON CONFLICT(user_id,role) DO NOTHING;

CREATE TABLE audit_logs (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    actor_user_id UUID REFERENCES auth.users(id) ON DELETE SET NULL,
    action TEXT NOT NULL CHECK(length(action) BETWEEN 1 AND 100),
    target_type TEXT NOT NULL CHECK(length(target_type) BETWEEN 1 AND 60),
    target_id TEXT,
    occurred_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    request_id TEXT,
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb CHECK(jsonb_typeof(metadata)='object')
);
CREATE INDEX audit_logs_recent ON audit_logs(occurred_at DESC);
CREATE INDEX audit_logs_actor_recent ON audit_logs(actor_user_id, occurred_at DESC);
CREATE INDEX audit_logs_target_recent ON audit_logs(target_type, target_id, occurred_at DESC);

-- Hash-only buckets for public auth endpoint throttling; purge expired rows periodically.
CREATE TABLE auth_rate_limits (
    bucket_hash TEXT PRIMARY KEY CHECK(bucket_hash ~ '^[a-f0-9]{64}$'),
    window_started_at TIMESTAMPTZ NOT NULL,
    request_count INTEGER NOT NULL CHECK(request_count > 0),
    expires_at TIMESTAMPTZ NOT NULL
);
CREATE INDEX auth_rate_limits_expiry ON auth_rate_limits(expires_at);

GRANT SELECT, INSERT, UPDATE ON profiles TO fuel_runtime;
GRANT SELECT, INSERT ON user_roles TO fuel_runtime;
GRANT SELECT, INSERT ON reserved_usernames TO fuel_runtime;
GRANT SELECT, INSERT ON audit_logs TO fuel_runtime;
GRANT SELECT, INSERT, UPDATE, DELETE ON auth_rate_limits TO fuel_runtime;
GRANT SELECT ON schema_migrations TO fuel_runtime;
GRANT USAGE, SELECT ON SEQUENCE audit_logs_id_seq TO fuel_runtime;
INSERT INTO schema_migrations(version) VALUES('004_user_profiles_roles_audit');
