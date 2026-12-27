-- Supabase / Postgres schema. Generated from app/models.py.
-- The API also creates these automatically on startup (init_db), so running this is optional.

CREATE TABLE job_locks (
	id SERIAL NOT NULL, 
	job VARCHAR(40) NOT NULL, 
	client_id INTEGER NOT NULL, 
	run_key VARCHAR(40) NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_job_lock UNIQUE (job, client_id, run_key)
);


CREATE TABLE organizations (
	id SERIAL NOT NULL, 
	name VARCHAR(200) NOT NULL, 
	logo_url VARCHAR(500), 
	brand_color VARCHAR(20) NOT NULL, 
	report_footer VARCHAR(500), 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id)
);


CREATE TABLE clients (
	id SERIAL NOT NULL, 
	organization_id INTEGER NOT NULL, 
	name VARCHAR(200) NOT NULL, 
	timezone VARCHAR(64) NOT NULL, 
	currency VARCHAR(3) NOT NULL, 
	report_emails JSON NOT NULL, 
	alert_emails JSON NOT NULL, 
	alert_threshold_pct FLOAT NOT NULL, 
	alerts_enabled BOOLEAN NOT NULL, 
	weekly_report_enabled BOOLEAN NOT NULL, 
	slack_webhook_encrypted TEXT, 
	slack_digest_enabled BOOLEAN NOT NULL, 
	is_active BOOLEAN NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(organization_id) REFERENCES organizations (id) ON DELETE CASCADE
);

CREATE INDEX ix_clients_organization_id ON clients (organization_id);

CREATE TABLE alerts (
	id SERIAL NOT NULL, 
	client_id INTEGER NOT NULL, 
	kind VARCHAR(20) NOT NULL, 
	date DATE NOT NULL, 
	source VARCHAR(32) NOT NULL, 
	metric VARCHAR(64) NOT NULL, 
	value FLOAT, 
	baseline FLOAT, 
	pct_change FLOAT, 
	message TEXT NOT NULL, 
	acknowledged BOOLEAN NOT NULL, 
	notified BOOLEAN NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_alert UNIQUE (client_id, kind, date, source, metric), 
	FOREIGN KEY(client_id) REFERENCES clients (id) ON DELETE CASCADE
);

CREATE INDEX ix_alerts_client_id ON alerts (client_id);

CREATE TABLE connections (
	id SERIAL NOT NULL, 
	client_id INTEGER NOT NULL, 
	source VARCHAR(32) NOT NULL, 
	config JSON NOT NULL, 
	credentials_encrypted TEXT, 
	demo_mode BOOLEAN NOT NULL, 
	enabled BOOLEAN NOT NULL, 
	status VARCHAR(20) NOT NULL, 
	last_error TEXT, 
	last_synced_at TIMESTAMP WITH TIME ZONE, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_connection_client_source UNIQUE (client_id, source), 
	FOREIGN KEY(client_id) REFERENCES clients (id) ON DELETE CASCADE
);

CREATE INDEX ix_connections_client_id ON connections (client_id);

CREATE TABLE daily_metrics (
	id SERIAL NOT NULL, 
	client_id INTEGER NOT NULL, 
	date DATE NOT NULL, 
	source VARCHAR(32) NOT NULL, 
	metric VARCHAR(64) NOT NULL, 
	value NUMERIC(18, 4) NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_daily_metric UNIQUE (client_id, date, source, metric), 
	FOREIGN KEY(client_id) REFERENCES clients (id) ON DELETE CASCADE
);

CREATE INDEX ix_daily_metrics_date ON daily_metrics (date);
CREATE INDEX ix_daily_metrics_client_id ON daily_metrics (client_id);

CREATE TABLE goals (
	id SERIAL NOT NULL, 
	client_id INTEGER NOT NULL, 
	metric VARCHAR(64) NOT NULL, 
	target FLOAT NOT NULL, 
	period VARCHAR(10) NOT NULL, 
	direction VARCHAR(10) NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(client_id) REFERENCES clients (id) ON DELETE CASCADE
);

CREATE INDEX ix_goals_client_id ON goals (client_id);

CREATE TABLE reports (
	id SERIAL NOT NULL, 
	client_id INTEGER NOT NULL, 
	kind VARCHAR(20) NOT NULL, 
	period_start DATE NOT NULL, 
	period_end DATE NOT NULL, 
	facts JSON NOT NULL, 
	bullets JSON NOT NULL, 
	generated_by VARCHAR(40) NOT NULL, 
	validation_notes TEXT, 
	emailed_at TIMESTAMP WITH TIME ZONE, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_report UNIQUE (client_id, period_start, kind), 
	FOREIGN KEY(client_id) REFERENCES clients (id) ON DELETE CASCADE
);

