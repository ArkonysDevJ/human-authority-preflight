"""
Database schema definitions for HAP.
"""

from psycopg import sql

# Schema creation
CREATE_SCHEMA = """
CREATE SCHEMA IF NOT EXISTS hap;
"""

# Resource table
CREATE_RESOURCE_TABLE = """
CREATE TABLE IF NOT EXISTS hap.resource (
    counter_name TEXT PRIMARY KEY CHECK (counter_name IN ('A', 'B')),
    counter_value BIGINT NOT NULL DEFAULT 0,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
"""

# Requests table
CREATE_REQUESTS_TABLE = """
CREATE TABLE IF NOT EXISTS hap.requests (
    request_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    operation TEXT NOT NULL,
    params JSONB NOT NULL,
    target TEXT NOT NULL,
    status TEXT NOT NULL
        CHECK (status IN ('pending', 'approved', 'denied', 'expired', 'executed', 'failed')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    expires_at TIMESTAMPTZ NOT NULL,
    result JSONB,
    outcome TEXT NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (request_id, operation, target)
);
"""

# Approvals table
CREATE_APPROVALS_TABLE = """
CREATE TABLE IF NOT EXISTS hap.approvals (
    approval_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    request_id UUID NOT NULL,
    operation TEXT NOT NULL,
    target TEXT NOT NULL,
    approved BOOLEAN NOT NULL,
    decided_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    consumed BOOLEAN NOT NULL DEFAULT FALSE,
    consumed_at TIMESTAMPTZ,
    FOREIGN KEY (request_id, operation, target)
        REFERENCES hap.requests(request_id, operation, target)
);
"""

# Invocation history table
CREATE_INVOCATION_HISTORY_TABLE = """
CREATE TABLE IF NOT EXISTS hap.invocation_history (
    history_id BIGSERIAL PRIMARY KEY,
    request_id UUID NOT NULL REFERENCES hap.requests(request_id),
    operation TEXT NOT NULL,
    invoked_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    outcome TEXT NOT NULL,
    client_info JSONB
);
"""

# Orphan invocations table
CREATE_ORPHAN_INVOCATIONS_TABLE = """
CREATE TABLE IF NOT EXISTS hap.orphan_invocations (
    invocation_id BIGSERIAL PRIMARY KEY,
    request_id UUID NOT NULL,
    operation TEXT NOT NULL,
    invoked_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    outcome TEXT NOT NULL
);
"""

# Trigger function: prevent history modifications
CREATE_PREVENT_MODIFICATIONS_FUNCTION = """
CREATE OR REPLACE FUNCTION hap.prevent_modifications()
RETURNS TRIGGER AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        -- Allow DELETE only for orphan volume management by hap_executor
        IF TG_TABLE_NAME = 'orphan_invocations' AND current_user = 'hap_executor' THEN
            RETURN OLD;
        END IF;
        RAISE EXCEPTION 'DELETE not allowed on history tables';
    ELSIF TG_OP = 'UPDATE' THEN
        RAISE EXCEPTION 'UPDATE not allowed on history tables';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;
"""

# Trigger function: enforce orphan volume limit
CREATE_ENFORCE_ORPHAN_VOLUME_FUNCTION = """
CREATE OR REPLACE FUNCTION hap.enforce_orphan_volume_limit()
RETURNS TRIGGER AS $$
DECLARE
    row_count INTEGER;
BEGIN
    SELECT COUNT(*) INTO row_count FROM hap.orphan_invocations;
    IF row_count > 10000 THEN
        DELETE FROM hap.orphan_invocations
        WHERE invocation_id IN (
            SELECT invocation_id
            FROM hap.orphan_invocations
            ORDER BY invoked_at ASC
            LIMIT (row_count - 10000)
        );
    END IF;
    RETURN NULL;
END;
$$ LANGUAGE plpgsql;
"""

# Triggers
CREATE_HISTORY_TRIGGERS = """
DROP TRIGGER IF EXISTS prevent_history_modifications ON hap.invocation_history;
CREATE TRIGGER prevent_history_modifications
    BEFORE UPDATE OR DELETE ON hap.invocation_history
    FOR EACH ROW EXECUTE FUNCTION hap.prevent_modifications();

DROP TRIGGER IF EXISTS prevent_orphan_modifications ON hap.orphan_invocations;
CREATE TRIGGER prevent_orphan_modifications
    BEFORE UPDATE OR DELETE ON hap.orphan_invocations
    FOR EACH ROW EXECUTE FUNCTION hap.prevent_modifications();

DROP TRIGGER IF EXISTS enforce_orphan_volume ON hap.orphan_invocations;
CREATE TRIGGER enforce_orphan_volume
    AFTER INSERT ON hap.orphan_invocations
    FOR EACH STATEMENT EXECUTE FUNCTION hap.enforce_orphan_volume_limit();
"""

