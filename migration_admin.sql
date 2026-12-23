-- ============================================================================
-- migration_admin.sql
-- ----------------------------------------------------------------------------
-- Upgrades an EXISTING pathology_db (version 1) to version 2 (admin feature)
-- WITHOUT losing any users, reports or markers.
--
-- RUN THIS ONCE ONLY. Running it a second time will fail with
-- "Duplicate column name" -- that's harmless, it just means it already ran.
-- (New database? Use schema.sql instead and skip this file.)
-- ============================================================================

USE pathology_db;

-- 1) users: role, active flag, last login --------------------------------
ALTER TABLE users
    ADD COLUMN role       ENUM('user', 'admin') NOT NULL DEFAULT 'user' AFTER password_hash,
    ADD COLUMN is_active  TINYINT(1) NOT NULL DEFAULT 1 AFTER role,
    ADD COLUMN last_login TIMESTAMP NULL DEFAULT NULL AFTER is_active;

-- 2) reports: pre-computed counts ----------------------------------------
ALTER TABLE reports
    ADD COLUMN markers_found INT NOT NULL DEFAULT 0 AFTER raw_text,
    ADD COLUMN flagged_count INT NOT NULL DEFAULT 0 AFTER markers_found;

-- Back-fill the counts for reports uploaded before this upgrade
UPDATE reports r
SET r.markers_found = (SELECT COUNT(*) FROM report_markers m
                       WHERE m.report_id = r.report_id),
    r.flagged_count = (SELECT COUNT(*) FROM report_markers m
                       WHERE m.report_id = r.report_id AND m.status <> 'Normal');

-- 3) activity_logs table -------------------------------------------------
CREATE TABLE IF NOT EXISTS activity_logs (
    log_id     INT AUTO_INCREMENT PRIMARY KEY,
    user_id    INT NULL,
    action     VARCHAR(50)  NOT NULL,
    details    VARCHAR(500) NULL,
    created_at TIMESTAMP    DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_logs_user
        FOREIGN KEY (user_id) REFERENCES users(user_id)
        ON DELETE SET NULL
) ENGINE=InnoDB;

-- 4) extra indexes -------------------------------------------------------
CREATE INDEX idx_reports_uploaded_at ON reports(uploaded_at);
CREATE INDEX idx_logs_action_created ON activity_logs(action, created_at);
CREATE INDEX idx_logs_user_id        ON activity_logs(user_id);

-- 5) make yourself an admin (replace the email, then run) -----------------
-- UPDATE users SET role = 'admin' WHERE email = 'you@example.com';
--   ...or just run:  python create_admin.py