CREATE INDEX ix_reports_client_id ON reports (client_id);

CREATE TABLE users (
	id SERIAL NOT NULL, 
	organization_id INTEGER NOT NULL, 
	email VARCHAR(320) NOT NULL, 
	name VARCHAR(200), 
	password_hash VARCHAR(200) NOT NULL, 
	role VARCHAR(20) NOT NULL, 
	client_id INTEGER, 
	is_active BOOLEAN NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(organization_id) REFERENCES organizations (id) ON DELETE CASCADE, 
	FOREIGN KEY(client_id) REFERENCES clients (id) ON DELETE CASCADE
);

CREATE UNIQUE INDEX ix_users_email ON users (email);

CREATE TABLE ask_logs (
	id SERIAL NOT NULL, 
	client_id INTEGER NOT NULL, 
	user_id INTEGER, 
	question TEXT NOT NULL, 
	sql TEXT, 
	answer TEXT, 
	error TEXT, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(client_id) REFERENCES clients (id) ON DELETE CASCADE, 
	FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE SET NULL
);

CREATE INDEX ix_ask_logs_client_id ON ask_logs (client_id);

CREATE TABLE sync_runs (
	id SERIAL NOT NULL, 
	client_id INTEGER NOT NULL, 
	connection_id INTEGER, 
	source VARCHAR(32) NOT NULL, 
	date DATE NOT NULL, 
	trigger VARCHAR(20) NOT NULL, 
	status VARCHAR(20) NOT NULL, 
	rows INTEGER NOT NULL, 
	error TEXT, 
	duration_ms INTEGER NOT NULL, 
	started_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(client_id) REFERENCES clients (id) ON DELETE CASCADE, 
	FOREIGN KEY(connection_id) REFERENCES connections (id) ON DELETE SET NULL
);

CREATE INDEX ix_sync_runs_client_id ON sync_runs (client_id);

CREATE TABLE password_reset_tokens (
	id SERIAL NOT NULL, 
	user_id INTEGER NOT NULL, 
	token_hash VARCHAR(64) NOT NULL, 
	expires_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	used_at TIMESTAMP WITH TIME ZONE, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
);

CREATE INDEX ix_password_reset_tokens_user_id ON password_reset_tokens (user_id);
CREATE UNIQUE INDEX ix_password_reset_tokens_token_hash ON password_reset_tokens (token_hash);

-- Dashboard views
CREATE OR REPLACE VIEW v_daily_totals AS
        SELECT client_id, date, metric, SUM(value) AS value
        FROM daily_metrics
        GROUP BY client_id, date, metric;

CREATE OR REPLACE VIEW v_weekly_metrics AS
        SELECT client_id, date_trunc('week', date)::date AS week_start, source, metric, SUM(value) AS value
        FROM daily_metrics
        GROUP BY client_id, date_trunc('week', date), source, metric;

CREATE OR REPLACE VIEW v_wow_change AS
        SELECT cur.client_id, cur.week_start, cur.source, cur.metric,
               cur.value AS this_week, prev.value AS last_week,
               CASE WHEN prev.value IS NULL OR prev.value = 0 THEN NULL
                    ELSE ROUND(((cur.value - prev.value) / prev.value * 100)::numeric, 2) END AS pct_change
        FROM v_weekly_metrics cur
        LEFT JOIN v_weekly_metrics prev
          ON prev.client_id = cur.client_id AND prev.source = cur.source AND prev.metric = cur.metric
         AND prev.week_start = cur.week_start - INTERVAL '7 days';

-- Supabase: the API connects with the service connection string, so keep Row Level Security ON
-- with no public policies — the anon/authenticated keys must never read these tables directly.
ALTER TABLE daily_metrics ENABLE ROW LEVEL SECURITY;
ALTER TABLE connections ENABLE ROW LEVEL SECURITY;
ALTER TABLE users ENABLE ROW LEVEL SECURITY;
ALTER TABLE clients ENABLE ROW LEVEL SECURITY;
ALTER TABLE organizations ENABLE ROW LEVEL SECURITY;
ALTER TABLE reports ENABLE ROW LEVEL SECURITY;
ALTER TABLE alerts ENABLE ROW LEVEL SECURITY;
ALTER TABLE goals ENABLE ROW LEVEL SECURITY;
ALTER TABLE sync_runs ENABLE ROW LEVEL SECURITY;
ALTER TABLE job_locks ENABLE ROW LEVEL SECURITY;
ALTER TABLE ask_logs ENABLE ROW LEVEL SECURITY;
ALTER TABLE password_reset_tokens ENABLE ROW LEVEL SECURITY;