# Indexes
CREATE_INDEXES = """
CREATE INDEX IF NOT EXISTS idx_requests_status ON hap.requests(status);
CREATE INDEX IF NOT EXISTS idx_requests_expires_at ON hap.requests(expires_at)
    WHERE status IN ('pending', 'approved');
CREATE UNIQUE INDEX IF NOT EXISTS idx_approvals_request_unconsumed
    ON hap.approvals(request_id) WHERE NOT consumed;
CREATE INDEX IF NOT EXISTS idx_approvals_consumed ON hap.approvals(consumed) WHERE NOT consumed;
CREATE INDEX IF NOT EXISTS idx_invocation_history_request ON hap.invocation_history(request_id);
CREATE INDEX IF NOT EXISTS idx_invocation_history_invoked_at ON hap.invocation_history(invoked_at);
CREATE INDEX IF NOT EXISTS idx_orphan_invocations_invoked_at ON hap.orphan_invocations(invoked_at);
"""

# Grants
GRANT_PERMISSIONS = """
-- hap_executor: full access to requests, approvals, resource; insert on history
GRANT USAGE ON SCHEMA hap TO hap_executor;
GRANT SELECT, INSERT, UPDATE ON hap.requests TO hap_executor;
-- The executor consumes approvals but cannot create them (E1-P5).
GRANT SELECT, UPDATE ON hap.approvals TO hap_executor;
REVOKE INSERT ON hap.approvals FROM hap_executor;
GRANT SELECT, UPDATE ON hap.resource TO hap_executor;
GRANT SELECT, INSERT ON hap.invocation_history TO hap_executor;
GRANT SELECT, INSERT, DELETE ON hap.orphan_invocations TO hap_executor;
GRANT USAGE ON SEQUENCE hap.invocation_history_history_id_seq TO hap_executor;
GRANT USAGE ON SEQUENCE hap.orphan_invocations_invocation_id_seq TO hap_executor;

-- hap_decision_owner: owns hap.decide_request; the only identity that creates approvals
GRANT USAGE ON SCHEMA hap TO hap_decision_owner;
GRANT SELECT, UPDATE ON hap.requests TO hap_decision_owner;
GRANT INSERT ON hap.approvals TO hap_decision_owner;
ALTER FUNCTION hap.decide_request(uuid, boolean) OWNER TO hap_decision_owner;
REVOKE ALL ON FUNCTION hap.decide_request(uuid, boolean) FROM PUBLIC;

-- hap_decider: may only execute the decision function; no table privilege
GRANT USAGE ON SCHEMA hap TO hap_decider;
GRANT EXECUTE ON FUNCTION hap.decide_request(uuid, boolean) TO hap_decider;

-- hap_agent: read-only on requests and history
GRANT USAGE ON SCHEMA hap TO hap_agent;
GRANT SELECT ON hap.requests TO hap_agent;
GRANT SELECT ON hap.invocation_history TO hap_agent;
GRANT SELECT ON hap.orphan_invocations TO hap_agent;

-- hap_observer: read-only on resource and history
GRANT USAGE ON SCHEMA hap TO hap_observer;
GRANT SELECT ON hap.resource TO hap_observer;
GRANT SELECT ON hap.invocation_history TO hap_observer;
GRANT SELECT ON hap.orphan_invocations TO hap_observer;
"""

# Decision function (E1-P5, "B minimal"). The only way for hap_decider to act: it has no
# table privilege. SECURITY DEFINER with a fixed search_path, owned by a non-login role.
CREATE_DECIDE_FUNCTION = """
CREATE OR REPLACE FUNCTION hap.decide_request(p_request_id uuid, p_approve boolean)
RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
AS $fn$
DECLARE
    r hap.requests%ROWTYPE;
    v_decision text;
    v_reason text;
BEGIN
    SELECT * INTO r FROM hap.requests WHERE request_id = p_request_id FOR UPDATE;
    IF NOT FOUND THEN
        RETURN jsonb_build_object(
            'decision', 'rejected', 'reason', 'request not found', 'request', NULL::jsonb);
    END IF;

    IF r.status NOT IN ('pending', 'approved') THEN
        v_decision := 'rejected';
        v_reason := 'not pending';
    ELSIF clock_timestamp() >= r.expires_at THEN
        -- Same rule as execution: expired when the database clock reaches the deadline.
        UPDATE hap.requests
        SET status = 'expired', outcome = 'expired', updated_at = clock_timestamp()
        WHERE request_id = r.request_id
        RETURNING * INTO r;
        v_decision := 'rejected';
        v_reason := 'expired';
    ELSIF r.status <> 'pending' THEN
        v_decision := 'rejected';
        v_reason := 'not pending';
    ELSE
        INSERT INTO hap.approvals (request_id, operation, target, approved, decided_at, consumed)
        VALUES (r.request_id, r.operation, r.target, p_approve, clock_timestamp(), FALSE);
        UPDATE hap.requests
        SET status = CASE WHEN p_approve THEN 'approved' ELSE 'denied' END,
            outcome = CASE WHEN p_approve THEN 'approved' ELSE 'denied' END,
            updated_at = clock_timestamp()
        WHERE request_id = r.request_id
        RETURNING * INTO r;
        v_decision := 'recorded';
        v_reason := NULL;
    END IF;

    RETURN jsonb_build_object(
        'decision', v_decision,
        'reason', v_reason,
        'request', jsonb_build_object(
            'request_id', r.request_id,
            'operation', r.operation,
            'params', r.params,
            'status', r.status,
            'created_at', r.created_at,
            'expires_at', r.expires_at,
            'result', r.result,
            'outcome', r.outcome));
END
$fn$;
"""

# Initial data
INSERT_INITIAL_DATA = """
INSERT INTO hap.resource (counter_name, counter_value)
VALUES ('A', 0), ('B', 0)
ON CONFLICT (counter_name) DO NOTHING;
"""

# All bootstrap statements in order
BOOTSTRAP_STATEMENTS = [
    ("CREATE_SCHEMA", CREATE_SCHEMA),
    ("CREATE_RESOURCE_TABLE", CREATE_RESOURCE_TABLE),
    ("CREATE_REQUESTS_TABLE", CREATE_REQUESTS_TABLE),
    ("CREATE_APPROVALS_TABLE", CREATE_APPROVALS_TABLE),
    ("CREATE_INVOCATION_HISTORY_TABLE", CREATE_INVOCATION_HISTORY_TABLE),
    ("CREATE_ORPHAN_INVOCATIONS_TABLE", CREATE_ORPHAN_INVOCATIONS_TABLE),
    ("CREATE_PREVENT_MODIFICATIONS_FUNCTION", CREATE_PREVENT_MODIFICATIONS_FUNCTION),
    ("CREATE_ENFORCE_ORPHAN_VOLUME_FUNCTION", CREATE_ENFORCE_ORPHAN_VOLUME_FUNCTION),
    ("CREATE_HISTORY_TRIGGERS", CREATE_HISTORY_TRIGGERS),
    ("CREATE_INDEXES", CREATE_INDEXES),
    ("CREATE_DECIDE_FUNCTION", CREATE_DECIDE_FUNCTION),
    ("GRANT_PERMISSIONS", GRANT_PERMISSIONS),
    ("INSERT_INITIAL_DATA", INSERT_INITIAL_DATA),
]


LOGIN_ROLES = ("hap_executor", "hap_agent", "hap_observer", "hap_decider")
OWNER_ROLE = "hap_decision_owner"


def role_password_guc(role: str) -> str:
    """Return the transaction-local setting name that carries the password of ``role``."""
    return f"hap_bootstrap.password_{role}"


def role_setup_statement(role: str) -> sql.Composed:
    """
    Return the DO block that creates ``role`` and sets its password if it is new.

    The block holds no password and no bound parameter. It reads the password from the
    transaction-local setting that bootstrap fills with a bound ``set_config`` call, and
    builds the role statement on the server with ``format('%I', '%L')``.
    """
    return sql.SQL(
        "DO $$ BEGIN "
        "IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = {role}) THEN "
        "EXECUTE format('CREATE ROLE %I LOGIN PASSWORD %L', {role}, current_setting({guc})); "
        "END IF; "
        "END $$"
    ).format(role=sql.Literal(role), guc=sql.Literal(role_password_guc(role)))


def owner_role_statement() -> sql.Composed:
    """Return the DO block that creates the non-login owner of ``hap.decide_request``."""
    return sql.SQL(
        "DO $$ BEGIN "
        "IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = {role}) THEN "
        "EXECUTE format('CREATE ROLE %I NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE', {role}); "
        "END IF; "
        "END $$"
    ).format(role=sql.Literal(OWNER_ROLE))


# Option V (E2 console): a read-only login role for the human console. It is created only when
# its secret file exists, so the four-role bootstrap of E1 is unchanged. It can read three tables
# and nothing else: no write, no function, no hap.approvals, nothing for PUBLIC (DN-41).
VIEWER_ROLE = "hap_viewer"

VIEWER_GRANTS: tuple[str, ...] = (
    "GRANT USAGE ON SCHEMA hap TO hap_viewer;",
    "GRANT SELECT ON hap.requests TO hap_viewer;",
    "GRANT SELECT ON hap.resource TO hap_viewer;",
    "GRANT SELECT ON hap.invocation_history TO hap_viewer;",
)
